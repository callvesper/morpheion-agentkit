"""Surface scan regressions on synthetic patches and the public CLI."""
import json
from pathlib import Path

from storage import ROOT
import unittest
from tempfile import TemporaryDirectory

import numpy as np

from cli import main
from interface import dispatch
from morpheion_core import inspect_surface as kernel
from morpheion_core import json_io
from surface_test import patch


class Selection(unittest.TestCase):
    def test_window_uses_full_support(self):
        p, f = patch(mode="fold")
        box = [-2, -2, -2, 2, 2, 2]
        all_report, fields = kernel.scan(p, f, fields=True)
        part, cropped = kernel.scan(p, f, fields=True, roi_box=box)
        use = (np.abs(p) <= 2).all(1)
        np.testing.assert_array_equal(cropped["valid"], fields["valid"] & use)
        for key in ("angles", "curvature", "reach"):
            np.testing.assert_allclose(cropped[key][use], fields[key][use], atol=1e-9)
        self.assertEqual(part["拓扑"], all_report["拓扑"])
        self.assertEqual(sum(part["覆盖"].values()), int(use.sum()))
        self.assertEqual(part["覆盖"]["采样不足"], 0)
        for row in part["候选"]:
            self.assertTrue(use[row["点"]])
            self.assertEqual(row["位置mm"], p[row["点"]].round(6).tolist())
        self.assertTrue(part["候选"])
        self.assertNotEqual(part["版本"], all_report["版本"])
        with self.assertRaises(ValueError):
            kernel.issue(part, all_report["版本"] + "/J1")
        with self.assertRaises(ValueError):
            kernel.scan(p, f, roi_box=[-1, -1, -1, 1, 1, float("inf")])
        for bad in ([100]*3+[101]*3, [2]*6, [-1]*5):
            with self.assertRaises(ValueError):
                kernel.scan(p, f, roi_box=bad)

    def test_front_sheet_outside_roi_occludes(self):
        p, f = patch()
        f = np.vstack([f, f + len(p)])
        p = np.vstack([p, p + [0, 0, 5]])
        locked, hidden = kernel.restrictions(p, f, [[0, 0, 0, .2]], "Z")
        row = kernel.scan(p, f, protected=locked, occluded=hidden, roi_box=[-2,-2,-1,2,2,1])
        self.assertEqual(row["覆盖"]["保护"], 1)
        self.assertEqual(row["覆盖"]["遮挡"], row["selected_vertices"] - 1)
        self.assertEqual(row["覆盖"]["已测无超限"], 0)


class Public(unittest.TestCase):
    def test_search_and_help(self):
        for term in ("曲面", "curvature", "ZEBRA", "光顺", "折痕", "inspect_surface.scan", "斑马纹"):
            result, _ = dispatch(["help", "--index", term], main)
            self.assertIn("surface-scan", result["工具"], term)
            self.assertEqual(result["首选工具"], "surface-scan")
        for cmd in ("surface-scan", "diagnose"):
            info, _ = dispatch(["help", cmd], main)
            self.assertIn("--roi-box", str(info))
            self.assertIn("--object", str(info))
        self.assertIn("--report", str(dispatch(["help", "report-diagnose"], main)[0]))

    def test_command_roundtrip(self):
        old, status = dispatch(["diagnose", str(ROOT/"samples/knob.json")], main)
        new, code = dispatch(["surface-scan", str(ROOT/"samples/knob.json")], main)
        self.assertEqual((old,status), (new,code))
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"report.json"
            path.write_text(json_io.public_dumps(new), encoding="utf-8")
            self.assertEqual(dispatch(["report-diagnose","--report", str(path)], main),
                             dispatch(["plan","--report", str(path)], main))

    def test_cross_check_preserves_receipt(self):
        import hashlib
        from unittest.mock import patch as mock
        from morpheion_core import jaw_check
        from storage import digest
        p, f = patch()
        scan = kernel.scan(p, f, conditions=kernel.condition_key([], None))
        receipt = dict(点摘要=hashlib.sha256(p.astype("<f8")).hexdigest(),
                       面摘要=hashlib.sha256(f.astype("<i4")).hexdigest(),
                       侧颌=digest(jaw_check.inspect(p, f)), 扫描=digest(scan), 原件与选择不变=True)
        info = dict(进程=116, 部件={"放样": dict(回装点位最大误差mm=0, 自交对=0)}, 提示=[])
        with mock("surface_cli.evaluate", return_value=(p, f, info)), \
                mock("session_client.study", return_value=(receipt, info)):
            row, _ = dispatch(["diagnose", str(ROOT/"samples/knob.json"), "--cross-check"], main)
            self.assertTrue(row["对测"]["侧颌与全表逐项一致"])
            self.assertTrue(row["对测"]["选择不变"])

    def test_pair_and_query_scope(self):
        recipe = json.loads((ROOT/"samples/knob.json").read_bytes())
        src = json.dumps(recipe)
        args = ["surface-scan", src, "--view", "-Y", "--roi-box", "-28", "-30", "-2", "28", "30", "36"]
        result, status = dispatch(args + ["--reference", src, "--next"], main)
        self.assertIn("实测诊断", result)
        self.assertTrue(result["候选数"])
        same = result["surface_comparison"]
        self.assertTrue(same["identical_triangle_indices"])
        self.assertEqual(same["by_index"]["max_shared_displacement_mm"], 0)
        self.assertEqual(same["by_index"]["new_exceedances"], 0)
        query = ["--query", result["版本"]+"/J1"]
        hit, rc = dispatch(args + query, main)
        self.assertEqual(status, rc)
        self.assertEqual(hit["定位"]["编号"], "J1")
        with self.assertRaisesRegex(ValueError, "版本"):
            dispatch(args[:-1] + ["37"] + query, main)
        recipe["ring_points"] = 36
        pair, _ = dispatch(args + ["--reference", json.dumps(recipe)], main)
        self.assertFalse(pair["surface_comparison"]["identical_triangle_indices"])
        self.assertNotIn("by_index", pair["surface_comparison"])
        self.assertIn("after_minus_before", pair["surface_comparison"])

    def test_scan_file_can_be_diagnosed(self):
        with TemporaryDirectory() as td:
            maps = str(Path(td) / "maps")
            data, _ = dispatch(["surface-scan",str(ROOT/"samples/knob.json"),"--maps",maps],main)
            saved = Path(data["surface_maps"]["scan_file"])
            full = json_io.loads(saved.read_bytes())
            self.assertEqual(full["版本"],data["版本"])
            self.assertEqual(len(full["候选"]), data["候选数"])
            self.assertEqual(dispatch(["report-diagnose","--report",str(saved)],main)[1], 0)

    def test_no_samples_is_not_a_pass(self):
        row, status = dispatch(["surface-scan", str(ROOT/"samples/knob.json"), "--guard-sphere",
                                "0","0","0","200","--next"], main)
        self.assertEqual(status, 2)
        self.assertEqual(row["surface_metrics"]["valid_vertices"], 0)
        self.assertIn("提示",row)
        self.assertIn("sampling", str(row["实测诊断"]))

    def test_bad_arguments(self):
        for args in (["file.blend"], ["file.json","--object","A"],
                     ["file.json", "--roi-box", "1", "2"], ["file.json", "--reference-object", "A"],
                     ["file.blend", "--object", "A", "--cross-check"],
                     ["-","--reference","-"]):
            with self.subTest(args=args), self.assertRaises(ValueError):
                dispatch(["surface-scan", *args], main)
