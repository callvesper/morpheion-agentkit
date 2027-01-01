"""Cross-process checks of the unpacked bridge and real, temporary CLI reports."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from release import inputs
from runtime_paths import resolve

STUDIO = Path(__file__).resolve().parent
BRIDGE = STUDIO.parent / "dsh-morpheion-agentkit/bridge.py"
CHECKS = [{"category": category} for category in
          ("surface_quality", "dimensional_accuracy", "topology", "deformation", "delivery")]
INSPECT = ["inspect", "--delivery", "model.blend", "--spec"]


def ascii_keys(pairs):
    if not all(k.isascii() for k, _ in pairs):
        raise AssertionError("Non-ASCII JSON key")
    return dict(pairs)


@unittest.skipUnless(BRIDGE.is_file(), "Run in source tree with DSH adapter")
class TaskEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(prefix="evidence probe ")
        cls.addClassCleanup(tmp.cleanup)
        base = Path(tmp.name)
        cls.work = base / "project"
        cls.work.mkdir()
        cls.bridge = base / "bridge.py"
        shutil.copyfile(BRIDGE, cls.bridge)
        runtime = base / "runtime"
        files = {}
        for name, payload in inputs().items():
            dest = runtime / "studio" / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(payload)
            files[name] = hashlib.sha256(payload).hexdigest()
        (runtime / "manifest.json").write_text(json.dumps(dict(files=files, archive=files["cli"])))
        blender, cls.python = resolve()
        cls.env = dict(os.environ, BLENDER=str(blender), MORPHEION_AGENTKIT_ISOLATED="1",
                       MORPHEION_AGENTKIT_LOG="0", OPENBLAS_NUM_THREADS="1",
                       BLENDER_USER_CONFIG=tmp.name, BLENDER_USER_SCRIPTS=tmp.name,
                       TMPDIR=tmp.name, HOME=tmp.name)
        shutil.copyfile(STUDIO / "samples/knob.json", cls.work / "knob.json")
        cls.call("execute", "fixture", argv=["export", "knob.json", "model.blend", "--verify"])
        cls.call("execute", "fixture", argv=["inspect", "--delivery", "--example"], output="rules.json")
        cls.rules = json.loads((cls.work / "rules.json").read_text())

    @classmethod
    def call(cls, op, task, code=0, **kwargs):
        run = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", cls.bridge, op, task, "-"],
                             input=json.dumps(kwargs), cwd=cls.work, env=cls.env, timeout=120,
                             capture_output=True, encoding="utf-8")
        if run.returncode != code:
            raise AssertionError(run.stdout[:1600] + run.stderr[-400:])
        return json.loads(run.stdout, object_pairs_hook=ascii_keys)

    def approve(self, task, item, *files, code=0):
        return self.call("review", task, code, item=item, state="已复测", note="核对数值", evidence=files)

    def test_search_modes(self):
        from tool_index import MODES
        for name in MODES:
            with self.subTest(mode=name):
                data = self.call("search","lookup",query=name,help=True)
                self.assertEqual(data["tool"],name)
                self.assertTrue(data["command_template"].startswith(name+" "))
        data = self.call("search","lookup",query="inspect   --delivery",help=True,verbose=True)
        self.assertEqual(data["required_inputs"],["input.blend","spec.json"])
        self.assertTrue(data["supports_next"])
        self.assertIn("--list",data["usage"])
        blender = self.call("search","lookup",query="blender",help=True)
        for example in blender["search_examples"]:
            result = self.call("search","lookup",**example)
            self.assertTrue(result.get("count") or result.get("model_usage"))
        self.assertEqual(blender["topic"],self.call("search","lookup",query="blender")["topic"])
        self.assertIn("delivery",self.call("search","lookup",query="inspect",help=True))
        self.assertIn("inspect --delivery",self.call("search","lookup",query="inspect --delivery")["model_tools"])
        self.assertEqual(len(self.call("search","lookup",query="版本")["build_id"]),64)
        for term in ("--index","inspect --delivery --list","views bad","stop; exit","inspect\n--delivery",
                     "unknown-tool","inspect --delivery model.blend",""):
            self.call("search","lookup",1,query=term,help=True)
        self.call("search","lookup",1,query="inspect --delivery",help=True,capabilities=True)
        self.assertFalse(self.call("status","lookup")["task_exists"])

    def test_errors_and_inventory_survive_bridge(self):
        for kwargs in (dict(argv=["sculpt", "", "head"]), dict(argv=["sculpt", "D" + "f"*20, "--list"])):
            error = self.call("execute", "bad", 1, **kwargs)
            self.assertEqual(error["exit_code"], 1)
            self.assertTrue(error["error_code"])
            self.assertTrue(error["error_message"])
            self.assertNotIn("sculpt_id", error)
        for flag in (True, False):
            result = self.call("search", "lookup", query="曲面 光顺 zebra curvature", help=flag)
            self.assertEqual(result["search_ranking"][0], "surface-scan")
            self.assertIn("surface-scan", result["model_tools"])
        reply = self.call("execute", "inventory", argv=["inspect", "--delivery", "model.blend", "--list"],
                          summary=True)
        brief = reply["model_results"]
        self.assertEqual(brief["mesh_inventory"][0]["object"], brief["mesh_candidates"][0])
        full = json.loads((self.work/reply["full_result"]).read_bytes())
        exact = self.call("execute", "inventory", argv=reply["report_argv"])["model_results"]["data"]
        self.assertEqual(exact, full["mesh_inventory"][0])
        self.assertEqual(brief["mesh_inventory"][0]["dimensions_mm"],
                         [round(v, 4) for v in exact["dimensions_mm"]])

    def test_plan_identity(self):
        intent = dict(checks=CHECKS, goal="复核成品", region="主体")
        self.assertEqual(len(self.call("plan", "plan", intent=intent, preview=True)["entries"]), 5)
        for free in (dict(tool="measure"), dict(symptoms=["dimension_error"])):
            self.call("plan", "plan", 1, intent=free)
            self.assertTrue(self.call("plan", "plan", preview=True, **free)["diagnosis_only"])
        self.call("plan", "plan", 1, intent=intent, constraints=["preserve_uv"])
        self.assertFalse(self.call("status", "plan")["task_exists"])
        ids = ["F1", "F2", "F3", "F4", "F5"]
        for kwargs in [dict(intent=intent), intent]:
            plan = self.call("plan", "plan", **kwargs)
            self.assertEqual(len(plan["model_plan"]["entries"]), 5)
            rows = plan["current_items"]
            self.assertEqual([r["id"] for r in rows], ids)
            self.assertTrue(all(not r["eligible"] and r["missing_evidence"] for r in rows))
        entry = self.call("plan", "plan", **{**intent, "checks": CHECKS[1:2]},
                          constraints=["preserve_uv"])["current_items"][0]
        self.assertEqual(entry["id"], "F6")
        self.assertEqual(entry["unverified_constraints"], ["preserve_uv"])

    def test_long_task(self):
        task = "many"
        checks = [dict(category="topology", region=f"piece-{n}") for n in range(32)]
        args = dict(checks=checks, constraints=["guard-" + "x"*150 + str(n) for n in range(10)])
        preview = self.call("plan", task, preview=True, **args)
        self.assertNotIn("full_result", preview)
        self.assertEqual(len(preview["entries"]), 32)
        built = self.call("plan", task, **args)
        self.assertEqual(len(built["current_items"]), 32)
        status = self.call("status", task, page=2)
        self.assertEqual(status["item_name"][0]["id"], "F7")
        self.assertEqual(status["model_unresolved"][-1], "F32")
        self.assertTrue((self.work / status["full_result"]).is_file())
        self.assertEqual(self.call("execute", task, argv=status["report_argv"])["model_results"]["level"], "detail")

    def test_multiple(self):
        task = "multiple"
        self.call("plan", task, checks=CHECKS)
        self.call("execute", task, argv=["inspect", "--delivery", "--example"], item="F2")
        error = self.approve(task, "F2", "rules.json", code=1)
        self.assertEqual(error["error_code"], "INCOMPLETE_EVIDENCE")
        self.assertIn("linked_measurement", error["missing_evidence"])
        self.assertIn("readable_evidence_file", self.approve(task, "F2", "unknown.json", code=1)["missing_evidence"])
        ids = ["F2", "F3", "F5"]
        result = self.call("execute", task, items=ids, argv=INSPECT + ["rules.json", "--next"], output="checked.json")
        self.assertEqual([r["id"] for r in result["bindings"] if r["eligible"]], ids, result)
        copy = self.work / "copy.json"
        shutil.copyfile(self.work / "checked.json", copy)
        self.assertIn("linked_report_path", self.approve(task, "F2", "copy.json", code=1)["missing_evidence"])
        # A valid receipt cannot be imported as evidence through a read-only viewer.
        self.call("plan", "replay", checks=[CHECKS[1]])
        replay = self.call("execute", "replay", item="F1", argv=["report", "checked.json"])
        self.assertFalse(replay["bindings"][0]["linked"])
        self.approve("replay", "F1", replay["full_result"], code=1)
        self.approve(task, "F2", "checked.json")
        self.approve(task, "F3", result["full_result"], "copy.json")
        self.approve(task, "F5", result["full_result"])
        status = self.call("status", task)
        self.assertEqual(status["model_unresolved"], ["F1", "F4"])
        self.assertEqual(status["item_name"][1]["full_result"], result["full_result"])
        self.assertEqual(len(status["item_name"][1]["report_sha256"]), 64)
        copy.write_text("{}")
        self.assertEqual(self.call("status", task)["model_unresolved"], ["F1", "F3", "F4"])
        self.approve(task, "F3", "checked.json", code=1)
        for rel in ["model.blend", "rules.json", "checked.json", result["full_result"]]:
            path = self.work / rel
            backup = path.read_bytes()
            try:
                path.write_bytes(backup + b" ")
                rows = self.call("status", task)["item_name"]
                self.assertEqual([r["model_status"] for r in rows if r["id"] in ids], ["需复核"] * 3)
                self.assertEqual(rows[1]["changed_files"], [rel])
                self.approve(task, "F2", "checked.json", code=1)
            finally:
                path.write_bytes(backup)
        self.call("review", task, item="F2", state="未覆盖", note="另有未测项")
        self.assertIn("new_measurement", self.approve(task, "F2", "checked.json", code=1)["missing_evidence"])

    def test_region_and_combined_failure(self):
        task = "regions"
        self.call("plan", task, checks=[dict(category="topology", region=r) for r in ("left", "right")])
        error = self.call("execute", task, 1, items=["F1","F2"], argv=INSPECT + ["rules.json"])
        self.assertEqual(error["error_code"], "MIXED_MEASUREMENT_REGIONS")
        self.assertEqual(self.call("status", task)["item_name"][0]["unverified_region"], "left")
        mixed = dict(self.rules, dimensions=dict(height=dict(target=35, tolerance=0.01)))
        (self.work / "mixed.json").write_text(json.dumps(mixed))
        task = "combined"
        self.call("plan", task, checks=CHECKS)
        result = self.call("execute", task, items=["F2","F3","F5"], argv=INSPECT + ["mixed.json","--next"])
        self.assertEqual(result["exit_code"], 2)
        self.assertEqual([b["criteria_met"] for b in result["bindings"]], [False, True, True])
        for row in result["bindings"]:
            self.assertFalse(row["eligible"])
            self.assertIn("combined_check_failed", row["missing_evidence"])
            self.assertNotIn("successful_cold_open", row["missing_evidence"])
            self.approve(task, row["id"], result["full_result"], code=1)

    def test_partial_and_failed(self):
        task = "partial"
        self.call("plan", task, checks=CHECKS)
        rules = self.rules
        for i, (spec, allowed) in enumerate([
            (dict(unit="mm", dimensions=rules["dimensions"]), ["F2"]),
            (dict(unit="mm", geometry=rules["geometry"]), ["F3"]),
            (dict(unit="mm", dimensions=dict(height=dict(target=35, tolerance=0.01))), []),
        ]):
            specfile = f"partial-{i}.json"
            (self.work / specfile).write_text(json.dumps(spec))
            result = self.call("execute", task, items=["F2", "F3", "F5"], argv=INSPECT + [specfile])
            self.assertEqual([r["id"] for r in result["bindings"] if r["eligible"]], allowed, result)
            self.assertEqual(result["exit_code"], 0 if allowed else 2)
            for item in ("F2", "F3", "F5"):
                self.approve(task, item, result["full_result"], code=int(item not in allowed))

    def test_whole_spec_one_cold_read(self):
        task = "whole"
        names = [f"P{i:02d}" for i in range(10)]
        parts = [dict(display_name=n, model_shape=dict(capped=True, segments=2, ring_points=16,
                      cross_sections=[[z, 8, 8] for z in (i*8, i*8+5)])) for i, n in enumerate(names)]
        checks = [dict(object="试样 · "+n, geometry=dict(boundary_edges=0),
                       dimensions=dict(height=dict(target=5, tolerance=.1))) for n in names]
        (self.work/"many.json").write_text(json.dumps(dict(model_parts=parts)))
        spec = self.work/"assembly.json"
        pairs = [dict(a=a["object"], b=b["object"], min_gap_mm=2, max_intersections=0)
                 for i,a in enumerate(checks) for b in checks[i+1:]][:14]
        spec.write_text(json.dumps(dict(unit="mm", objects=checks, relations=pairs, require_standalone=True)))
        argv = ["inspect", "--delivery", "many.blend", "--spec", spec.name]
        call = self.call
        call("execute",task,argv=["export","many.json","many.blend"])
        preview = call("plan",task,from_spec=spec.name,preview=True)
        self.assertEqual(preview["check_count"],35)
        planned = call("plan",task,from_spec=spec.name)
        ids = planned["item_batches"]
        self.assertEqual([len(x) for x in ids], [32,3])
        self.assertEqual(sum(ids,[]),[f"F{n}" for n in range(1,36)])
        self.assertEqual(call("plan",task,from_spec=spec.name)["item_batches"],ids)
        # Identical bytes at a different path cannot select this plan.
        shutil.copyfile(spec,self.work/"other.json")
        other = argv[:-1]+["other.json"]
        self.assertEqual(call("execute",task,1,bind_spec=True,argv=other)["error_code"],"SPEC_PLAN_REQUIRED")
        call("execute",task,1,bind_spec=True,items=ids[0],argv=argv)
        call("execute",task,1,bind_spec=True,argv=["status"])
        call("execute",task,1,items=sum(ids,[]),argv=argv)
        checked = call("execute",task,bind_spec=True,argv=argv,output="whole-proof.json")
        self.assertEqual(checked["binding_summary"]["eligible_count"],35,checked)
        self.assertTrue(checked["binding_summary"]["all_eligible"])
        for batch in ids:
            reply = call("execute",task,items=batch,reuse_report=checked["full_result"])
            self.assertEqual(reply["binding_summary"]["linked_count"],len(batch))
        self.approve(task,"F35",checked["full_result"])
        linked = call("execute",task,bind_spec=True,reuse_report="whole-proof.json")
        self.assertEqual(linked["binding_summary"], checked["binding_summary"])
        self.assertEqual(linked["full_result"],checked["full_result"])
        self.assertEqual(len(call("status",task)["recent_reports"]),1)
        self.assertEqual(call("status",task,page=6)["item_name"][-1]["model_status"],"已复测")
        spec.write_bytes(spec.read_bytes()+b" ")
        call("execute",task,1,bind_spec=True,argv=argv)
        call("execute",task,1,bind_spec=True,reuse_report=checked["full_result"])

    def test_pair_scope_and_reuse(self):
        task = "pair"
        call = self.call
        def shape(name, start, end):
            return dict(display_name=name, model_shape=dict(capped=True, segments=2, ring_points=16,
                        cross_sections=[[z, 8, 8] for z in (start, end)]))
        def save(name, data):
            (self.work / name).write_text(json.dumps(data))
        save("pair.json", dict(model_parts=[shape("Block",0,5),shape("盖",6.3,9)]))
        call("execute", task, argv=["export", "pair.json", "pair.blend"])
        relation = dict(a="试样 · Block", b="试样 · 盖", min_gap_mm=1, max_gap_mm=1.6, max_intersections=0)
        pair = dict(category="assembly_relation", region="clearance", target=relation)
        geom = dict(object="试样 · 盖", geometry=dict(boundary_edges=0))
        dims = dict(object="试样 · Block", dimensions=dict(height=dict(target=5, tolerance=.1)))
        checks = [pair, dict(category="topology", region="lid", target=geom),
                  dict(category="dimensional_accuracy", region="base", target=dims)]
        spec = dict(unit="mm", objects=[dims, geom], relations=[relation], require_standalone=True)
        save("pair-spec.json", spec)
        ids = ["F1","F2","F3"]
        self.assertEqual([r["id"] for r in call("plan", task, checks=checks)["current_items"]], ids)
        swapped = dict(pair, target=dict(relation, a="试样 · 盖", b="试样 · Block"))
        self.assertEqual(call("plan", task, checks=[swapped])["current_items"][0]["id"], "F1")
        planned = call("plan", task, from_spec="pair-spec.json")["current_items"]
        self.assertEqual(len(planned),4)
        call("plan", task, 1, from_spec="pair-spec.json", checks=checks)
        argv = ["inspect","--delivery","pair.blend","--spec","pair-spec.json","--next"]
        first = call("execute", task, items=ids, argv=argv, output="receipt.json")
        self.assertTrue(all(r["eligible"] for r in first["bindings"]),first)
        full = first["full_result"]
        previous = set((self.work/full).parent.glob("report-*.json"))
        linked = call("execute", task, items=[p["id"] for p in planned], reuse_report=full)
        self.assertTrue(linked["reused"] and all(r["eligible"] for r in linked["bindings"]),linked)
        self.assertEqual(linked["full_result"],full)
        self.assertEqual(previous, set((self.work/full).parent.glob("report-*.json")))
        self.approve(task,"F1",full)
        wrong = [dict(pair,target=dict(relation,b="other")),dict(pair,target=dict(relation,max_gap_mm=1.4))]
        extra = call("plan",task,checks=wrong)["current_items"]
        reply = call("execute",task,items=[r["id"] for r in extra],reuse_report="receipt.json")
        self.assertFalse(reply["reused"])
        self.assertEqual(reply["binding_summary"]["incomplete_count"], 2)
        missed = reply["bindings"]
        self.assertEqual([row["eligible"] for row in missed],[False,False])
        self.assertTrue(all(not row["linked"] for row in missed))
        call("plan","other-task",checks=[pair])
        call("execute","other-task",1,item="F1",reuse_report=full)
        call("execute",task,1,item="F1",reuse_report=full,argv=argv)
        shutil.copyfile(self.work/full,self.work/"clone.json")
        call("execute",task,1,item="F1",reuse_report="clone.json")
        call("review",task,item="F1",state="未覆盖",note="重新测量")
        call("execute",task,1,item="F1",reuse_report=full)
        for rel in (full,"receipt.json","pair.blend","pair-spec.json"):
            f = self.work/rel
            original = f.read_bytes()
            try:
                f.write_bytes(original + b" ")
                call("execute",task,1,item="F2",reuse_report=full)
            finally:
                f.write_bytes(original)
        # Control A: unrelated dimensions alone cannot fulfill the requested pair.
        save("dimensions.json",dict(unit="mm",objects=[dims,geom]))
        old = dict(pair, category="dimensional_accuracy")
        call("plan","gap", checks=[old,dict(category="dimensional_accuracy", region="gap")])
        incomplete = call("execute","gap",item="F1",argv=argv[:4]+["dimensions.json"])
        self.assertFalse(incomplete["bindings"][0]["eligible"])
        self.approve("gap","F1",incomplete["full_result"],code=1)
        text = call("execute","gap",item="F2",reuse_report=incomplete["full_result"])
        self.assertIn("structured_target_required",text["bindings"][0]["missing_evidence"])
        # Control B: the measured pair alone is sufficient for an explicit pair target.
        save("gap.json",dict(unit="mm",objects=[dict(object=k) for k in ("试样 · Block","试样 · 盖")],relations=[relation]))
        precise = call("execute","gap",item="F1",argv=argv[:4]+["gap.json"])
        self.assertTrue(precise["bindings"][0]["eligible"],precise)
        self.approve("gap","F1",precise["full_result"])

    def test_unlinked_review(self):
        task = "unlinked"
        self.call("plan",task,from_spec="rules.json")
        result = self.call("execute",task,argv=INSPECT+["rules.json"], output="unlinked.json")
        full = result["full_result"]
        self.assertIn(full, self.call("status",task)["recent_reports"])
        self.approve(task,"F1","unlinked.json")
        self.approve(task,"F2",full)
        self.assertEqual(self.call("status",task)["model_unresolved"],["F3"])

    @unittest.skipUnless(sys.platform=="linux" and shutil.which("g++"),"CPU preview")
    def test_visual_review(self):
        task = "visual"
        self.call("plan",task,checks=[dict(category="visual_comparison"),dict(category="surface_quality")])
        base = json.loads((self.work/"knob.json").read_bytes())
        base["cross_sections"][4][1] += 1
        (self.work/"before.json").write_text(json.dumps(base))
        self.call("execute",task,argv=["export","before.json","before.blend"])
        argv = ["views","--quick","model.blend","--reference","before.blend",
                "--gray","--size","160","180","--output","paired"]
        shot = self.call("execute",task,items=["F1","F2"],argv=argv)
        visual, numeric = shot["bindings"]
        sheet = self.work / shot["preview_sheet"]
        self.assertTrue(sheet.is_file())
        self.assertNotIn(shot["preview_sheet"], visual["review_images"])
        self.assertIn("review_images", self.approve(task,"F1",shot["full_result"],str(sheet),code=1)["missing_evidence"])
        self.assertTrue(visual["eligible"] and visual["visual_review_required"],shot)
        self.assertFalse(numeric["linked"] or numeric["eligible"])
        images = visual["review_images"]
        self.assertEqual(len(images),3)
        self.approve(task,"F1",shot["full_result"],images[0],code=1)
        self.approve(task,"F2",shot["full_result"],*images,code=1)
        self.approve(task,"F1",shot["full_result"],*images)
        self.assertEqual(self.call("status",task)["model_unresolved"],["F2"])
        for f in (*images[:1],"paired/result.json","before.blend"):
            path = self.work/f
            saved = path.read_bytes()
            try:
                path.write_bytes(saved + b" ")
                self.assertEqual(self.call("status",task)["model_unresolved"],["F1","F2"])
            finally:
                path.write_bytes(saved)

    def test_surface_and_sections(self):
        task = "surface"
        self.call("plan", task, checks=[CHECKS[0], CHECKS[3]], poses=["missing_pose"])
        subprocess.run([self.python, "-B", "-c", """
