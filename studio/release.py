"""Build and verify a self-contained tools-only distribution, independent of any project."""

from pathlib import Path
import re
import json as wire
import hashlib, os, subprocess, tempfile, zipfile
from morpheion_core import json_io as json
from runtime_paths import resolve

D = Path(__file__).resolve().parent
ARCHIVE = D / "release/morpheion-agentkit-0.0.1.zip"


def check_member(path, data):
    if path.endswith(".py"):
        compile(data, path, "exec")
    name = Path(path).name
    if (name.endswith(("_panel.py", ".zip")) or name in {"panel.py", "plugin_build.py"}
            or path == "figure/build.py" or (name.endswith(".py") and re.search(
                rb"^(?:bl_info\s*=|def (?:un)?register\s*\(|class \w+\([^)]*bpy\.types\.(?:Panel|Operator)\b)",
                data, re.MULTILINE))):
        raise ValueError("工具包禁止内嵌 Blender 插件 " + path)


def inputs():
    result = {}
    for glob in (
        "LICENSE",
        "cli",
        "cli.cmd",
        "face_lab/LICENSE", "face_lab/LICENSING.md", "face_lab/CREDITS.txt", "face_lab/upstream.json",
        "face_lab/*.cjs", "face_lab/editor.html",
        "face_lab/Engine/*.js", "face_lab/Engine/*.cjs", "face_lab/Engine/*.json",
        "face_lab/Wrap/*.js", "face_lab/Wrap/*.cjs", "face_lab/Wrap/*.json",
        "gallery.html",
        "quickview.html",
        "playback.html",
        "sections.html",
        "overlap.html",
        "body.html",
        "curves.html",
        "protect.html",
        "figure.css",
        "*.sh",
        "*.md",
        "*.py",
        "cpp/*.cpp",
        "cpp/*.hpp",
        "morpheion_core/*.py",
        "samples/*.json",
        "samples/*.cpp",
        "figure/cli",
        "figure/*.md",
        "figure/*.py",
        "figure/*.json",
        "figure/figure_guide/*.py",
        "figure/figure_guide/*.json",
    ):
        for item in sorted(D.glob(glob), key=lambda f: f.relative_to(D).as_posix()):
            if not item.relative_to(D).as_posix().isascii() or item.is_symlink() or not item.is_file():
                raise ValueError("异常构建输入 " + item.name)
            key = item.relative_to(D).as_posix()
            data = item.read_bytes()
            check_member(key, data)
            result[key] = data
    policy = wire.loads(result["face_lab/upstream.json"])
    copied = {name[9:]:hashlib.sha256(content).hexdigest() for name,content in result.items()
              if name.startswith(("face_lab/Engine/", "face_lab/Wrap/"))}
    if copied != {name:row["sha256"] for name,row in policy["files"].items()}:
        raise ValueError("Face Lab 上游文件与固定版本清单不符")
    for name in ("LICENSE", "LICENSING.md", "CREDITS.txt", "editor.html", "portrait.cjs",
                 "glb.cjs", "expressions.cjs", "body_job.cjs"):
        if not result.get("face_lab/" + name):
            raise ValueError("缺少 portrait 组件 " + name)
    return result


def smoke(archive):
    """Run only after matching every archive member to the local source."""
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        archive.extractall(base)
        (base / "cli").chmod(0o755)
        env = {k: v for k, v in os.environ.items() if k not in {"PYTHONPATH", "PYTHONHOME"}}
        binary, python = resolve()
        if binary != "blender":
            env["BLENDER"] = binary
        env.update(MORPHEION_AGENTKIT_LOG="0", PYTHONNOUSERSITE="1", HOME=tmp, MORPHEION_AGENTKIT_PYTHON=python)
        def invoke(*args):
            if os.name == "nt" and Path(args[0]).name == "cli":
                args = (python, "-X", "utf8", "-B", str(Path(args[0]).with_name("runtime_paths.py")), *args[1:])
            result = subprocess.run(args, env=env, cwd=tmp, stdin=subprocess.DEVNULL,
                                    capture_output=True, text=True, encoding="utf-8", timeout=90)
            if result.returncode:
                raise ValueError("独立包入口失败 " + str(args) + (result.stderr + result.stdout)[-1200:])
            return result.stdout

        if json.loads(invoke("./cli", "plugins"))["插件仓库"] != "https://github.com/callvesper/morpheion-blender-addon":
            raise ValueError("独立插件指引错误")
        keys = json.loads(invoke("./cli","help","--index","--verbose"))["工具"]
        source = json.loads(invoke(str(D / "cli"), "help", "--index", "--verbose"))["工具"]
        groups = json.loads(invoke("./cli", "help"))["workbenches"]
        commands = {key for group in groups.values() for key in group}
        if keys != source or set(keys) - {k for k in keys if " " in k} != commands | {"figure"}:
            raise ValueError("独立包工具索引与发布源不符")
        guide = json.loads(invoke("./cli","help","plan"))
        if guide != json.loads(invoke(str(D / "cli"), "help", "plan")):
            raise ValueError("独立包诊断方式不符")
        invoke(python, "-B", "-m", "unittest", "-q", "discovery_test", "json_keys_test",
               "intent_plan_test", "target_evidence_test", "visual_evidence_test.Contracts",
               "onboarding_test.Entry", "report_view_test", "audit_test", "devices_test", "fast_preview_test.PreviewOptions",
               "rank_diagnosis_test.Ranking.test_screen")
        return dict(命令数=len(commands), 专项数=sum(" " in k for k in keys), 诊断命令数=len(guide["按命令支持"]), 排序与复诊=True)


def verify(name=ARCHIVE):
    expected = inputs()
    with zipfile.ZipFile(name) as z:
        if z.namelist() != list(expected) or z.testzip() is not None:
            raise ValueError("工具目录清单不一致")
        for k, data in expected.items():
            if z.read(k) != data:
                raise ValueError("发布内容不一致 " + k)
            expected_mode = 0o755 if Path(k).name == "cli" or k.endswith(".sh") else 0o644
            if (z.getinfo(k).external_attr >> 16) & 0o777 != expected_mode:
                raise ValueError("权限不一致 " + k)
        checked = smoke(z)
    return dict(
        独立复验=checked,
        文件数=len(expected),
        字节=Path(name).stat().st_size,
        sha256=hashlib.sha256(Path(name).read_bytes()).hexdigest(),
    )


def build():
    ARCHIVE.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ARCHIVE.parent) as folder:
        tmp = Path(folder) / ARCHIVE.name
        with zipfile.ZipFile(tmp, "w") as z:
            for key, data in inputs().items():
                info = zipfile.ZipInfo(key)
                info.create_system = 3
                info.external_attr = (0o100755 if Path(key).name == "cli" or key.endswith(".sh") else 0o100644) << 16
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        out = verify(tmp)
        tmp.replace(ARCHIVE)
    return dict(工具包=str(ARCHIVE), **out)


if __name__ == "__main__":
    import sys

    if len(sys.argv) == 1:
        out = build()
    elif sys.argv[1:] == ["--check"]:
        out = verify()
    else:
        raise SystemExit("python3 release.py [--check]")
    print(json.dumps(out, ensure_ascii=False))
