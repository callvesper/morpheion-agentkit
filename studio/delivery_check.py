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
from storage import ROOT, sha

USAGE = "inspect --delivery MODEL.blend --spec checks.json | inspect --delivery MODEL.blend --list | inspect --delivery --example [multi]"
AXES = {"width": 0, "depth": 1, "height": 2}
COUNTS = {"boundary_edges", "non_manifold_edges", "loose_edges", "loose_vertices",
          "degenerate_triangles", "self_intersections"}


def check(ok, message):
    # The task adapter also validates these specifications without NumPy or Blender.
    if not ok:
        raise ValueError(message)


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


def example_multi():
    return dict(unit="mm", require_standalone=True, objects=[
        dict(object="shell", dimensions={"height": {"target": 34, "tolerance": 0.1}},
             geometry={"non_manifold_edges": 0, "self_intersections": 0}),
        dict(object="insert", geometry={"loose_vertices": 0, "self_intersections": 0})],
        relations=[dict(a="shell", b="insert", min_gap_mm=0.1, max_gap_mm=0.5, max_intersections=0)])


def _object(spec, *, allow_empty=False):
    name = spec.get("object", "")
    check("object" not in spec or (isinstance(name, str) and name.strip() and "\x00" not in name),
          "object must be a non-empty mesh object name")
    dims, counts = spec.get("dimensions", {}), spec.get("geometry", {})
    check(type(dims) is dict and type(counts) is dict and (allow_empty or dims or counts) and len(dims) <= 64,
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
    return name


def read_spec(raw):
    spec = json.loads(raw, object_pairs_hook=_unique)
    check(type(spec) is dict and spec.get("unit") == "mm", "Expected a delivery specification in mm. " + USAGE)
    if set(spec) == {"unit", "inventory"} and spec["inventory"] is True:
        return spec
    check(type(spec.get("require_standalone", False)) is bool, "require_standalone must be boolean")
    common = {"unit", "require_standalone"}
    criteria = {"object", "dimensions", "geometry"}
    if "objects" not in spec:
        check(spec.keys() <= common | criteria, "Unexpected delivery field. " + USAGE)
        _object(spec)
        return spec
    check(spec.keys() <= common | {"objects", "relations"}, "Use either object or objects")
    rows, pairs = spec["objects"], spec.get("relations", [])
    check(type(rows) is list and 1 <= len(rows) <= 256, "objects must contain 1–256 mesh checks")
    check(type(pairs) is list and len(pairs) <= 512, "relations must be a list of up to 512 pairs")
    requested, seen = set(), set()
    for row in rows:
        check(type(row) is dict and "object" in row and row.keys() <= criteria, "Expected a named object with criteria")
        name = _object(row, allow_empty=True)
        check(name not in requested, "Duplicate object in specification: " + name)
        requested.add(name)
    used = set()
    for pair in pairs:
        check(type(pair) is dict and {"a","b"} < pair.keys() <= {
            "a","b","min_gap_mm","max_gap_mm","max_intersections"
        }, "Each relation needs two objects and at least one limit")
        a, b = pair["a"], pair["b"]
        check(all(type(x) is str and x.strip() for x in (a, b)) and a != b,
              "Relation endpoints a and b must be different object names")
        missing = [dict(object=x) for x in (a, b) if x not in requested]
        check(not missing, f"relations[{len(seen)}] 缺少端点声明。请在 objects 中添加 "
              + ", ".join(json.dumps(x, ensure_ascii=False) for x in missing))
        key = frozenset((a,b))
        check(key not in seen, "Duplicate relation")
        seen.add(key)
        used.update(key)
        lo, hi, cap = pair.get("min_gap_mm", 0), pair.get("max_gap_mm", 1e12), pair.get("max_intersections", 0)
        check(_number(lo) and _number(hi) and 0 <= lo <= hi and type(cap) is int and cap >= 0,
              "Invalid gap limits or intersection count")
    check(all(row.get("dimensions") or row.get("geometry") or row["object"] in used for row in rows),
          "Each object needs an explicit criterion or relation")
    return spec


def _wire(data):
    # The outer CLI serializer maps some existing ASCII aliases (e.g. dimensions).
    return json_io.loads(json.dumps(data, allow_nan=False))


def command(args):
    if args == ["--example"]:
        return _wire(example()), 0
    if args == ["--example", "multi"]:
        return _wire(example_multi()), 0
    listing = len(args) == 2 and args[1] == "--list"
    check(listing or (len(args) == 3 and args[1] == "--spec"), USAGE)
    model = Path(args[0]).resolve(strict=True)
    check(model.is_file() and model.suffix.lower() == ".blend", USAGE)
    model_hash = sha(model)
    if listing:
        spec = dict(unit="mm", inventory=True)
    else:
        path = Path(args[2]).resolve(strict=True)
        check(path.is_file() and path.suffix.lower() == ".json" and path.stat().st_size <= 1024 * 1024, USAGE)
        raw = path.read_bytes()
        spec = read_spec(raw)
        check("inventory" not in spec, "Use --list to inspect object names without testing a specification")
        spec_hash = hashlib.sha256(raw).hexdigest()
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
        check(sha(model) == model_hash and (listing or sha(path) == spec_hash), "Delivery inputs changed during inspection")
        data = json.loads(response.read_bytes())
        check(type(data.get("passed")) is bool and data.get("cold_open") is True,
              "Incomplete delivery report")
        if "runtime_devices" in data:
            from environment_probe import attach_environment
            attach_environment(data)
        if listing:
            check(data.get("inventory") is True, "Expected mesh inventory")
            data.pop("passed")
            data.update(model_sha256=model_hash, acceptance=0)
            return _wire(data), 0
        data.update(model_sha256=model_hash, spec_sha256=spec_hash,
                    require_standalone=spec.get("require_standalone", False))
        return _wire(data), 0 if data["passed"] else 2
