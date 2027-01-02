"""Exercise intent contracts without starting a worker or touching user assets."""
import json
from pathlib import Path
import tempfile
import unittest

from cli import main
from diagnosis import example
from interface import dispatch
from intent_plan import GOALS, KEYS
from morpheion_core import json_io


def query(*args):
    data, code = dispatch(list(args), main)
    assert code == 0
    return json.loads(json_io.public_dumps(data))


def plan(doc, *extra):
    return query("plan", "--intent", json.dumps(doc), *extra)


class IntentPlan(unittest.TestCase):
    def test_independent_projection(self):
        key = "inspect --projection"
        info = query("help","inspect","--projection")
        self.assertEqual(info["tool"],key)
        self.assertIn(key,query("help","--index","独立验收")["model_tools"])
        result = plan(dict(goal="visual_comparison",inputs=["model.blend","check.json"]))
        row = result["entries"][0]
        self.assertEqual(row["tool"],key)
        self.assertIn("holdout_passed",row["required_evidence"])
        self.assertIn("human_review",row["required_evidence"])
        self.assertNotIn("coverage_warning",row)

    def test_large_spec(self):
        from itertools import combinations, islice
        objects = [dict(object=f"part{i}", geometry=dict(loose_edges=0),
                        dimensions=dict(height=dict(target=5,tolerance=.1))) for i in range(256)]
        relations = [dict(a=a["object"], b=b["object"], max_intersections=0)
                     for a,b in islice(combinations(objects,2),512)]
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)/"spec.json"
            path.write_text(json.dumps(dict(unit="mm",objects=objects,relations=relations,require_standalone=True)))
            result = query("plan","--from-spec",str(path))
            self.assertEqual(result["check_count"],1025)
            self.assertEqual(result["batch_count"],33)
            self.assertEqual(result["entries"][-1]["category"],"delivery")
            self.assertEqual(len(result["entries"]),1025)
        with self.assertRaises(ValueError):
            plan({"checks":[{"category":"delivery"}]*33})

    def test_catalog_and_paging(self):
        page = lambda *args: query("help", "--capabilities", *args, "--verbose")
        rows = []
        offset = 0
        while offset is not None:
            chunk = page("--limit", "100", "--offset", str(offset))
            rows.extend(chunk["entries"])
            offset = chunk["next_offset"]
            if offset is not None:
                self.assertEqual(offset, len(rows))
                self.assertTrue(chunk["entries"])
        self.assertEqual(len(rows), len(KEYS))
        self.assertEqual({r["tool"] for r in rows}, set(KEYS))
        self.assertNotIn("__utf8_", json.dumps(rows))
        self.assertEqual(page("--offset", "3", "--limit", "2")["entries"], rows[3:5])
        self.assertEqual(page("--category", "delivery", "--input", ".blend")["count"], 1)
        row = page("--tool", "inspect --delivery")["entries"][0]
        self.assertEqual(row["required_inputs"], ["input.blend", "spec.json"])
        self.assertTrue(row["supports_next"])
        self.assertEqual(page("--tool", "export")["entries"][0]["required_inputs"], ["input.json"])
        self.assertNotIn("hits.json", page("--tool", "contact")["entries"][0]["required_inputs"])
        self.assertEqual(page("--group", "engineering", "--tool", "export")["count"], 1)

    def test_categories_and_context(self):
        doc = query("plan", "--intent-schema")["example"]
        data = plan(doc)
        self.assertEqual([r["category"] for r in data["entries"]], list(GOALS))
        self.assertEqual([r["tool"] for r in data["entries"]].count("inspect --delivery"), 4)
        self.assertEqual(data["acceptance"], 0)
        spec_only = plan({"goal": "topology", "inputs": ["spec.json"]})["entries"][0]
        self.assertEqual(spec_only["tool"], "inspect --delivery")
        self.assertEqual(spec_only["missing_inputs"], ["input.blend"])
        doc.update(goal="human-defined", region="left", constraints=["preserve_weights", "custom"],
                   poses=["rest", "bent"], symptoms=["penetration", "unclassified"],
                   inputs=["assembly.json", "rulers.json"])
        data = plan(doc)
        self.assertEqual(data["entries"][1]["tool"], "measure")
        self.assertEqual(data["entries"][1]["missing_inputs"], [])
        self.assertEqual(data["entries"][1]["selection_reason"], "inputs")
        self.assertEqual(data["symptom_checks"][0]["tool"], "contact")
        self.assertEqual(data["unresolved_symptoms"], ["unclassified"])
        self.assertEqual(len(data["constraints"]), 2)
        self.assertEqual(data["entries"][0]["region"], "left")
        self.assertNotIn("__utf8_", json.dumps(data))
        self.assertTrue(data["diagnosis_only"])

    def test_explicit_choice_and_measurements(self):
        doc = {"checks": [{"category": "delivery", "tool": "project"}]}
        self.assertTrue(plan(doc)["entries"][0]["coverage_warning"])
        data = plan(doc, "--input", json_io.dumps(example()))
        self.assertEqual(data["recommended_tool"], data["measurement_diagnosis"]["recommended_tool"])
        self.assertNotEqual(data["recommended_tool"], "project")
        self.assertEqual(plan({"tool":"mesh --lod"})["entries"][0]["tool"], "mesh --lod")
        self.assertEqual(plan({"goal":"improve_joint_deformation"})["entries"][0]["category"], "deformation")
        self.assertEqual(plan({"symptoms":["unmapped"]})["entries"], [])

    def test_invalid(self):
        for doc in [{}, {"checks":["delivery"]}, {"goal":1}, {"tool":"loft; touch x"},
                    {"checks":[{"category":"missing"}]}, {"constraints":"weights"},
                    {"checks":[{"category":"deformation","path":"x"}]}, {"poses":[0]}, {"extra":[]}]:
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                plan(doc)
        for args in [["plan", "--intent", '{"tool":"mesh","tool":"help"}'],
                     ["help","--capabilities","--category","unknown"],
                     ["help","--capabilities","--limit","0"]]:
            with self.assertRaises(ValueError):
                query(*args)

    def test_text_fallback(self):
        text = lambda s: dispatch(["plan", s], main)[0]
        rows = text("曲面质量，尺寸精度，拓扑完整性，运动变形，交付检查")["待查"]
        self.assertEqual(sorted(i for r in rows for i in r["子句"]), list(range(1, 6)))
        self.assertTrue(all(r["子句"] for r in rows))
        self.assertEqual(text("尺寸精度 outline")["首选工具"], "outline")
        self.assertEqual(text("交付检查 project")["alternatives"], ["export", "inspect --delivery"])
        self.assertEqual(text("曲面质量 surface-pits")["首选工具"], "detail")
        self.assertNotIn("首选工具", text("不要检查 mesh"))
        result = text("肩部尖角，袖子穿手，腋下黑线，弯肘体积缩小，未回位，保护轮廓 UV 权重")
        self.assertEqual(len(result["约束"]), 3)
        self.assertEqual(sorted(i for r in result["待查"] for i in r["子句"]), list(range(1,7)))
