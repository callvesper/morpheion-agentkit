"""Short lived, isolated Blender reads for explicit files. No desktop state or script autoexec."""

from morpheion_core import json_io as json
import os
import subprocess
from pathlib import Path

from morpheion_core.core import check
from storage import ROOT, sha


def source(path):
    p = Path(path).resolve()
    check(p.suffix.lower() == ".blend" and p.is_file(), "请给出本地 Blender 工程")
    return p, sha(p)


def invoke(model, script, folder, mode):
    home = str(folder)
    env = dict(
        os.environ,
        HOME=home,
        XDG_CONFIG_HOME=home,
        XDG_CACHE_HOME=home,
        TMPDIR=home,
        PYTHONDONTWRITEBYTECODE="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
    )
    result = subprocess.run(
        [
            os.environ["BLENDER"],
            "--factory-startup",
            "-b",
            "-Y",
            "-t",
            "4",
            "--python-exit-code",
            "1",
            *([str(model)] if model is not None else []),
            "-P",
            str(ROOT / script),
            "--",
            home,
            mode,
        ],
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    path = folder / (mode + ".json")
    check(result.returncode == 0 and path.is_file(), "Blender 求值失败 " + result.stdout[-1400:])
    return json.loads(path.read_bytes())