from fair_test import sheet, np, json, Path
a, f, b, spec = sheet()
np.savez("a.npz", v=a, f=f)
np.savez("b.npz", v=b, f=f)
Path("patch.json").write_text(json.dumps(dict(spec, 当前="a.npz", 参照="b.npz")))
"""], cwd=self.work, env=dict(self.env, PYTHONPATH=str(self.bridge.parent / "runtime/studio")),
                       check=True, timeout=60)
        result = self.call("execute", task, item="F1", argv=["detail", "--surface", "patch.json", "--trial", "--output", "trial"])
        self.assertTrue(result["bindings"][0]["eligible"], result)
        self.approve(task, "F1", result["full_result"])
        (self.work / "a.npz").unlink()
        self.assertEqual(self.call("status", task)["item_name"][0]["model_status"], "需复核")
        self.call("execute", task, item="F2", argv=["sections", "--example", "sample"])
        response = self.call("execute", task, item="F2", argv=["sections", "sample/recipe.json", "cuts"])
        missing = response["bindings"][0]["missing_evidence"]
        self.assertIn("unambiguous_section_coverage", missing)
        self.assertIn("poses.missing_pose", missing)
        self.approve(task, "F2", response["full_result"], code=1)
        # Remove the overlapping sheet and keep only stations within the sampled span.
        subprocess.run([self.python, "-B", "-c", """
