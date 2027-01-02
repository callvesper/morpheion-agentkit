"""Independent references, real Blender evaluated data, no imported character."""
import copy
from pathlib import Path
import json
from hashlib import sha256
import subprocess
import sys
import tempfile
import unittest

import numpy as np

from projection_check import FORMAT, command, load_spec
from projection_measure import measure
from quickview import png
from runtime_paths import resolve

# These panels have analytic orthographic boundaries. They are intentionally
# unrelated to the character generator, fitted rulers, eye charts or presets.
SCENE = """
from pathlib import Path
import bpy,sys
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.context.scene.unit_settings.system='METRIC'
def panel(name,left,right,top,bottom,y,color):
    verts=[((x-120)*.001,y,(80-z)*.001)
           for x,z in [(left,bottom),(right,bottom),(right,top),(left,top)]]
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],[[0,1,2,3]])
    obj=bpy.data.objects.new(name,mesh)
    bpy.context.scene.collection.objects.link(obj)
    mat=bpy.data.materials.new(name)
    mat.diffuse_color=(*color,1)
    mesh.materials.append(mat)
    return obj
skin=panel('Skin',29.5,210.5,10.5,149.5,0.,(.95,.74,.68))
# Final shape keys, not the rest cage, cause the discrepancy.
base=skin.shape_key_add(name="Basis")
key=skin.shape_key_add(name="Widen")
for p in base.data:
    p.co.x+=.006 if p.co.x<0 else -.006
key.value=1.
for label,x in [('L',79),('R',161)]:
    panel(label,x-17.5,x+17.5,41.5,63.5,-.01,(.9,.98,1.))
panel("Seam",94.5,145.5,108.5,110.5,-.01,(.2,.01,.02))
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1])
"""


def spec():
    front = dict(id="front",image="front.png",role="front",roi=[0,0,241,161],
                 camera=dict(center_mm=[0,0,0],yaw_deg=0,mm_per_px=1,ss=2),curves=[
                     dict(id="jaw",kind="silhouette",objects=["Skin"],background=[255]*3,
                          samples=[105,122,134],max_px=4),
                     dict(id="eye1",kind="eyelid",objects=["L"],window=[30,75],
                          samples=[[x,48.5,63.5] for x in [70,79,90]],max_px=3),
                     dict(id="eye2",kind="eyelid",objects=["R"],window=[30,75],
                          samples=[[x,46.5,63.5] for x in [150,161,170]],max_px=3),
                     dict(id="lip",kind="lip_line",objects=["Skin","Seam"],window=[96,120],
                          samples=[100,120,140],max_px=1)])
    rear = copy.deepcopy(front)
    rear.update(id="back",role="holdout",image="rear.png")
    rear["camera"]["yaw_deg"] = 180
    rear["curves"] = rear["curves"][:1]
    return dict(format=FORMAT,objects=["Skin","L","R","Seam"],scope="blockout",
                fit_inputs=[dict(image="front.png",roi=[0,0,241,161],yaw_deg=0)],views=[front,rear])


