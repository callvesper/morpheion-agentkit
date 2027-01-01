"""Read-only, factory-started Blender process for delivery_check.py."""
from collections import Counter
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


def dependencies():
    # One weak append record per data block. Subtract occurrences, not paths:
    # the same file can also be a real, unpacked dependency.
    paths = Counter(filter(None, bpy.utils.blend_paths(absolute=True, packed=True)))
    weak = Counter(bpy.path.abspath(block.library_weak_reference.filepath)
                   for block in bpy.data.user_map() if block.library_weak_reference)
    return dict(recorded_paths=len(paths), weak_reference_paths=len(paths & weak),
                external_paths=len(paths - weak), linked_libraries=len(bpy.data.libraries))


def inventory_row(frame, name, counts):
    """Measure one evaluated surface. A missing measurement must never look like a zero span."""
    row = dict(object=name, dimensions_mm=None, bounds_mm=None)
    if counts[name] != 1:
        return dict(row, issues=["AMBIGUOUS_OBJECT"])
    if frame.c.scene.unit_settings.system == "NONE":
        return dict(row, issues=["PHYSICAL_UNITS_UNDEFINED"])
    try:
        obj = frame.evaluated(name)
        if not obj.is_evaluated or obj.type != "MESH":
            return dict(row, issues=["EVALUATION_UNAVAILABLE"])
        data = obj.data
        if not data.vertices or not data.polygons:
            return dict(row, issues=["EMPTY_SURFACE"])
        # Use the same transformed vertices as --spec. Rotating a local bounding
        # box instead can overestimate the world span of an irregular object.
        data.calc_loop_triangles()
        mesh = frame.surface(name)
        v, f = mesh["v"], mesh["f"]
        if not len(f):
            return dict(row, issues=["EMPTY_SURFACE"])
        if not np.bincount(f.ravel(), minlength=len(v)).all():
            return dict(row, issues=["DIMENSIONS_REQUIRE_SURFACE_VERTICES"])
        low, high = v.min(axis=0), v.max(axis=0)
        row.update(bounds_mm=[low.tolist(), high.tolist()], dimensions_mm=(high - low).tolist())
    except (ValueError, RuntimeError, ArithmeticError):
        row["issues"] = ["INVALID_SURFACE"]
    finally:
        # The inventory never needs relations or previously measured geometry.
        frame.meshes.pop(name, None)
    return row


def inspect_object(frame, spec, result, selected, surfaces):
    problems = result["issues"]
    data = frame.evaluated(selected).data
    data.calc_loop_triangles()
    if not data.vertices or not data.loop_triangles:
        problems.append("EMPTY_SURFACE")
        return result
    mesh = frame.surface(selected)
    surfaces[selected] = mesh
    limits = spec.get("geometry", {})
    counts = geometry(mesh, data, limits)
    result.update(geometry=counts, geometry_maxima=limits)
    for key, maximum in limits.items():
        if counts[key] > maximum:
            problems.append("GEOMETRY_LIMIT:" + key)
    if frame.c.scene.unit_settings.system == "NONE":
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


def inspect_relation(rule, surfaces, physical, budget):
    from delivery_distance import relation

    problems = []
    row = dict(spec=rule, gap_mm=None, intersections=None, issues=problems)
    a, b = rule["a"], rule["b"]
    if a not in surfaces or b not in surfaces:
        problems.append("MISSING_SURFACE")
    elif surfaces[a] is None or surfaces[b] is None:
        problems.append("RELATION_UNRESOLVED")
        row["reason"] = "Relation capture budget exceeded"
    elif not physical and ("min_gap_mm" in rule or "max_gap_mm" in rule):
        problems.append("PHYSICAL_UNITS_UNDEFINED")
    else:
        try:
            data = relation(surfaces[a], surfaces[b], budget=budget)
            distance, count = data["distance_mm"], data["intersection_pairs"]
            check(np.isfinite(distance) and distance >= 0 and type(count) is int and count >= 0,
                  "Invalid relation measurements")
        except ValueError as exc:
            problems.append("RELATION_UNRESOLVED")
            row["reason"] = str(exc)[:200]
        else:
            row.update(gap_mm=distance if physical else None, intersections=count)
            if "min_gap_mm" in rule and distance < rule["min_gap_mm"]:
                problems.append("GAP_BELOW_MIN")
            if "max_gap_mm" in rule and distance > rule["max_gap_mm"]:
                problems.append("GAP_ABOVE_MAX")
            if "max_intersections" in rule and count > rule["max_intersections"]:
                problems.append("INTERSECTION_LIMIT")
    row["passed"] = not problems
    return row


