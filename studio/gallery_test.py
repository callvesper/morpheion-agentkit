"""Use mock camera receipts for negative cases. Real EEVEE images are separate."""

import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import gallery
from morpheion_agentkit.photo_recipe import example
from gallery_cli import command, file_spec
from storage import canonical, sha


class GalleryTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.d = Path(self.temp.name)
        self.spec = dict(
            标题="测灯",
            说明="测",
            版本=[dict(名称="以前", 工程="a" * 64), dict(名称="之后", 工程="b" * 64)],
            对象=["暖金"],
            对照=[dict(栏目="正面", 图片=["a.mock", "b.mock"])],
        )
        self.opts = dict(
            机位=example()["机位"][0],
            时刻=[1, 0.25],
            灯光="正面柔光",
            尺寸=[1080, 580],
            摄影="1" * 64,
            设备="2" * 64,
            投影峰差px=0,
            引擎="BLENDER_EEVEE_NEXT",
        )
        self.receipts = {}
        self.path = self.d / "gallery.json"
        self.path.write_text(canonical(self.spec))
        for label in "abcd":
            p = self.d / (label + ".mock")
            p.write_text("仅验证清单匹配 " + label)
            self.receipts[label] = deepcopy(dict(self.opts, sha256=sha(p)))
            p.with_suffix(".json").write_text(canonical(self.receipts[label]))

        def get_receipt(p, source):
            if source != ("a" if p.stem in "ac" else "b") * 64:
                raise ValueError("不符")
            return self.receipts[p.stem]

        stub = patch("gallery.image_proof", get_receipt)
        stub.start()
        self.addCleanup(stub.stop)

    def prepare(self):
        return gallery.prepare(self.d, self.spec)

    def reject(self):
        self.assertRaises(ValueError, self.prepare)

    def build(self):
        return command([str(self.path), "--编目"])[0]

    def test_pair(self):
        with self.assertRaises(ValueError):
            command([str(self.path), "--核对"])
        self.assertFalse((self.d / gallery.INDEX).exists())
        built = self.build()
        self.assertEqual(built["实拍数"], 2)
        self.assertEqual(built, self.build())
        self.assertEqual(built, command([str(self.path), "--核对"])[0])

    def test_single(self):
        self.spec["版本"].pop()
        self.spec["对照"][0]["图片"].pop()
        result = gallery.catalog(self.d, self.spec, True)
        self.assertEqual(result["实拍数"], 1)

    def test_light(self):
        self.receipts["b"]["灯光"] = "逆光"
        self.reject()

    def test_clock(self):
        self.receipts["b"]["时刻"][1] = 0.251
        self.reject()

    def test_fraction(self):
        for x in (True, -1, 1, 1e9, float("nan")):
            self.receipts["a"]["时刻"] = [1, x]
            self.reject()

    def test_camera(self):
        self.receipts["b"]["机位"]["角度"] = [0, 0.00001]
        self.reject()

    def test_size(self):
        self.receipts["b"]["尺寸"] = [580, 1080]
        self.reject()

    def test_labels(self):
        self.spec["版本"][0]["名称"] = "之后"
        self.reject()

    def test_device(self):
        self.receipts["b"]["设备"] = "3" * 64
        self.reject()

    def test_principle(self):
        self.receipts["b"]["投影峰差px"] = 0.12
        self.reject()

    def test_order(self):
        self.spec["对照"][0]["图片"].reverse()
        self.reject()

    def test_clipping(self):
        self.spec["对象"] = ["测试", "测试"]
        self.reject()

    def test_duplicate(self):
        self.spec["对照"].append(dict(栏目="另一次", 图片=["c.mock", "d.mock"]))
        self.reject()

    def test_ordinary(self):
        self.spec["对照"][0]["参照"] = "立绘"
        self.reject()

    def test_alias(self):
        path = self.d / "a.mock"
        path.unlink()
        path.symlink_to(self.d / "c.mock")
        self.reject()

    def test_escape(self):
        self.spec["标题"] = "</script><foo> & bar"
        self.assertNotIn(b"</script><foo>", gallery.render(self.prepare()[0]))

    def test_relative(self):
        for x in ("../b.mock", "a//b.mock", "/b.mock", "a\\b.mock", "./a.mock", "file:a.mock"):
            self.spec["对照"][0]["图片"][0] = x
            self.reject()

    def test_manual(self):
        self.build()
        path = self.d / gallery.INDEX
        path.write_text("保留")
        self.assertRaises(ValueError, self.build)
        self.assertEqual(path.read_text(), "保留")

    def test_partial(self):
        path = self.d / gallery.STATUS
        path.write_text("保留")
        self.assertRaises(ValueError, self.build)
        self.assertFalse((self.d / gallery.INDEX).exists())
        self.assertEqual(path.read_text(), "保留")

    def test_page_link(self):
        (self.d / gallery.INDEX).symlink_to(self.path)
        self.assertRaises(ValueError, self.build)
        self.assertEqual(file_spec(self.path), self.spec)

    def test_changes(self):
        self.build()
        (self.d / "b.json").write_text("变了")
        self.assertRaises(ValueError, self.build)

    def test_json(self):
        self.path.write_text('{"aa":2,"aa":1}')
        self.assertRaises(ValueError, file_spec, self.path)

    def test_local(self):
        self.assertRaises(ValueError, command, ["--示例", "--编目"])
        self.assertRaises(ValueError, command, [str(self.path)])
        self.assertRaises(ValueError, command, [str(self.path), "--核对", "--编目"])


def run():
    x = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(GalleryTest)
    )
    if not x.wasSuccessful():
        raise ValueError("样册测试失败")
    return dict(样册自测=x.testsRun)
