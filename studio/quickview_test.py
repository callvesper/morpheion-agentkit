"""Camera and depth controls, including equal silhouettes and hidden interior layers."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

from cli import main
from dataset_review import png_shape
from figure_io import read, save
from interface import dispatch
from quickview import basis, compare, raster, run
from storage import sha


def plate(depth):
    return np.array([[-2, -2, depth], [2, -2, depth], [2, 2, depth], [-2, 2, depth]], float)


F = np.array([[0, 1, 2], [2, 3, 0]], np.int32)


class View(unittest.TestCase):
    def test_z_buffer(self):
        outer = plate(1)
        merged = np.vstack([F, F + 4])
        for smooth in [True, False]:
            front = raster(outer, F, 81, 81, 0.1, smooth)
            self.assertEqual(np.isfinite(front[..., 0]).sum(), 41**2)
            self.assertEqual(front[40, 40].tolist(), [1, 0, 0, 1])
            for d in [-0.1, -2]:
                hidden = raster(np.vstack((outer, plate(d))), merged[::-1], 81, 81, 0.1, smooth)
                np.testing.assert_array_equal(hidden, front)
            shifted = raster(plate(1.5), F, 81, 81, 0.1, smooth)
            frame,ids = raster(np.vstack((outer,plate(1.5))),merged,81,81,.1,smooth,with_ids=True)
            np.testing.assert_array_equal(frame,shifted)
            self.assertEqual(set(np.unique(ids)),{-1,2,3})
            np.testing.assert_array_equal(ids>=0,np.isfinite(frame[:,:,0]))
            delta = compare(shifted, front)
            self.assertEqual(delta["轮廓交并比"], 1)
            self.assertAlmostEqual(delta["深差绝对值峰值"], 0.5)
        with self.assertRaises(ValueError):
            raster(outer, F + 5, 81, 81, 0.1, True)

    def test_axes_and_slope(self):
        for pos in [(0, 0), (90, 0), (-35, 22), (0, 90)]:
            m = basis(pos)
            np.testing.assert_allclose(m @ m.T, np.eye(3), atol=1e-10)
            self.assertAlmostEqual(np.linalg.det(m), 1)
        self.assertEqual((np.array([1, -2, 3]) @ basis((0, 0))).tolist(), [1, 3, 2])
        tilted = plate(1)
        tilted[:, 2] += tilted[:, 0] * 0.5
        data = raster(tilted, F, 81, 81, 0.1, False)
        self.assertAlmostEqual(float(data[40, 50, 0]), 1.5)
        np.testing.assert_allclose(data[40, 40, 1:], [-1 / np.sqrt(5), 0, 2 / np.sqrt(5)], atol=1e-6)

    def test_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            spec = folder / "job.json"
            job = {
                "宽高": [160, 192],
                "机位": [[0, 0], [-45, 10]],
                "站序": ["上", "中", "下"],
                "样本": [],
                "留缓冲": True,
            }
            for i in range(2):
                p = folder / f"{i}.npz"
                np.savez(p, v=plate(1)[:, [0, 2, 1]], f=F)
                job["样本"].append(
                    {
                        "文件": p.name,
                        "名称": f"trial{i}</script>",
                        "文件摘要": sha(p),
                        "标点": {"上": {"点号": 3}, "中": {"坐标": [0, 0, 0.4 * i]}, "下": {"点号": 0}},
                    }
                )
            save(spec, job)
            out = folder / "out"
            _, rc = dispatch(["dataset", "render", str(spec), str(out)], main)
            self.assertEqual(rc, 0)
            result = read(out / "result.json")
            self.assertEqual(result["样本"][0]["视图"]["条件"], result["条件"])
            self.assertNotIn("trial1</script>", (out / "index.html").read_text())
            np.testing.assert_allclose(result["样本"][1]["分段变化百分点"], [-10, 10])
            self.assertEqual(result["样本"][1]["画面"][0]["深差绝对值峰值"], 0)
            status = read(out / "STATIC_ACCEPTANCE_STATUS.json")
            for file, mark in status["文件"].items():
                self.assertEqual(sha(out / file), mark)
                if file.endswith(".png"):
                    self.assertEqual(png_shape((out / file).read_bytes()), (160, 192))
            with np.load(out / "s1-v1.npz", allow_pickle=False) as data:
                np.testing.assert_array_equal(np.isfinite(data["depth"]), data["mask"])
            job.update(通道=["clay"])
            save(spec, job)
            light = folder / "light"
            _, rc = run(spec, light)
            self.assertEqual(rc, 0)
            self.assertEqual(len(list(light.glob("*.png"))), 4)
            self.assertEqual(sha(out / "s1-v0-clay.png"), sha(light / "s1-v0-clay.png"))
            job.update(中心=[0, 0, 0], 画幅高=2)
            save(spec, job)
            data, rc = run(spec, folder / "crop")
            self.assertEqual(rc, 2)
            self.assertTrue(data["提示"])
            job["样本"][0]["文件摘要"] = "0" * 64
            save(spec, job)
            with self.assertRaises(ValueError):
                run(spec, folder / "bad")
            self.assertFalse((folder / "bad").exists())