def inspect(spec):
    c = bpy.context
    scene = c.scene
    units = scene.unit_settings
    problems = []
    result = dict(cold_open=True, blender=bpy.app.version_string, scene=scene.name,
                  frame=scene.frame_current_final, unit_system=units.system, scale_length=units.scale_length,
                  issues=problems, **dependencies())
    if spec.get("require_standalone") and (result["external_paths"] or result["linked_libraries"]):
        problems.append("EXTERNAL_DEPENDENCY")
    names = [o.name for o in c.view_layer.objects if o.type == "MESH"]
    counts = Counter(o.name for o in scene.objects)
    frame = Frame(c)
    if spec.get("inventory"):
        listed = sorted(names)[:4096]
        result.update(inventory=True, mesh_candidates=listed, mesh_count=len(names),
                      inventory_truncated=len(names) > len(listed),
                      mesh_inventory=[inventory_row(frame, name, counts) for name in listed])
        if units.system != "NONE":
            result["mm_per_blender_unit"] = frame.units
        return result
    if "objects" not in spec:
        selected = spec.get("object")
        if selected is None and len(names) == 1:
            selected = names[0]
        if selected not in names or counts[selected] != 1:
            result.update(mesh_candidates=names[:32], mesh_count=len(names))
            problems.append("AMBIGUOUS_OBJECT" if names and (selected is None or selected in names) else "MESH_NOT_FOUND")
            return result
        result["object"] = selected
        return inspect_object(frame, spec, result, selected, {})

    from delivery_distance import Budget

    budget = Budget()
    remaining = budget.faces
    surfaces = {}
    needed = {r[k] for r in spec.get("relations", []) for k in ("a", "b")}
    result.update(objects=[], relations=[], mesh_count=len(names))
    if units.system != "NONE":
        result["mm_per_blender_unit"] = frame.units
    for index, rule in enumerate(spec["objects"]):
        name = rule["object"]
        row = dict(object=name, issues=[])
        if not counts[name]:
            row["issues"].append("MESH_NOT_FOUND")
        elif counts[name] > 1:
            row["issues"].append("AMBIGUOUS_OBJECT")
        elif scene.objects[name].type != "MESH":
            row["issues"].append("NOT_MESH")
        elif name not in names:
            row["issues"].append("OBJECT_NOT_IN_VIEW_LAYER")
        else:
            try:
                inspect_object(frame, rule, row, name, surfaces)
            except (ValueError, RuntimeError, ArithmeticError) as exc:
                # A bad transform on one object must not erase unrelated measurements.
                row["issues"].append("INVALID_SURFACE")
                row["reason"] = str(exc)[:200]
                surfaces.pop(name, None)
            finally:
                frame.meshes.pop(name, None)
                if name not in needed:
                    surfaces.pop(name, None)
            # Bound retained geometry even before the pairwise checks start.
            if name in surfaces:
                size = len(surfaces[name]["f"])
                if size <= remaining:
                    remaining -= size
                else:
                    surfaces[name] = None
        row["passed"] = not row["issues"]
        if not row["passed"]:
            problems.append(f"OBJECT_FAILED:{index}")
        result["objects"].append(row)

    for index, rule in enumerate(spec.get("relations", [])):
        row = inspect_relation(rule, surfaces, units.system != "NONE", budget)
        if not row["passed"]:
            problems.append(f"RELATION_FAILED:{index}")
        result["relations"].append(row)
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
    try:
        from environment_probe import device_probe
        result["runtime_devices"] = device_probe()
    except Exception:
        # Optional diagnostics must never prevent delivery checks.
        result["runtime_device_issues"] = ["DEVICE_PROBE_FAILED"]
    response.write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
