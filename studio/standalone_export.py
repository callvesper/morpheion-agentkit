"""Publish a verified editable .blend without opening user files in the reusable worker."""
import os
from pathlib import Path
import subprocess
import tempfile

from file_lock import check_path
from morpheion_core import json_io as json
from morpheion_core.core import check
from storage import ROOT, sha

USAGE = "export D_ID|INPUT.json|INPUT.blend OUTPUT.blend [--verify] [--iterate]"


def _native(work, src, phase):
    """Use a fresh process for each observation. Do not trust exit status alone."""
    receipt = work / (phase + ".json")
    env = dict(os.environ, HOME=str(work), XDG_CONFIG_HOME=str(work), TMPDIR=str(work),
               XDG_CACHE_HOME=str(work), BLENDER_USER_CONFIG=str(work / "config"),
               BLENDER_USER_SCRIPTS=str(work / "scripts"), PYTHONDONTWRITEBYTECODE="1")
    argv = [env["BLENDER"], "--factory-startup", "-b", "--disable-autoexec", "-t", "4",
            "--python-exit-code", "1", "-P", str(ROOT / "standalone_export_native.py"),
            "--", phase, str(src), str(receipt)]
    log = work / (phase + ".log")
    with log.open("xb") as stream, subprocess.Popen(
        argv, cwd=work, env=env, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT
    ) as proc:
        try:
            proc.wait(timeout=900)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            raise ValueError(f"export {phase}: Blender 超时，未发布工程") from exc
    if proc.returncode or not receipt.is_file():
        with log.open("rb") as stream:
            stream.seek(max(0, log.stat().st_size - 1200))
            tail = stream.read().decode("utf-8", errors="replace")
        raise ValueError(f"export {phase}: Blender 未完成，退出码 {proc.returncode}。{tail}")
    data = json.loads(receipt.read_bytes())
    check(data["phase_name"] == phase and data["native_pid"] == proc.pid
          and data["input_sha256"] == sha(src), "工程输入或独立进程记录不匹配")
    return data["snapshot"], data["runtime_devices"]


def command(args):
    flags = args[2:]
    check(len(args) >= 2 and set(flags) <= {"--verify", "--iterate"} and len(set(flags)) == len(flags), USAGE)
    iterate = "--iterate" in flags
    from model_input import is_id, read_model

    source = str(args[0])
    target = Path(args[1])
    if is_id(source) or source == "-" or source.lstrip().startswith("{"):
        from loft_payload import publish
        src = publish(read_model(source))
    else:
        src = Path(source)
    for path in (src, target, target.parent):
        check_path(path)
    check(src.is_file() and src.suffix.lower() in (".json", ".blend"), USAGE)
    check(target.suffix.lower() == ".blend" and target.parent.is_dir(), USAGE)
    check(not target.exists() or (iterate and target.is_file()), "目标已存在。换用新文件名或加 --iterate 保留旧版")
    check(not target.exists() or not target.samefile(src), "不能将源文件作为导出目标")
    src, target = src.resolve(), target.resolve()
    source_sha = sha(src)
    blend = src
    phase = "save"
    worker_starts = 0
    environment = {}
    if src.suffix.lower() == ".json":
        from session_client import study
        from starters import STARTERS, identify
        recipe = read_model(str(src))
        kind = identify(recipe)
        if kind in STARTERS:
            check("allowed_intersections" not in recipe, "allowed_intersections 只用于有名称的组合放样")
            phase = kind
        else:
            result, meta = study(recipe, "样件", quiet=True)
            if "runtime_environment" in meta:
                environment["runtime_environment"] = meta["runtime_environment"]
            if "allowed_intersections" in recipe:
                environment["部件间"] = result["部件间"]
            if result.get("提示"):
                return dict(**environment, verified=False, error_code="EXPORT_REVIEW_REQUIRED", issues_found=result["提示"]), 2
            worker_starts = meta["启动次数"]
            blend = Path(result["样件"])
            record = json.loads(Path(result["记录"]).read_bytes())
            check(record["配方"] == recipe and record["sha256"] == sha(blend), "样件或配方记录不匹配")
    # Both opens use the original unit system. Never remesh or multiply stored coordinates.
    with tempfile.TemporaryDirectory(prefix=".export-", dir=target.parent) as td:
        work = Path(td)
        staged = work / "project.blend"
        before, devices = _native(work, blend, phase)
        if not environment:
            from environment_probe import attach_environment
            attach_environment(environment, devices)
        check(staged.is_file() and not staged.is_symlink(), "未写入独立工程")
        output_sha = sha(staged)
        after, _ = _native(work, staged, "reopen")
        check(before == after, "冷开复验不一致，未发布工程 " +
              ", ".join(k for k in before if before[k] != after.get(k)))
        check(sha(src) == source_sha and sha(staged) == output_sha, "输入或待交付工程发生变化")
        # Atomic create-if-absent. Never replace a concurrent writer's file.
        for version in range(1, 10001):
            candidate = target if version == 1 else target.with_name(f"{target.stem}-v{version:03d}.blend")
            check_path(candidate)
            try:
                os.link(staged, candidate)
                target = candidate
                break
            except FileExistsError:
                if not iterate:
                    raise
        else:
            raise ValueError("迭代编号已用尽，请换用新的目标名")
    return dict(**environment, project=str(target), source_sha256=source_sha, sha256=output_sha,
                verified=True, worker_starts=worker_starts, cold_processes=2, 回读=after), 0