from fair_test import np, json, Path
spec = json.loads(Path("sample/recipe.json").read_bytes())
spec.update(样本=[dict(名="单层", 数据="clean.npz")], 站位mm=[-20, -10, 0, 10, 20])
Path("clean.json").write_text(json.dumps(spec))
with np.load("sample/fold.npz") as sample:
    faces = sample["f"]
    np.savez("clean.npz", v=sample["v"], f=np.vstack([faces[:2],faces[4:]]), j=sample["j"])
with np.load("clean.npz") as sample:
    frames = len(sample["v"])
    np.savez("repeat.npz", **{k:np.repeat(sample[k][:1], frames, axis=0) for k in ("v","f","j")})
spec["样本"][0]["数据"] = "repeat.npz"
Path("repeat.json").write_text(json.dumps(spec))
"""], cwd=self.work, env=dict(self.env, PYTHONPATH=str(self.bridge.parent / "runtime/studio")),
                       check=True, timeout=60)
        self.call("plan", task, checks=[CHECKS[3]], poses=["原位", "整体转动"])
        repeat = self.call("execute", task, item="F3", argv=["sections", "repeat.json", "duplicates"])
        self.assertIn("distinct_mesh_frames", repeat["bindings"][0]["missing_evidence"])
        response = self.call("execute", task, items=["F2", "F3"], argv=["sections", "clean.json", "good"])
        self.assertEqual([b["eligible"] for b in response["bindings"]], [False, True], response)
        self.approve(task, "F3", response["full_result"])
        (self.work / "good/sections.json").unlink()
        self.assertEqual(self.call("status", task)["item_name"][2]["model_status"], "需复核")