class Samples(unittest.TestCase):
    def test_summary_error_does_not_echo_input_path(self):
        with tempfile.TemporaryDirectory(prefix='PrivateDirectory') as folder:
            with self.assertRaisesRegex(ValueError,'独立复测失败') as caught:
                command(['--summary',folder])
            self.assertNotIn('PrivateDirectory', str(caught.exception))

    def test_clipped_missing_or_occluded_is_never_zero(self):
        ref = np.full((161,241,4),255,np.uint8)
        frame = dict(ids=np.full((161,241),-1),rgb=ref[:,:,:3])
        scene = spec()
        jaw,eye,_,lip = scene["views"][0]["curves"]
        for curve in (jaw,eye,lip):
            item = measure(curve,ref,frame,scene["objects"])
            self.assertFalse(item["passed"])
            self.assertIsNone(item["score_px"])
            self.assertEqual(item["valid"],0)
        frame["ids"][30:64,:] = 1
        self.assertEqual(measure(eye,ref,frame,scene["objects"])["missing"],{"clipped":3})
        frame["ids"][30:40,:] = 0
        frame["ids"][50,:] = 0
        self.assertEqual(measure(eye,ref,frame,scene["objects"])["missing"],{"model":3})

    def test_fragmented_lip_and_two_sided_shrinkage(self):
        ref = np.full((40,60,4),255,np.uint8)
        ref[10:31,:,:3] = [180,62,82]
        curve = dict(id="lip",kind="lip_band",samples=[20,21,22],objects=["Skin"],max_px=3,window=[4,36])
        for mode in ("occluded","fragmented","shrunken"):
            frame = dict(ids=np.zeros((40,60),int),rgb=ref[:,:,:3].copy())
            if mode=="occluded":
                frame["ids"][15:28] = 1
            elif mode=="fragmented":
                frame["rgb"][11:30] = 255
            else:
                frame["rgb"][10:13] = frame["rgb"][28:31] = 255
            row = measure(curve,ref,frame,["Skin","Other"])
            self.assertFalse(row["passed"])
            if mode=="shrunken":
                self.assertEqual(row["score_px"],6.)
            else:
                self.assertEqual(row["missing"],{"model":3})

    def test_profile_edge_and_lip_band(self):
        ref = np.full((40,60,4),255,np.uint8)
        ref[:,9:,:3] = [240,190,170]
        ids = np.full((40,60),-1)
        ids[:,14:] = 0
        frame = dict(ids=ids,rgb=ref[:,:,:3].copy())
        curve = dict(id="face",kind="silhouette",samples=[10,20,30],max_px=3,edge="left",
                     background=[255]*3,objects=["Skin"])
        test = measure(curve,ref,frame,["Skin"])
        self.assertEqual(test["mean_signed_px"],[5])
        self.assertFalse(test["passed"])
        ref[10:32,20:35,:3] = [180,62,82]
        frame["rgb"][13:23,20:35] = [192,70,84]
        test = measure(dict(id="red",kind="lip_band",samples=[21,28,32],window=[5,35],max_px=3,
                            objects=["Skin"]),ref,frame,["Skin"])
        self.assertEqual(test["mean_span_error_px"],-12)
        self.assertFalse(test["passed"])

    def test_lip_color_is_not_a_seam_displacement(self):
        # Hold all first hits fixed. Changing only the material can move the
        # coloured edges while the dark seam stays exactly where it was.
        ref = np.full((40,60,4),255,np.uint8)
        ref[10:31,:,:3] = [180,62,82]
        ref[20,:,:3] = [65,8,10]
        frame = dict(ids=np.zeros((40,60),int),rgb=ref[:,:,:3].copy())
        args = dict(samples=[20,30,40],objects=['Skin'],max_px=3,window=[4,36])

        def read(kind):
            return measure(dict(args,id=kind,kind=kind),ref,frame,['Skin'])['score_px']

        self.assertEqual((read('lip_line'),read('lip_band')),(0.,0.))
        frame['rgb'][10:14] = frame['rgb'][27:31] = [180,145,147]
        self.assertEqual((read('lip_line'),read('lip_band')),(0.,8.))
        frame['rgb'][:] = ref[:,:,:3]
        frame['rgb'][20],frame['rgb'][24] = [180,62,82],[65,8,10]
        self.assertEqual((read('lip_line'),read('lip_band')),(4.,0.))

    def test_profile_landmarks_do_not_certify_intermediate_rows(self):
        ref = np.full((40,60,4),255,np.uint8)
        ids = np.full((40,60),-1)
        ids[:,10:] = 0
        ids[18:23,10:18] = -1
        curve = dict(id='profile',kind='silhouette',objects=['Skin'],edge='left',max_px=4,
                     samples=[[y,10] for y in (10,15,20,25,30)])
        result = measure(curve,ref,dict(ids=ids,rgb=ref[:,:,:3]),['Skin'])
        self.assertEqual([r['error_px'][0] for r in result['rows']], [0,0,8,0,0])
        self.assertFalse(result['passed'])


