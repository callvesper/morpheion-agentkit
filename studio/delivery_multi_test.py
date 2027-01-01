"""End-to-end checks for evaluated assemblies in real, temporary Blender projects."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from delivery_check import read_spec
from runtime_paths import resolve
from storage import ROOT

FIXTURE = '''
from pathlib import Path
import bpy
import sys

folder = Path(sys.argv[-1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = .001

def save(name):
    bpy.ops.wm.save_as_mainfile(filepath=str(folder / (name + ".blend")), copy=True)

def box(name, xyz):
    bpy.ops.mesh.primitive_cube_add(size=2, location=xyz)
    obj = bpy.context.object
    obj.name = name
    return obj

a = box("A", (0,0,0))
mod = a.modifiers.new("two copies", "ARRAY")
mod.count = 2
mod.use_relative_offset = False
mod.use_constant_offset = True
mod.constant_offset_displace = (5,0,0)
b = box("乙", (7.5,0,0))
box("overlap", (0,.4,.5))
box("flattened", (0,0,0)).scale.z = 0
bpy.ops.object.add(type="MESH")
bpy.context.object.name = "empty"
bpy.ops.object.camera_add()
bpy.context.object.name = "camera"
save("sample")
scene.unit_settings.system = "NONE"
save("unitless")
scene.unit_settings.system = "METRIC"
bad = bpy.data.meshes.new("line")
bad.from_pydata([(1,0,0), (2,0,0), (3,0,0)], [], [(0,1,2)])
scene.collection.objects.link(bpy.data.objects.new("line", bad))
save("degenerate")

# Append-only provenance must not mask a real dependency sharing its path.
lib = folder / "source.blend"
material = bpy.data.materials.new("paint")
bpy.data.libraries.write(str(lib), {material, a})
with bpy.data.libraries.load(str(lib), link=False) as (src, dst):
    dst.materials = ["paint"]
b.data.materials.append(dst.materials[0])
save("appended")
img = bpy.data.images.new("source", width=1, height=1)
img.use_fake_user = True
img.filepath_raw = str(lib)
img.source = "FILE"
save("shared")
bpy.data.images.remove(img)
with bpy.data.libraries.load(str(lib), link=True) as (src, dst):
    dst.objects = ["A"]
scene.collection.objects.link(dst.objects[0])
save("linked")

# Inventory uses evaluated points, including shape keys and mirrored transforms.
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = .01
keyed = box("moved", (6,4,-1))
keyed.scale.x = -2
keyed.shape_key_add(name="Basis")
raised = keyed.shape_key_add(name="raised")
raised.data[0].co.z = 5
raised.value = .5
box("hidden", (0,0,0)).hide_viewport = True
loose = bpy.data.meshes.new("loose")
loose.from_pydata([(0,0,0),(0,1,0),(1,0,0),(90,90,90)], [], [(0,1,2)])
scene.collection.objects.link(bpy.data.objects.new("loose", loose))
for i in range(26):
    box("part %02d" % i, (i, i, i))
save("inventory")
'''


def object_rule(name):
    return dict(object=name, geometry={"boundary_edges": 0, "loose_vertices": 0})


class MultiDelivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="multi delivery ")
        cls.addClassCleanup(temp.cleanup)
        cls.folder = Path(temp.name)
        script = cls.folder / "fixture.py"
        script.write_text(FIXTURE, encoding="utf-8")
        blender = resolve()[0]
        p = subprocess.run([blender, "-b", "--factory-startup", "--disable-autoexec", "-t", "4",
                            "--python-exit-code", "1", "-P", str(script), "--", str(cls.folder)],
                           cwd=cls.folder, capture_output=True, timeout=60)
        if p.returncode:
            raise AssertionError((p.stdout + p.stderr)[-1200:])

    def inspect(self, stem, rc=0, **spec):
        source = self.folder / (stem + ".blend")
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        if spec:
            path = self.folder / "assembly.json"
            path.write_text(json.dumps(dict(unit="mm", **spec)), encoding="utf-8")
            args = ["--spec", path]
        else:
            args = ["--list"]
        if spec:
            args.append("--next")
        p = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", ROOT / "runtime_paths.py",
                            "inspect", "--delivery", source, *args], cwd=self.folder, capture_output=True,
                           encoding="utf-8", timeout=60)
        self.assertEqual(rc, p.returncode, (p.stdout[-1000:], p.stderr[-300:]))
        result = json.loads(p.stdout)
        self.assertEqual(result["model_sha256"], before)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)
        if spec:
            self.assertEqual(result["passed"], rc == 0)
            steps = result["measurement_diagnosis"]["model_steps"]
            self.assertEqual(steps[0]["model_rule"] == "delivery_review", rc == 0, steps[:1])
        return result

    def test_evidence_and_diagnosis(self):
        from morpheion_core import json_io
        from task_evidence import _delivery
        from diagnosis import diagnose
        objects = [dict(object_rule("A"), dimensions=dict(width=dict(target=7, tolerance=.01))),
                   object_rule("乙")]
        pair = dict(a="A", b="乙", max_gap_mm=.55, max_intersections=0)
        result = self.inspect("sample", objects=objects, relations=[pair], require_standalone=True)
        refs = [{"sha256":result["model_sha256"]},
                {"sha256":result["spec_sha256"],"文件":str(self.folder/"assembly.json")}]
        def assess():
            return _delivery(json_io.loads(json.dumps(result)), refs)
        self.assertTrue(all(not v for v in assess().values()))
        result["relations"][0]["gap_mm"] = 0.8
        self.assertEqual(assess()["delivery"], ["relations.0"])
        decision = diagnose([json_io.loads(json.dumps(result))])
        self.assertEqual(decision["步骤"][0]["规则"], "delivery_relation")
        result["objects"][1]["geometry"]["boundary_edges"] = 4
        self.assertEqual(assess()["topology"], ["objects.1.geometry.boundary_edges"])
        self.assertFalse(assess()["dimensional_accuracy"])
        result["objects"].reverse()
        self.assertTrue(all(assess().values()))

    def test_inventory(self):
        result = self.inspect("sample")
        self.assertTrue(result["inventory"])
        self.assertNotIn("passed", result)
        self.assertFalse(result["inventory_truncated"])
        self.assertEqual(result["mesh_count"], 5)
        self.assertEqual(result["mesh_candidates"], sorted(["A","乙","overlap","empty","flattened"]))
        self.assertEqual([r["object"] for r in result["mesh_inventory"]], result["mesh_candidates"])
        rows = {r["object"]: r for r in result["mesh_inventory"]}
        self.assertEqual([round(v, 5) for v in rows["A"]["dimensions_mm"]], [7, 2, 2])
        self.assertEqual([[round(v, 5) for v in end] for end in rows["A"]["bounds_mm"]],
                         [[-1, -1, -1], [6, 1, 1]])
        self.assertEqual(rows["empty"]["issues"], ["EMPTY_SURFACE"])
        self.assertEqual(rows["flattened"]["issues"], ["INVALID_SURFACE"])
        for key in ["empty", "flattened"]:
            self.assertIsNone(rows[key]["dimensions_mm"])
            self.assertIsNone(rows[key]["bounds_mm"])

    def test_inventory_units_and_duplicates(self):
        unitless = self.inspect("unitless")
        self.assertNotIn("mm_per_blender_unit", unitless)
        for row in unitless["mesh_inventory"]:
            self.assertEqual(row["issues"], ["PHYSICAL_UNITS_UNDEFINED"])
            self.assertIsNone(row["dimensions_mm"])
            self.assertIsNone(row["bounds_mm"])
        linked = self.inspect("linked")
        a = next(r for r in linked["mesh_inventory"] if r["object"] == "A")
        self.assertEqual(a["issues"], ["AMBIGUOUS_OBJECT"])
        self.assertIsNone(a["dimensions_mm"])

    def test_large_inventory_preserves_world_measurements(self):
        result = self.inspect("inventory")
        self.assertEqual(result["mesh_count"], 29)
        rows = {r["object"]: r for r in result["mesh_inventory"]}
        self.assertEqual(list(rows), result["mesh_candidates"])
        self.assertEqual(rows["loose"]["issues"], ["DIMENSIONS_REQUIRE_SURFACE_VERTICES"])
        self.assertEqual(rows["hidden"]["issues"], ["EVALUATION_UNAVAILABLE"])
        self.assertAlmostEqual(result["mm_per_blender_unit"], 10, places=5)
        moved = rows["moved"]
        self.assertEqual([round(v, 5) for v in moved["dimensions_mm"]], [40, 20, 30])
        self.assertEqual([[round(v, 5) for v in end] for end in moved["bounds_mm"]],
                         [[40, 30, -20], [80, 50, 10]])
        spec = self.inspect("inventory", objects=[object_rule("moved")])
        self.assertEqual(moved["bounds_mm"], spec["objects"][0]["world_bounds_mm"])

    def test_world_dimensions_and_gap(self):
        width = dict(width=dict(target=7, tolerance=.001))
        items = [dict(object_rule("A"), dimensions=width), object_rule("乙")]
        pair = dict(a="A", b="乙", min_gap_mm=.49, max_gap_mm=.51, max_intersections=0)
        result = self.inspect("sample", objects=items, relations=[pair])
        self.assertEqual(result["objects"][0]["geometry"]["triangles"], 24)
        self.assertTrue(all(row["passed"] for row in result["objects"]))
        row = result["relations"][0]
        self.assertEqual(row["spec"], pair)
        self.assertTrue(row["passed"])
        self.assertAlmostEqual(row["gap_mm"], .5, places=5)
        self.assertEqual(row["intersections"], 0)
        bad = self.inspect("unitless", 2, objects=items, relations=[pair])
        self.assertIn("PHYSICAL_UNITS_UNDEFINED", bad["relations"][0]["issues"])

    def test_partial_failed_and_crossing(self):
        names = ["A", "乙", "overlap", "camera", "missing", "empty", "flattened"]
        items = list(map(object_rule, names))
        items[1]["dimensions"] = dict(width=dict(target=4, tolerance=.01))
        pairs = [dict(a="A", b="乙", max_gap_mm=.1),
                 dict(a="A", b="overlap", min_gap_mm=.1, max_intersections=0),
                 dict(a="A", b="missing", max_intersections=0)]
        result = self.inspect("sample", 2, objects=items, relations=pairs)
        self.assertEqual([r["object"] for r in result["objects"]], names)
        self.assertEqual([r["passed"] for r in result["objects"]], [True,False,True,False,False,False,False])
        self.assertEqual([r["issues"][0] for r in result["objects"][3:]],
                         ["NOT_MESH","MESH_NOT_FOUND","EMPTY_SURFACE","INVALID_SURFACE"])
        gap, cross, missing = result["relations"]
        self.assertEqual(gap["issues"], ["GAP_ABOVE_MAX"])
        self.assertEqual(cross["gap_mm"], 0)
        self.assertGreater(cross["intersections"], 0)
        self.assertEqual(cross["issues"], ["GAP_BELOW_MIN","INTERSECTION_LIMIT"])
        self.assertIsNone(missing["gap_mm"])
        self.assertIsNone(missing["intersections"])
        self.assertIn("MISSING_SURFACE", missing["issues"])
        self.assertIn("OBJECT_FAILED:1", result["issues"])
        self.assertIn("RELATION_FAILED:0", result["issues"])

    def test_unresolved_is_not_zero(self):
        pair = dict(a="A", b="line", max_intersections=0)
        rows = [dict(object=name) for name in ("A", "line")]
        result = self.inspect("degenerate", 2, objects=rows, relations=[pair])
        row = result["relations"][0]
        self.assertIn("RELATION_UNRESOLVED", row["issues"])
        self.assertIsNone(row["intersections"])
        self.assertIsNone(row["gap_mm"])

    def test_dependencies(self):
        args = dict(require_standalone=True, objects=[object_rule("A"), object_rule("乙")])
        weak = self.inspect("appended", **args)
        self.assertEqual(weak["weak_reference_paths"], 1)
        self.assertEqual(weak["external_paths"], 0)
        shared = self.inspect("shared", 2, **args)
        self.assertEqual(shared["weak_reference_paths"], 1)
        self.assertEqual(shared["external_paths"], 1)
        self.assertIn("EXTERNAL_DEPENDENCY", shared["issues"])
        linked = self.inspect("linked", 2, **args)
        self.assertGreater(linked["linked_libraries"], 0)
        self.assertIn("EXTERNAL_DEPENDENCY", linked["issues"])
        self.assertIn("AMBIGUOUS_OBJECT", linked["objects"][0]["issues"])
        self.assertTrue(linked["objects"][1]["passed"])

    def test_duplicate_checks_are_rejected_before_open(self):
        for spec in [dict(objects=[object_rule("A")]*2),
                     dict(objects=[object_rule("A"),object_rule("B")],
                          relations=[dict(a="A", b="B", max_gap_mm=.1), dict(a="B", b="A", min_gap_mm=1)])]:
            with self.assertRaises(ValueError):
                read_spec(json.dumps(dict(unit="mm", **spec)))
