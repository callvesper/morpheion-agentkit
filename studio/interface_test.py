"""Run from an unpacked installation with Blender's Python, without project data."""

from morpheion_core import json_io as json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cli import main
from command_catalog import COMMANDS, GROUPS, CHECKS, checks
from interface import dispatch, examples
import loft_payload
from release import inputs


class InterfaceTest(unittest.TestCase):
    def test_surface_or_motion(self):
        for word in ("表面坑洼", "surface-pits", "凹坑"):
            self.assertTrue(dispatch(["plan", word], main)[0]["建议"].startswith("detail "))
        for word in ("膝盖坑洼", "肘部凹陷", "关节有坑"):
            self.assertTrue(dispatch(["plan", word], main)[0]["建议"].startswith("sections "))
        for word in ("颈部明暗台阶", "shading-seam"):
            guide, rc = dispatch(["plan", word], main)
            self.assertEqual((rc, guide["复查入口"]), (0, "verify protect"))
            self.assertIn("shading.csv", " ".join(guide["流程"]))

    def test_section_guidance(self):
        for topic in ("sections", "joints", "knee", "elbow"):
            guide, code = dispatch(["plan", topic], main)
            self.assertEqual((guide["复查入口"], code), ("verify sections", 0))
        self.assertIn("轴线偏移mm", " ".join(dispatch(["plan", "flex"], main)[0]["流程"]))

    def test_twist(self):
        self.assertEqual(dispatch(["plan", "twist"], main)[0]["建议"], "flex --twist patch.json")
        with TemporaryDirectory() as folder:
            spec = Path(folder)/"patch.json"
            patch_data = dict(points=[[3,4,0],[3,4,2]], start=[0,0,0], end=[0,0,2], angle_deg=90)
            spec.write_text(json.dumps(patch_data))
            row, code = dispatch(["flex", "--twist", str(spec)], main)
            self.assertEqual(code,0)
            self.assertEqual(row["points"][0], [3,4,0])
            self.assertAlmostEqual(row["points"][1][0], -4)
            self.assertAlmostEqual(row["points"][1][1], 3)

    def test_hand(self):
        for topic in ("hand", "手指反弯", "拇指根", "握拳"):
            guide, code = dispatch(["plan", topic], main)
            self.assertEqual((guide["建议"], code), ("sections --example hand-input", 0))
            self.assertIn("同段", "".join(guide["流程"]))
            self.assertEqual(guide["试片"], "flex --example finger --linked --project")
        self.assertEqual(dispatch(["plan", "前掌"], main)[0]["建议"], "figure foot --capture foot.json")

    def test_foot(self):
        for topic in ("foot", "ankle", "踮脚", "足弓", "后跟", "脚背", "内弓"):
            result, code = dispatch(["plan", topic], main)
            self.assertEqual((result["建议"], code), ("figure foot --capture foot.json", 0))
            self.assertIn("patch_ids", "".join(result["流程"]))
        args = "figure convert --style anime --sex female --type general --region foot --input tibia=420".split()
        rows = dispatch(args, main)[0]["结果"]
        self.assertEqual({r["目标"] for r in rows}, {"后伸26.2°", "后伸34°"})
        self.assertTrue(all(r["组数"] == 2 for r in rows))
        args[args.index("general")] = "girl"
        self.assertEqual(dispatch(args, main)[0]["状态"], "待补")

    def test_render_style(self):
        guide, rc = dispatch(["plan", "render-style"], main)
        self.assertEqual(rc, 0)
        self.assertTrue(guide["建议"].startswith("sample "))
        self.assertIn("过渡区", "".join(guide["流程"]))
        help_text, _ = dispatch(["help", "sample"], main)
        self.assertIn("明暗对照", help_text["对照说明"])

    def test_face_fields(self):
        import numpy as np
        from figure.query import run
        from morpheion_core.pigment import recipe

        plan, rc = dispatch(["plan", "eye-layers"], main)
        self.assertEqual(rc, 0)
        self.assertIn("lid-view", plan["建议"])
        samples = Path(__file__).parent / "samples"

        def read(name):
            return json.loads((samples / (name + ".json")).read_text())

        mat = read("eye-layers")["试片"]["Globe"]
        self.assertIn("睑影", recipe(mat)["眼球"])
        mat["眼球"]["睑影"]["羽化"] = 0
        with self.assertRaises(ValueError):
            recipe(mat)
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            src, eye, spec = p / "shell.npz", p / "core.npz", p / "field.json"

            def call(doc, *flags):
                spec.write_text(json.dumps(doc))
                return run(["face", "--preset", str(spec), "--mesh", str(src), *flags])

            diamond = np.array([[-3, -1, 0], [0, -1, 3], [3, -1, 0], [0, -1, -3]])
            triangles = [[0, 1, 2], [0, 2, 3]]
            np.savez(src, v=diamond, f=triangles)
            lip = read("lip-field")
            rows = call(lip, "--points")["点移mm"]
            self.assertEqual(rows[0][1], -rows[2][1])
            self.assertGreater(rows[1][2], rows[3][2])
            for changes in (
                dict(pins=[0]),
                dict(limit=0.001),
                dict(field={}),
                dict(other=0),
            ):
                with self.assertRaises(ValueError):
                    call(dict(lip, **changes))
            lid = read("lid-contact")
            full = call(lid)["峰移mm"]
            self.assertGreater(full, 0)
            self.assertAlmostEqual(full / 8, call(dict(lid, closure=0.5))["峰移mm"])
            with self.assertRaises(ValueError):
                call(dict(lid, closure=0.1, limit=full / 2))
            view = dict(read("lid-view"), views=[[0, 0]], grid=[64, 64, 0.2])

            def leaks(closed):
                return call(dict(view, closed=closed), "--inside", str(eye))["视角"][0]

            np.savez(eye, v=diamond * [0.5, 0, 0.5], f=triangles)
            self.assertEqual(leaks(True)["leaks"], 0)
            # Behind the rim but in front of the back wall.
            np.savez(
                src,
                v=np.vstack([diamond, diamond * [2, -1, 2]]),
                f=np.array(triangles) + 4,
            )
            self.assertEqual(leaks(False)["leaks"], 0)
            self.assertGreater(leaks(True)["leaks"], 0)
            np.savez(eye, v=diamond * [0.5, 0, 0.5] + [3, 0, 0], f=triangles)
            self.assertGreater(leaks(False)["first_mm"][0], 1)
            view["grid"] = [8, 8, 0.1]
            with self.assertRaises(ValueError):
                leaks(False)

    def test_upper_body(self):
        """Sloped shoulder roof and two offset octahedra with known section centers."""
        import numpy as np
        from storage import sha

        plan, code = dispatch(["plan", "upper-body"], main)
        self.assertEqual((plan["建议"], code), ("figure upper --capture capture", 0))
        vertices, faces = [], []
        for sign, z in ((-1, -20), (1, -24)):
            # A closed sloping prism, with ridge rising toward the center.
            k = len(vertices)
            for x in (4, 36):
                vertices.extend([[sign*x, -5, -4], [sign*x, 6, -4],
                                 [sign*x, 6, 12-.2*x], [sign*x, -5, 12-.2*x]])
            for a, b, c, d in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1), (1, 5, 6, 2),
                               (2, 6, 7, 3), (3, 7, 4, 0)):
                faces.extend([[k+a, k+b, k+c], [k+c, k+d, k+a]])
            k = len(vertices)
            x = 10*sign
            vertices.extend([[x, -44, z], [x, -16, z], [x-6, -30, z], [x, -30, z+8],
                             [x+6, -30, z], [x, -30, z-8]])
            faces.extend([[k+a, k+2+i, k+2+(i+1)%4] for a in (0, 1) for i in range(4)])
        vertices.append([8, -100, -10])  # Unreferenced points must not define the front.
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path, spec = folder/"faces.npz", folder/"anchors.json"
            args = ["figure", "upper", "--section", str(spec), "--mesh", str(path), "--target-center-pct", "21"]
            for s in (1, 3):
                np.savez(path, v=np.array(vertices)*s+[30, 80, 100], f=faces)
                spec.write_text(json.dumps(dict(center_x=30, shoulder_z=100, hip_z=100-100*s, shoulder_half=25*s)))
                report, rc = dispatch(args, main)
                self.assertFalse(rc)
                self.assertAlmostEqual(report["中心百分比"], 22)
                self.assertAlmostEqual(report["中心上移mm"], s)
                for side, z in (("负X", 20), ("正X", 24)):
                    row = report[side]
                    for band in row["肩线"].values():
                        self.assertAlmostEqual(band["下倾度"], np.degrees(np.arctan(.2)))
                    self.assertEqual(len(row["胸部"]["分层"]), 5)
                    self.assertAlmostEqual(row["胸部"]["中心百分比"], z)
                    self.assertAlmostEqual(row["胸部"]["下缘百分比"], z + 8*9.5/14)
            with self.assertRaises(ValueError):
                dispatch(args[:-1]+["nan"], main)
            # Native sample and body mesh must match, including the landmarks.
            joints = {name: dict(肩=[30+i*75, 80, 100], 髋=[30+i*45, 80, -200], 肘=[30+i*125, 80, 50])
                      for name, i in (("左", 1), ("右", -1))}
            sample = folder/"sample.json"
            sample.write_text(json.dumps(dict(单位="mm", 数据=path.name, 数据摘要=sha(path), 关节=joints)))
            (folder/"capture.json").write_text(json.dumps(dict(文件={p.name: sha(p) for p in (path, sample)})))
            native = ["figure", "upper", "--capture", str(folder)]
            measured = dispatch(native, main)[0]
            self.assertAlmostEqual(measured["正X"]["外展度"], 45)
            self.assertAlmostEqual(measured["中心百分比"], 22)
            # An open sector suppresses that side, the bilateral estimate and the proposed shift.
            np.savez(path, v=np.array(vertices)*3+[30, 80, 100], f=faces[:-8]+faces[-7:])
            with self.assertRaises(ValueError):
                dispatch(native, main)
            partial = dispatch(args, main)[0]
            self.assertIsNone(partial["中心上移mm"])
            self.assertIsNone(partial["中心百分比"])
            self.assertIsNone(partial["正X"]["胸部"]["中心百分比"])
            self.assertAlmostEqual(partial["负X"]["胸部"]["中心百分比"], 20)
            self.assertIsNotNone(partial["正X"]["肩线"]["肩顶"]["下倾度"])
            # A short open rim on the shoulder is invisible at both chord endpoints.
            k = len(vertices)
            rim = [[21, 0, 12], [24, 0, 12], [22, 3, 10]]
            np.savez(path, v=np.array(vertices+rim)*3+[30, 80, 100], f=faces+[[k, k+1, k+2]])
            part = dispatch(args, main)[0]
            band = part["正X"]["肩线"]["肩顶"]
            self.assertIsNone(band["下倾度"])
            self.assertIsNotNone(band["各站高出肩点百分比"][0])
            self.assertIsNotNone(band["各站高出肩点百分比"][-1])
            self.assertIsNotNone(part["负X"]["肩线"]["肩顶"]["下倾度"])
            self.assertAlmostEqual(part["中心百分比"], 22)

    def test_upper_roof_window(self):
        """Don't report the cut flank of a tall shoulder or follow a detached layer above it."""
        import numpy as np

        vertices, faces = [], []

        def prism(sign, bottom, top, slope):
            k = len(vertices)
            for x in (4, 36):
                z = top-slope*x
                vertices.extend([[sign*x, -5, bottom], [sign*x, 6, bottom],
                                 [sign*x, 6, z], [sign*x, -5, z]])
            for a, b, c, d in ((0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
                               (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)):
                faces.extend([[k+a, k+b, k+c], [k+c, k+d, k+a]])

        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            path, spec = folder/"faces.npz", folder/"anchors.json"
            args = ["figure", "upper", "--section", str(spec), "--mesh", str(path)]
            wider = ["--roof-window-pct", "-30", "27"]
            prism(1, -4, 26, .2)
            prism(-1, -4, 12, .2)
            for s in (1., 3.):
                np.savez(path, v=np.asarray(vertices)*s+[30, 80, 100], f=faces)
                spec.write_text(json.dumps(dict(center_x=30, shoulder_z=100, hip_z=100-100*s, shoulder_half=25*s)))
                clipped = dispatch(args, main)[0]
                band = clipped["正X"]["肩线"]["肩顶"]
                self.assertEqual(band["各站高出肩点百分比"], [None]*11)
                self.assertIsNone(band["下倾度"])
                self.assertEqual({x["原因"] for x in band["缺测"]}, {"截线触及高度上限"})
                lifted = dispatch(args+wider, main)[0]
                self.assertEqual(lifted["肩线高度窗百分比"], [-30, 27])
                self.assertEqual(lifted["负X"], clipped["负X"])
                for key, row in lifted["正X"].items():
                    if key != "肩线":
                        self.assertEqual(row, clipped["正X"][key])
                for row in lifted["正X"]["肩线"].values():
                    self.assertAlmostEqual(row["下倾度"], np.degrees(np.arctan(.2)))
                    self.assertFalse(row["缺测"])
            # A separate, closed upper object must not replace the native surface.
            prism(-1, 21, 24, 0)
            np.savez(path, v=np.asarray(vertices)*s+[30, 80, 100], f=faces)
            self.assertEqual(dispatch(args, main)[0]["负X"], clipped["负X"])
            ambiguous = dispatch(args+wider, main)[0]["负X"]["肩线"]["肩顶"]
            self.assertIsNone(ambiguous["下倾度"])
            self.assertEqual({x["原因"] for x in ambiguous["缺测"]}, {"测窗内有多条分离的上缘"})
            for low, high in (("-1", "nan"), ("0", "10"), ("-10", "0"), ("1", "-1")):
                with self.assertRaises(ValueError):
                    dispatch(args+["--roof-window-pct", low, high], main)

    def test_signed_face_patches(self):
        import numpy as np

        query = "figure query --style anime --sex female --region face --patches --type".split()
        ref = dispatch(query + ["general"], main)[0]["双向曲面"]
        self.assertEqual(len(ref["测区"]), 39)
        self.assertIsNone(dispatch(query + ["girl"], main)[0]["双向曲面"])
        self.assertNotIn(
            "双向曲面", dispatch([s for s in query if s != "--patches"] + ["general"], main)[0]
        )
        with TemporaryDirectory() as tmp:
            spec, mesh = Path(tmp) / "a.json", Path(tmp) / "skin.npz"
            args = ["figure", "face", "--section", str(spec), "--patches"]
            # Exact samples on an oblique saddle at x=0,t=8,r=3. Grid pitch is 0.5.
            x, z = np.meshgrid(np.arange(-14, 6.1, 0.5), np.arange(2, 59, 0.5))
            y = 0.03 * x * x - 0.04 * (z - 46) ** 2 + 0.02 * x * (z - 46)
            a = np.arange(x.size).reshape(x.shape)[:-1, :-1].ravel()
            b = a + x.shape[1]
            f = np.vstack((np.c_[a, a + 1, b], np.c_[b, a + 1, b + 1]))
            for factor in (0.001, 1.0, 10.0):
                points = np.c_[x.ravel(), y.ravel(), z.ravel()] * factor + [4, 23, 17]
                np.savez(mesh, v=points, f=f)
                spec.write_text(
                    json.dumps(
                        dict(
                            eye_z=17 + 100 * factor,
                            chin_z=17,
                            seam_z=17 + 38 * factor,
                            center_x=4,
                            depth_range=[23 - 120 * factor, 23 + 120 * factor],
                        )
                    )
                )
                with self.assertRaisesRegex(ValueError, "--mesh"):
                    dispatch(args, main)
                result = dispatch(args + ["--mesh", str(mesh)], main)[0]["双向曲面"]
                json.dumps(result, allow_nan=False)
                self.assertEqual(result["每区点数"], 113)
                mid, right = result["测区"][7:9]
                self.assertEqual([mid["x"], mid["t"]], [0, 8])
                fit = mid["拟合"]
                self.assertIsNone(right["拟合"])
                self.assertGreater(right["缺测"], 0)
                self.assertAlmostEqual(fit["残差P95"], 0)
                self.assertAlmostEqual(fit["Dxt"], 0.02)
                self.assertAlmostEqual(fit["Dxx"], 0.06)
                self.assertAlmostEqual(fit["Dtt"], -0.08)
                np.testing.assert_allclose(
                    fit["主曲率"], np.linalg.eigvalsh([[0.06, 0.02], [0.02, -0.08]])
                )
                # The lowest disc still intersects the mesh below a higher chin.
                self.assertIsNotNone(result["测区"][-2]["拟合"])
                anchors = json.loads(spec.read_text())
                anchors.update(eye_z=17 + 106 * factor, chin_z=17 + 6 * factor)
                spec.write_text(json.dumps(anchors))
                short = dispatch(args + ["--mesh", str(mesh)], main)[0]["双向曲面"]
                self.assertIsNone(short["测区"][-2]["拟合"])

    def test_face_section(self):
        args = ["figure", "face", "--section"]
        plan, rc = dispatch(["plan", "face-profile"], main)
        self.assertFalse(rc)
        example = plan["示例"].split()
        example[-1] = str(Path(__file__).resolve().parent / example[-1])
        result, rc = dispatch(example, main)
        self.assertFalse(rc)
        self.assertEqual(result["归一化"], dict(LU=5, FL=5, CF=4, CL=9, CU=14))
        self.assertEqual(result["上下唇分解"]["弦面倾斜"], 3)
        self.assertEqual(result["上下唇分解"]["起伏差"], 2)
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "section.json"
            for seam in (15, 38):
                path.write_text(json.dumps(dict(eye_z=100, chin_z=0, seam_z=seam, depth={})))
                with self.assertRaisesRegex(ValueError, "高度" if seam == 15 else "六处"):
                    dispatch([*args, str(path)], main)

    def test_face_mesh(self):
        import numpy as np

        with TemporaryDirectory() as tmp:
            spec, mesh = Path(tmp) / "section.json", Path(tmp) / "skin.npz"
            args = ["figure", "face", "--section", str(spec), "--mesh", str(mesh)]

            def plane(scale, right=24, **overrides):
                anchors = dict(eye_z=100*scale, chin_z=0, seam_z=38*scale, center_x=0,
                               depth_range=[-30*scale, 60*scale], corner_step=scale,
                               columns=[[x*scale, z*scale] for x, z in [(-27, 37), (0, 38), (9, 39)]])
                spec.write_text(json.dumps({**anchors, **overrides}))
                v = [[x, 40-.5*z, z] for z in (0, 100) for x in (-24, right)]
                np.savez(mesh, v=np.array(v)*scale, f=[[0, 1, 2], [1, 3, 2]])
                row, code = dispatch(args, main)
                self.assertFalse(code)
                json.dumps(row, allow_nan=False)
                return row

            for scale in (1, .001, 2):
                row = plane(scale)
                self.assertAlmostEqual(row["归一化"]["LU"], 3)
                self.assertAlmostEqual(row["归一化"]["CU"], 15.18)
                self.assertAlmostEqual(row["上下唇分解"]["弦面倾斜"], 3*scale)
                self.assertAlmostEqual(row["上下唇分解"]["起伏差"], 0)
                self.assertEqual(row["沿唇缝"]["缺测列"], 1)
                self.assertIsNone(row["沿唇缝"]["归一化LU"][0])
                self.assertAlmostEqual(row["沿唇缝"]["归一化LU"][-1], 3)
                self.assertAlmostEqual(row["沿唇缝"]["上下唇分解"][-1]["起伏差"], 0)
                self.assertEqual(row["沿唇缝"]["分解缺测列"], 1)
                for side in ("负X", "正X"):
                    self.assertAlmostEqual(row["口角"][side]["二阶差分均方根"], 0)
            cropped = plane(1, right=12)["口角"]
            self.assertIsNone(cropped["正X"]["二阶差分均方根"])
            self.assertEqual(cropped["负X"]["缺测"], 0)
            partial = plane(1, columns=[[1, 23]], depth_range=[-30, 35])["沿唇缝"]
            self.assertAlmostEqual(partial["归一化LU"][0], 3)
            self.assertIsNone(partial["上下唇分解"][0])
            # Piecewise-linear sections of y = x²/100. Horizontal second difference
            # is .02 and vertical is zero, independent of sub-grid sampling phase.
            plane(1)
            v = [[x, x*x/100, z] for x in range(-24, 25) for z in (0, 100)]
            f = [[i, i+1, i+2] for i in range(len(v)-2)]
            np.savez(mesh, v=v, f=f)
            row, code = dispatch(args, main)
            self.assertFalse(code)
            self.assertAlmostEqual(row["口角"]["正X"]["二阶差分均方根"], .02 / 2**.5)
            for invalid in (dict(depth_range=[-30, 25]), dict(columns=[[1, 38], [1, 40]]),
                            dict(corner_step=0), dict(depth={})):
                with self.assertRaises(ValueError):
                    plane(1, **invalid)

    def test_gap_ruler_on_explicit_triangles(self):
        mesh = json.dumps({"v": [[0, 0, 0], [1, 0, 0], [0, 0, 1]], "f": [[0, 1, 2]]})
        rulers = json.dumps([{"行": [-2, -0.5], "读间隙": True}])
        args = ["outline", mesh, "--rulers", rulers]
        report, code = dispatch(args, main)
        self.assertEqual(code, 2)
        self.assertEqual(report["机位"][0]["间隙"]["总宽mm"], [None, 0])
        with self.assertRaises(ValueError):
            dispatch([*args, "--validate"], main)

    def test_balance(self):
        self.assertIn("contact --balance", dispatch(["plan", "balance"], main)[0]["建议"])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "proof.json"
            args = ["contact", "--balance", "--example", "--write", str(path)]
            compact, code = dispatch(args, main)
            self.assertEqual(code, 0)
            self.assertNotIn("rows", compact)
            report = json.loads(path.read_bytes())
            self.assertEqual(len(report["rows"]), 5)
            self.assertIn("reactions", report["rows"][0])
            self.assertEqual(compact["stats"], report["stats"])
            with self.assertRaises(ValueError):
                dispatch(args, main)
            data = json.loads((Path(__file__).parent/"samples/balance.json").read_bytes())
            data["mu"] = 0
            self.assertEqual(dispatch(["contact", "--balance", json.dumps(data)], main)[1], 2)

    def test_shell(self):
        self.assertIn("outline --fit", dispatch(["plan", "shell"], main)[0]["建议"])
        path = Path(__file__).parent / "samples" / "shell.json"
        target, code = dispatch(["outline", "--fit", str(path)], main)
        self.assertEqual(code, 0)
        ref = json.dumps(target)
        target["轮廓"]["正"][2][2] += 2
        new = json.dumps(target)
        def run(mesh, *args):
            return dispatch(["outline", mesh, "--target", ref, *args], main)
        report, code = run(ref, "--reference", new, "--tolerance", "0.01")
        self.assertEqual(code, 0)
        self.assertTrue(report["对照外形"][0]["超限"])
        self.assertEqual(run(new, "--tolerance", "1")[1], 2)
        self.assertEqual(run(new, "--tolerance", "2")[1], 0)
        self.assertEqual(run('{"cross_sections":[[5,20,20],[30,25,25]]}')[1], 2)
        for opts in (["--tolerance", "nan"], ["--rulers", "[]"], ["--target", new]):
            with self.assertRaises(ValueError):
                run(ref, *opts)

    def test_routes(self):
        self.assertEqual((len(GROUPS), len(COMMANDS), len(set(COMMANDS.values()))), (6, 80, 80))
        self.assertEqual(sum(map(len, checks().values())), len(CHECKS))
        for name in [*GROUPS, *COMMANDS, *examples(), "figure"]:
            with self.subTest(name=name):
                reply, code = dispatch(["help", name], main)
                self.assertTrue(name.isascii() and reply and not code)
                self.assertNotRegex(json.dumps(reply, ensure_ascii=False), "--[一-鿿]")
        self.assertTrue(all(p.isascii() for p in inputs()))
        with self.assertRaises(ValueError):
            dispatch(["帮助"], main)

    def test_help_recipes(self):
        for key in ("rim", "mesh", "flex", "gallery"):
            shown, _ = dispatch(["help", key], main)
            source, _ = main(["帮助", COMMANDS[key]])
            for field, value in source.items():
                if isinstance(value, dict) or (key == "mesh" and isinstance(value, list)):
                    self.assertEqual(shown[field], value)
        with TemporaryDirectory() as folder:
            path = Path(folder)/"case.json"
            recipe = dispatch(["help", "rim"], main)[0]["示例"]
            path.write_text(json.dumps(recipe))
            self.assertEqual(dispatch(["rim", str(path)], main), dispatch(["rim", "--example"], main))
        self.assertIn("骨架", dispatch(["help", "sections"], main)[0]["取轨"])

    def test_paths_and_data(self):
        def echo(a):
            return a, 0

        self.assertEqual(
            dispatch(["rig", "head", "elbow", "compare", "--quiet"], echo)[0],
            ["骨架", "head", "elbow", "compare", "--安静"],
        )
        self.assertEqual(dispatch(["joint", "--example", "elbow"], echo)[0], ["关节", "--示例", "屈肘"])
        self.assertEqual(dispatch(["plan", "elbow-collapse"], main)[0]["编辑入口"], "./cli help dynamics")
        self.assertEqual(
            dispatch(["plan", "dynamic-fit"], main)[0]["建议"].split()[:2], ["weights", "--compare"]
        )
        for key in ("drape", "cladding"):
            self.assertEqual(dispatch(["plan", key], main)[0]["编辑入口"], "./cli help " + key)

    def test_general_and_character_projects(self):
        def start(*args):
            return dispatch(["init", *args], main)[0]

        self.assertEqual(start()["stage"], "scale")
        self.assertEqual(start("--done", "scale", "blockout")["stage"], "surface")
        self.assertEqual(start("--done", "head")["stage"], "eyes")
        self.assertEqual(start("character", "--done", "head", "eyes")["stage"], "mouth")
        self.assertEqual(start("character", "--done", "body")["stage"], "review")
        with self.assertRaises(ValueError):
            start("general", "--done", "head")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, folder, first in (("general", "models", "scale"), ("character", "body", "head")):
                path = root / name
                mode = [] if name == "general" else [name]
                report = start(*mode, "--new", str(path))
                self.assertEqual({p.name for p in path.iterdir()}, {
                    "references", folder, "reviews", "records", "progress.json"
                })
                manifest = Path(report["进度清单"])
                before = manifest.read_bytes()
                self.assertEqual(json.loads(before)["workflow"], name)
                self.assertEqual(start("--manifest", str(manifest))["stage"], first)
                self.assertEqual(dispatch(["plan", name], main)[0]["流程"], report["流程"])
                with self.assertRaises(ValueError):
                    start("--new", str(path))
                with self.assertRaises(ValueError):
                    start("general" if mode else "character", "--manifest", str(manifest))
                self.assertEqual(manifest.read_bytes(), before)
            legacy = root / "legacy.json"
            legacy.write_text('{"existing":[],"model_description":"使用座舱起稿列出的阶段名。头壳不含眼球、口腔。"}')
            self.assertEqual(start("--manifest", str(legacy))["stage"], "head")
            legacy.write_text('{"existing":["头颈","眼球"]}')
            self.assertEqual(start("--manifest", str(legacy))["stage"], "mouth")
            legacy.write_text('{"workflow":"other","existing":[]}')
            with self.assertRaises(ValueError):
                start("--manifest", str(legacy))

    def test_generated_paths(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for op in ("body", "curves", "protect", "sections"):
                src, dst = root / op, root / (op + "-report")
                sample, rc = dispatch([op, "--example", str(src)], main)
                self.assertEqual(rc, 0)
                _, rc = dispatch([op, sample["配方"], str(dst)], main)
                self.assertEqual(rc, 0)
                self.assertTrue((dst / "index.html").is_file())
            for path in root.rglob("*"):
                self.assertTrue(path.name.isascii(), path)

    def test_reports(self):
        from skin_accept import comparison_demo

        with TemporaryDirectory() as tmp, patch.object(loft_payload, "CACHE", Path(tmp)):
            items = comparison_demo()
            names = ("配方", "原控制", "原绑定", "比较配方")
            report = dict(zip(names, (str(loft_payload.publish(v)) for v in items), strict=True))
            inputs = loft_payload.report_inputs
            self.assertEqual(inputs(report, baseline=True, task="比较配方"), list(items))
            with self.assertRaises(ValueError):
                inputs(report, baseline=True, task="反求配方")
            with self.assertRaises(ValueError):
                inputs(report)
            report.update(控制=report["原控制"], 绑定=report["原绑定"])
            self.assertEqual(inputs(report), list(items[:3]))
            for invalid in (dict(report, 未过=["blocked"]), dict(report, 控制="/tmp/input.json")):
                with self.assertRaises(ValueError):
                    inputs(invalid)
            Path(report["绑定"]).write_text("{}")
            with self.assertRaises(ValueError):
                inputs(report)


if __name__ == "__main__":
    unittest.main()
