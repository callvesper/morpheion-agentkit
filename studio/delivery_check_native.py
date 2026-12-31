"""Read-only, factory-started Blender process for delivery_check.py."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from delivery_check import AXES, read_spec
from morpheion_core.core import check
from morpheion_core.live import Frame, array, self_hits, tree
from morpheion_core.profile_field import segments


def geometry(mesh, data, limits):
    v, f = mesh["v"], mesh["f"]
    uses = np.bincount(array(data.loops, "edge_index", dtype="i").ravel(), minlength=len(data.edges))
    counts = dict(vertices=len(v), triangles=len(f), edges=len(uses),
                  boundary_edges=int((uses == 1).sum()), non_manifold_edges=int((uses != 2).sum()),
                  loose_edges=int((uses == 0).sum()), loose_vertices=int(len(v) - len(np.unique(f))))
    if "degenerate_triangles" in limits:
        a, b, c = v[f].transpose(1, 0, 2)
        counts["degenerate_triangles"] = int((np.linalg.norm(np.cross(b - a, c - a), axis=1) == 0).sum())
    if "self_intersections" in limits:
        counts["self_intersections"] = self_hits(mesh, tree(mesh))
    return counts


def diameter_band(mesh, limits, low, high):
    """Envelope in a horizontal slab. Include triangle cuts at both ends, even between rings."""
    v, f = mesh["v"], mesh["f"]
    z = v[:, 2] - low[2]
    height = high[2] - low[2]
    a, b = limits
    if b > height + max(1e-7, height * 1e-6):
        return None
    a, b = min(a, height), min(b, height)
    samples = [v[(z >= a) & (z <= b), :2]]
    for plane in sorted({a, b}):
        samples.append(segments(v, f, z - plane).reshape(-1, 3)[:, :2])
    pts = np.concatenate(samples)
    if not len(pts):
        return None
    span = np.ptp(pts, axis=0)
    center = (low[:2] + high[:2]) / 2
    return dict(span_x_mm=float(span[0]), span_y_mm=float(span[1]),
                radial_diameter_mm=float(2 * np.linalg.norm(pts - center, axis=1).max()))


def inspect(spec):
    c = bpy.context
    scene = c.scene
    units = scene.unit_settings
    paths = set(filter(None, bpy.utils.blend_paths(absolute=True, packed=True)))
    problems = []
    result = dict(cold_open=True, blender=bpy.app.version_string, scene=scene.name,
                  frame=scene.frame_current_final, unit_system=units.system, scale_length=units.scale_length,
                  external_paths=len(paths), linked_libraries=len(bpy.data.libraries), issues=problems)
    if spec.get("require_standalone") and (paths or bpy.data.libraries):
        problems.append("EXTERNAL_DEPENDENCY")
    names = [o.name for o in c.view_layer.objects if o.type == "MESH"]
    selected = spec.get("object")
    if selected is None and len(names) == 1:
        selected = names[0]
    if selected not in names or sum(ob.name == selected for ob in scene.objects) != 1:
        result["mesh_candidates"] = names[:32]
        result["mesh_count"] = len(names)
        problems.append("AMBIGUOUS_OBJECT" if names and (selected is None or selected in names) else "MESH_NOT_FOUND")
        return result
    result["object"] = selected
    frame = Frame(c)
    data = frame.evaluated(selected).data
    data.calc_loop_triangles()
    if not data.vertices or not data.loop_triangles:
        problems.append("EMPTY_SURFACE")
        return result
    mesh = frame.surface(selected)
    limits = spec.get("geometry", {})
    counts = geometry(mesh, data, limits)
    result.update(geometry=counts, geometry_maxima=limits)
    for key, maximum in limits.items():
        if counts[key] > maximum:
            problems.append("GEOMETRY_LIMIT:" + key)
    if units.system == "NONE":
        if spec.get("dimensions"):
            problems.append("PHYSICAL_UNITS_UNDEFINED")
        return result
    result["mm_per_blender_unit"] = frame.units
    if counts["loose_vertices"]:
        # Loose vertices could silently inflate a bounding box without adding a surface.
        if spec.get("dimensions"):
            problems.append("DIMENSIONS_REQUIRE_SURFACE_VERTICES")
        return result
    v = mesh["v"]
    low, high = v.min(axis=0), v.max(axis=0)
    result["world_bounds_mm"] = [low.tolist(), high.tolist()]
    result["dimensions"] = {}
    for key, rule in spec.get("dimensions", {}).items():
        row = dict(target_mm=rule["target"], tolerance_mm=rule["tolerance"])
        result["dimensions"][key] = row
        if key in AXES:
            row["actual_mm"] = float((high - low)[AXES[key]])
            values = {"actual_mm": row["actual_mm"]}
        else:
            row["z_mm"] = rule["z_mm"]
            values = diameter_band(mesh, rule["z_mm"], low, high)
            if values is None:
                row.update(actual_mm=None, passed=False)
                problems.append("MISSING_BAND:" + key)
                continue
            row.update(values)
            row["actual_mm"] = values["radial_diameter_mm"]
        delta = max(abs(value - rule["target"]) for value in values.values())
        row.update(max_error_mm=delta, passed=delta <= rule["tolerance"])
        if not row["passed"]:
            problems.append("DIMENSION_OUT_OF_TOLERANCE:" + key)
    return result


def main():
    model, request, response = map(Path, sys.argv[sys.argv.index("--") + 1:])
    check(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute
          and bpy.data.filepath and model.samefile(bpy.data.filepath) and not response.exists(),
          "Expected a fresh, read-only Blender delivery check")
    spec = read_spec(request.read_bytes())
    result = inspect(spec)
    if bpy.app.autoexec_fail:
        result["issues"].append("AUTOEXEC_BLOCKED")
    result["passed"] = not result["issues"]
    response.write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
