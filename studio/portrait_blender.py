"""Export explicit fitted geometry, then verify the new project in a second Blender."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

from file_lock import check_path
from morpheion_core.core import check
from storage import ROOT, sha


def _native(work, phase):
    receipt = work / (phase + ".json")
    log = work / (phase + ".log")
    env = dict(os.environ, HOME=str(work), XDG_CONFIG_HOME=str(work), XDG_CACHE_HOME=str(work),
               TMPDIR=str(work), BLENDER_USER_CONFIG=str(work / "config"),
               BLENDER_USER_SCRIPTS=str(work / "scripts"), PYTHONDONTWRITEBYTECODE="1")
    if not env.get("BLENDER"):
        from runtime_paths import resolve
        env["BLENDER"] = resolve()[0]
    args = [env["BLENDER"], "--factory-startup", "--background", "--disable-autoexec",
            "-t", "4", "--python-exit-code", "1", "-P", str(ROOT / "portrait_native.py"),
            "--", phase, str(work)]
    with log.open("xb") as out, subprocess.Popen(
        args, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT
    ) as child:
        try:
            child.wait(timeout=360)
        except subprocess.TimeoutExpired as exc:
            child.kill()
            raise ValueError(f"portrait {phase} 超时，未发布工程") from exc
    if child.returncode or not receipt.is_file():
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 1000))
            tail = stream.read().decode("utf-8", errors="replace")
        raise ValueError(f"portrait {phase} 未通过，未发布工程。{tail}")
    report = json.loads(receipt.read_bytes())
    check(report["phase"] == phase and report["pid"] == child.pid, "独立 Blender 进程记录不符")
    return report["snapshot"]


def export(data, target):
    """data uses metre Y-up positions and absolute targets in the original point order."""
    destination = Path(target).absolute()
    for path in (*destination.parents, destination):
        check_path(path)
    check(destination.suffix.lower() == ".blend" and destination.parent.is_dir(), "请给新工程 .blend 及已有目录")
    check(not destination.exists(), "目标已存在，请为 portrait 导出选择新文件名")
    check(type(data) is dict and data.get("scope") in ("head", "body") and data.get("stage") in ("low", "final"),
          "需要已拟合的头部或全身和明确的 low / final 网格")
    objects = data.get("objects")
    require_fields = {"name", "group", "v", "f", "c"}
    check(type(objects) is list and 1 <= len(objects) <= 128 and all(
        type(obj) is dict and require_fields <= obj.keys() for obj in objects)
        and objects[0]["group"] == "skin" and objects[0].get("regions") and data.get("neck") and data.get("paths"),
        "需要有完整眼、唇、耳、颈圈标记与颜色的拟合皮肤")
    raw = json.dumps(data, allow_nan=False, separators=(",", ":"), ensure_ascii=False).encode()
    check(len(raw) <= 128 * 1024**2, "portrait 导出数据超过 128 MiB")
    destination = destination.resolve()
    with tempfile.TemporaryDirectory(prefix=".portrait-", dir=destination.parent) as folder:
        work = Path(folder)
        src, staged = work / "geometry.json", work / "portrait.blend"
        src.write_bytes(raw)
        original = sha(src)
        before = _native(work, "create")
        check(staged.is_file() and not staged.is_symlink(), "未生成独立 portrait 工程")
        checksum = sha(staged)
        after = _native(work, "reopen")
        check(before == after, "冷开不一致，未发布工程 " + ", ".join(k for k in before if before[k] != after.get(k)))
        check(sha(src) == original and sha(staged) == checksum, "输入或冷开项目发生变化")
        # The staging directory is on the target filesystem. A concurrent
        # writer wins the name without being overwritten.
        os.link(staged, destination)
    return dict(project=str(destination), sha256=checksum, source_sha256=original, verified=True,
                cold_processes=2, **after)