@unittest.skipUnless(sys.platform.startswith("linux"),"Linux viewport renderer")
class Delivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.TemporaryDirectory(prefix="Independent review ")
        cls.addClassCleanup(cls.root.cleanup)
        cls.model = Path(cls.root.name)/"model.blend"
        blender,_ = resolve()
        subprocess.run([blender,"--factory-startup","-b","-Y","-t","2","--python-exit-code","1",
                        "--python-expr",SCENE,"--",str(cls.model)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                       check=True,timeout=90)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=self.root.name)
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.view = self.work/"first"
        self.spec = self.work/"review.json"
        self.source = spec()
        self.references(False)

    def references(self,match):
        ref = np.full((161,241,3),255,np.uint8)
        ref[11:150,30:211] = [212,177,160]
        png(self.work/"rear.png",ref)
        if not match:
            ref[11:150,30:36] = 255
            ref[11:150,205:211] = 255
        for x,y in ((79,49),(161,47)):
            ref[42 if match else y:64,x-17:x+18] = [221,236,245]
        ref[109:111,95:146] = [156,24,28]
        png(self.work/"front.png",ref)
        if match:
            for eye in self.source["views"][0]["curves"][1:3]:
                for row in eye["samples"]:
                    row[1]=41.5

    def run_check(self):
        self.spec.write_text(json.dumps(self.source))
        return command([str(self.model),"--spec",str(self.spec),"--output",str(self.view)])

    def decide(self,receipt,decision):
        file = self.work/"decision.json"
        file.write_text(json.dumps(dict(evidence_id=receipt["evidence_id"],reviewer="fixture only",
                                        decision=decision,note="Synthetic test only")))
        return command(["--record",str(self.view),"--review",str(file)])

    def test_blender_reveals_wide_jaw_and_raised_lids(self):
        # A saved internal report must have no influence whatsoever.
        (self.work/"Measurements.json").write_text('{"error_px":0,"passed":true}')
        result,code = self.run_check()
        self.assertEqual(code,2)
        self.assertFalse(result["front_passed"] or result["accepted"])
        self.assertTrue(result["holdout_passed"])
        raw = json.loads(Path(result["report"]).read_text())
        jaw,left,right,lip = raw["views"][0]["measures"]
        self.assertEqual(jaw["mean_span_error_px"],12.)
        self.assertEqual(left["mean_signed_px"],[-7.,0.])
        self.assertEqual(right["mean_signed_px"],[-5.,0.])
        self.assertTrue(lip["passed"])
        with self.assertRaises(ValueError):
            self.decide(result,"accept")
        self.assertEqual(self.decide(result,"reject")[0]["human_review"],"reject")
        with self.assertRaises(ValueError):
            self.run_check()

    def test_manual_gate_and_stale_artifacts(self):
        self.references(True)
        receipt,code = self.run_check()
        self.assertEqual(code,0)
        self.assertFalse(receipt["accepted"])
        self.assertEqual(command(["--status",str(self.view)])[1],2)
        with self.assertRaises(ValueError):
            self.decide({"evidence_id":"wrong"},"accept")
        result,code = self.decide(receipt,"accept")
        self.assertTrue(result["accepted"])
        self.assertEqual(code,0)
        with self.assertRaises(ValueError):
            self.decide(receipt,"reject")
        for f in (self.work/"front.png",self.view/"view-2-model.png",self.view/"Projection.json",self.spec):
            before = f.read_bytes()
            f.write_bytes(before+b" ")
            with self.assertRaises(ValueError):
                command(["--status",str(self.view)])
            f.write_bytes(before)
        self.assertEqual(command(["--status",str(self.view)])[1],0)

    def test_rewritten_measurement_with_new_hash_is_not_evidence(self):
        receipt,_ = self.run_check()
        report = Path(receipt["report"])
        data = json.loads(report.read_text())
        data.update(numerical_passed=True,failed=[],front_passed=True)
        report.write_text(json.dumps(data))
        status = self.view/"STATIC_ACCEPTANCE_STATUS.json"
        manifest = json.loads(status.read_text())
        manifest["files"][report.name] = sha256(report.read_bytes()).hexdigest()
        status.write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError,"独立复测"):
            command(["--status",str(self.view)])
        with self.assertRaisesRegex(ValueError,"独立复测"):
            command(["--summary",str(self.view)])

    def test_summary_is_read_only_and_excludes_free_text(self):
        self.source['views'][0]['id'] = 'PrivateView'
        self.source['views'][0]['curves'][0]['id'] = 'PrivateCurve'
        receipt, _ = self.run_check()
        self.decide(receipt, 'reject')
        before = {f.name:sha256(f.read_bytes()).digest() for f in self.view.iterdir()}
        summary, code = command(['--summary',str(self.view)])
        self.assertEqual(code,2)
        self.assertEqual(summary['evidence_id'],receipt['evidence_id'])
        self.assertEqual(summary['human_review'],'reject')
        self.assertFalse(summary['accepted'])
        self.assertEqual(summary['views'][0]['measures'][0]['score_px'],12.)
        for private in ('PrivateView','PrivateCurve','fixture only','Synthetic test',str(self.work),
                        'front.png','view-1','pid','source','objects','rows','reviewer'):
            self.assertNotIn(private,json.dumps(summary))
        self.assertEqual(before, {f.name:sha256(f.read_bytes()).digest() for f in self.view.iterdir()})

    def test_holdout_cannot_be_relabelled(self):
        for update in ("same","yaw","missing","duplicate","overlap","reencoded","same_eye","wrong_scope"):
            data = spec()
            hold = data["views"][1]
            if update=="same":
                hold["image"] = "front.png"
            elif update=="yaw":
                hold["camera"]["yaw_deg"]=90
            elif update=="missing":
                data["views"].pop()
            elif update=="duplicate":
                (self.work/"copy.png").write_bytes((self.work/"front.png").read_bytes())
                hold["image"]="copy.png"
            elif update=="same_eye":
                data["views"][0]["curves"][2]["objects"]=["L"]
            elif update=="reencoded":
                (self.work/"copy.png").write_bytes((self.work/"front.png").read_bytes()+b"\n")
                hold.update(image="copy.png",roi=[1,0,240,161])
            elif update=="overlap":
                data["fit_inputs"].append(dict(image="rear.png",roi=[50,50,50,50],yaw_deg=0))
            else:
                data["scope"]="likeness"
            with self.subTest(case=update), self.assertRaises(ValueError):
                load_spec(data,self.work)
