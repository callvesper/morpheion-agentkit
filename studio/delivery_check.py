"""Independent checks on an explicit Blender deliverable and a physical specification."""
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import tempfile

from morpheion_core import json_io
from morpheion_core.core import check
from storage import ROOT, sha

USAGE = "inspect --delivery MODEL.blend --spec checks.json | inspect --delivery --example"
AXES = {"width": 0, "depth": 1, "height": 2}
COUNTS = {"boundary_edges", "non_manifold_edges", "loose_edges", "loose_vertices",
          "degenerate_triangles", "self_intersections"}


def example():
    """The bundled knob, with all lengths in millimetres."""
    return {
        "unit": "mm",
        "dimensions": {
            "height": {"target": 34, "tolerance": 0.01},
            "base_diameter": {"z_mm": [0, 3.2], "target": 20, "tolerance": 0.01},
        },
        "geometry": {"non_manifold_edges": 0, "loose_vertices": 0, "self_intersections": 0},
        "require_standalone": True,
    }


def _unique(pairs):
    d = dict(pairs)
    check(len(d) == len(pairs), "Duplicate JSON key in delivery specification")
    return d


def _number(v):
    return type(v) in (int, float) and abs(v) <= 1e12 and math.isfinite(v)


def read_spec(raw):
    spec = json.loads(raw, object_pairs_hook=_unique)
    check(type(spec) is dict and spec.keys() <= {
        "unit", "object", "dimensions", "geometry", "require_standalone"
    } and spec.get("unit") == "mm", "Expected a delivery specification in mm. Use " + USAGE)
    name = spec.get("object", "")
    check("object" not in spec or (isinstance(name, str) and name.strip() and "\x00" not in name),
          "object must be a non-empty mesh object name")
    check(type(spec.get("require_standalone", False)) is bool, "require_standalone must be boolean")
    dims, counts = spec.get("dimensions", {}), spec.get("geometry", {})
    check(type(dims) is dict and type(counts) is dict and (dims or counts) and len(dims) <= 64,
          "Provide at least one dimension or geometry criterion and at most 64 dimensions")
    for key, item in dims.items():
        diameter = bool(re.fullmatch(r"[a-z][a-z0-9_]{0,60}_diameter", key))
        check(diameter or key in AXES, "Unknown dimension " + key)
        fields = {"target", "tolerance"} | ({"z_mm"} if diameter else set())
        check(type(item) is dict and item.keys() == fields
              and _number(item["target"]) and _number(item["tolerance"])
              and 0 <= item["tolerance"] < item["target"], "Invalid target, tolerance or fields for " + key)
        if diameter:
            z = item["z_mm"]
            check(isinstance(z, list) and len(z) == 2 and all(map(_number, z)) and 0 <= z[0] <= z[1],
                  "Expected z_mm [low, high] above mesh bottom")
    for key, maximum in counts.items():
        check(key in COUNTS and type(maximum) is int and maximum >= 0, "Invalid geometry limit " + key)
    return spec


def _wire(data):
    # The outer CLI serializer maps some existing ASCII aliases (e.g. dimensions).
    return json_io.loads(json.dumps(data, allow_nan=False))


def command(args):
    if args == ["--example"]:
        return _wire(example()), 0
    check(len(args) == 3 and args[1] == "--spec", USAGE)
    model, path = (Path(x).resolve(strict=True) for x in (args[0], args[2]))
    check(model.is_file() and model.suffix.lower() == ".blend" and path.is_file()
          and path.suffix.lower() == ".json" and path.stat().st_size <= 1024 * 1024, USAGE)
    raw = path.read_bytes()
    spec = read_spec(raw)
    model_hash, spec_hash = sha(model), hashlib.sha256(raw).hexdigest()
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        request, response = folder / "spec.json", folder / "result.json"
        request.write_text(json.dumps(spec, allow_nan=False), encoding="utf-8")
        env = dict(os.environ, HOME=td, XDG_CONFIG_HOME=td, XDG_CACHE_HOME=td, TMPDIR=td,
                   BLENDER_USER_CONFIG=td, BLENDER_USER_SCRIPTS=td, PYTHONDONTWRITEBYTECODE="1",
                   OPENBLAS_NUM_THREADS="1")
        argv = [os.environ["BLENDER"], "--factory-startup", "-b", "--disable-autoexec",
                "-t", "4", "--python-exit-code", "1", str(model), "-P",
                str(ROOT / "delivery_check_native.py"), "--", str(model), str(request), str(response)]
        proc = subprocess.run(argv, cwd=td, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=300)
        check(proc.returncode == 0 and response.is_file(), "Blender delivery check failed: "
              + proc.stdout.decode("utf-8", errors="replace")[-900:])
        check(sha(model) == model_hash and sha(path) == spec_hash, "Delivery inputs changed during inspection")
        data = json.loads(response.read_bytes())
        check(type(data.get("passed")) is bool and data.get("cold_open") is True,
              "Incomplete delivery report")
        data.update(model_sha256=model_hash, spec_sha256=spec_hash,
                    require_standalone=spec.get("require_standalone", False))
        return _wire(data), 0 if data["passed"] else 2
