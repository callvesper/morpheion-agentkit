"""Resolve the local Blender and its NumPy-capable Python without a machine-specific prefix."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

VERSION = "morpheion-agentkit 0.0.1"


def executable(name, *, follow=True):
    value = Path(name).expanduser()
    direct = value.is_absolute() and value.is_file() and os.access(value, os.X_OK)
    location = str(value) if direct else shutil.which(str(value))
    if not location:
        raise ValueError(f"找不到可执行文件 {name}")
    return str(Path(location).resolve() if follow else Path(location).absolute())


def command(root):
    """Internal subprocess calls must not rely on shebang or cmd.exe expansion."""
    if os.name == "nt":
        return [sys.executable, "-I", "-X", "utf8", "-B", str(root / "runtime_paths.py")]
    return [str(root / "cli")]


def resolve():
    cfg = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "dsh-morpheion-agentkit" / "runtime.json"
    if not cfg.is_file():
        cfg = Path.home() / ".config" / "dsh-morpheion-agentkit" / "runtime.json"
    settings = json.loads(cfg.read_text("utf-8")) if cfg.is_file() else {}
    if not isinstance(settings, dict):
        raise ValueError(f"请核对 {cfg}")
    blender = os.getenv("BLENDER") or settings.get("BLENDER") or shutil.which("blender")
    if not blender and os.name == "nt":
        for key in ("ProgramW6432", "ProgramFiles", "LOCALAPPDATA"):
            if os.environ.get(key):
                base = Path(os.environ[key])
                if key == "LOCALAPPDATA":
                    base /= "Programs"
                candidate = base / "Blender Foundation/Blender 4.5/blender.exe"
                if candidate.is_file():
                    blender = candidate
                    break
    if not blender and sys.platform == "darwin":
        for base in (Path.home() / "Applications", Path("/Applications")):
            candidate = base / "Blender.app/Contents/MacOS/Blender"
            if candidate.is_file():
                blender = candidate
                break
    if not blender and sys.platform.startswith("linux"):
        for pattern in ("blender-4.5*/blender", "blender*/**/blender-4.5*/blender"):
            matches = [p for p in Path("/opt").glob(pattern) if p.is_file() and os.access(p, os.X_OK)]
            if len(matches) == 1:
                blender = matches[0]
                break
    python = os.getenv("MORPHEION_AGENTKIT_PYTHON") or settings.get("MORPHEION_AGENTKIT_PYTHON")
    if blender:
        blender = executable(blender)
        base = Path(blender).parent
        if sys.platform == "darwin" and base.name == "MacOS":
            base = base.parent / "Resources"
        bundled = base / "4.5/python/bin" / ("python.exe" if os.name == "nt" else "python3.11")
        if not python and bundled.is_file():
            python = bundled
    # Offline help, planning and measurements may use system Python + NumPy.
    return blender or "blender", executable(python or sys.executable, follow=False)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--version"]:
            print(VERSION)
            sys.exit(0)
        binary, python = resolve()
        if sys.argv[1:] == ["--blender-path"]:
            print(executable(binary))
        else:
            os.environ.update(BLENDER=binary, MORPHEION_AGENTKIT_PYTHON=python, OPENBLAS_NUM_THREADS="1")
            argv = [python, "-X", "utf8", "-B", str(Path(__file__).with_name("cli.py")), *sys.argv[1:]]
            if os.name == "nt":
                # Windows CRT execv detaches the child and loses its exit code.
                sys.exit(subprocess.call(argv))
            os.execv(python, argv)
    except (OSError, ValueError, TypeError) as exc:
        print(json.dumps({"error_message": str(exc), "model_settings": "请设置 BLENDER 和 MORPHEION_AGENTKIT_PYTHON"}, ensure_ascii=False))
        sys.exit(1)
