"""Cold-open one named evaluated mesh, preserving its point and triangle indices."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

import numpy as np

from file_lock import check_path
from morpheion_core.core import check
from storage import ROOT, sha

# Same input limits as inspect_surface.graph, checked before copying Blender arrays.
MAX_POINTS = 500_000
MAX_TRIANGLES = 1_000_000


def read(path, name):
    """Read the saved frame. No selection, original-cage fallback or write-back."""
    check(isinstance(name, str) and name.strip() and "\0" not in name,
          "请用 --object 明确指定一个网格名。用 inspect --delivery MODEL.blend --list 列出网格")
    model = Path(path)
    check_path(model)
    check(model.suffix.lower() == ".blend" and model.is_file(), "需要显式指定普通 .blend 文件")
    model = model.resolve(strict=True)
    before = sha(model)
    with tempfile.TemporaryDirectory(prefix="surface-") as td:
        folder = Path(td)
        request = folder / "object.json"
        target = folder / "surface.npz"
        request.write_text(json.dumps(name), encoding="utf-8")
        env = dict(os.environ, HOME=td, XDG_CONFIG_HOME=td, XDG_CACHE_HOME=td, TMPDIR=td,
                   BLENDER_USER_CONFIG=td, BLENDER_USER_SCRIPTS=td, PYTHONDONTWRITEBYTECODE="1",
                   OPENBLAS_NUM_THREADS="1")
        argv = [env["BLENDER"], "--factory-startup", "-b", "--disable-autoexec", "-t", "4",
                "--python-exit-code", "1", str(model), "-P", str(ROOT / "surface_capture_native.py"),
                "--", str(model), str(request), str(target)]
        with (folder / "capture.log").open("w+b") as log:
            try:
                proc = subprocess.run(argv, cwd=td, env=env, stdin=subprocess.DEVNULL, stdout=log,
                                      stderr=subprocess.STDOUT, timeout=300)
            except subprocess.TimeoutExpired as exc:
                raise ValueError("Blender 求值面读取超时") from exc
            check(sha(model) == before, "读取过程中 .blend 已变更，请重新检查")
            if proc.returncode or not target.is_file() or target.is_symlink():
                log.seek(max(0, log.seek(0, os.SEEK_END) - 1200))
                tail = log.read().decode("utf-8", "replace")
                # Keep the useful rejection visible even under the bridge's message budget.
                reason = next((line for line in reversed(tail.splitlines()) if line.startswith("ValueError: ")), tail)
                raise ValueError("Blender 求值面读取失败 " + reason.removeprefix("ValueError: "))
        check(target.stat().st_size <= 24 * MAX_POINTS + 12 * MAX_TRIANGLES + 65536, "求值数据超出限制")
        with np.load(target, allow_pickle=False) as data:
            meta = json.loads(data["meta"].item())
            p, f = data["p"], data["f"]
    check(meta.get("object_name") == name and meta.get("cold_open") is True
          and p.dtype == np.float64 and p.shape == (meta["evaluated_vertex_count"], 3)
          and 0 < len(p) <= MAX_POINTS and np.isfinite(p).all()
          and f.dtype == np.int32 and f.shape == (meta["evaluated_triangle_count"], 3)
          and 0 < len(f) <= MAX_TRIANGLES and f.min() >= 0 and f.max() < len(p),
          "Blender 求值面回执不完整")
    meta["model_sha256"] = before
    return p, f, meta
