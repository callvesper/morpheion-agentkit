"""Exercise the public query API, including submodes, restraint and task ordering."""

import unittest

from cli import main
from command_catalog import COMMANDS, SESSION
from interface import dispatch
from tool_index import MODES, TOOLS, template


def query(*args):
    data, code = dispatch(list(args), main)
    assert code == 0
    return data


def routes(words):
    return [row["入口"] for row in query("plan", words).get("待查", [])]


class Discovery(unittest.TestCase):
    def test_catalog(self):
        d = query("help", "--index", "--verbose")["工具"]
        self.assertEqual(set(d), set(TOOLS) | set(MODES))
        for key, label in COMMANDS.items():
            self.assertIn(key, query("help", "--index", label)["工具"])
            self.assertIn(key, [cmd.split()[0] for cmd in routes(label)])
        for key in SESSION:
            self.assertIn("用途", query("help", key))
        for key, spec in d.items():
            self.assertTrue(all(spec[k] for k in ("输入模板", "实件复查", "用途", "相关侧栏")))
            self.assertNotIn("--example", spec["输入模板"])
            if key.split()[0] not in ("plan", "figure"):
                dispatch(template(key).split(), lambda a: ({}, 0))
        self.assertIn("mesh --lod", query("help", "--index", "减面")["工具"])

    def test_ranked_keyword_search(self):
        from storage import canonical
        import json

        mixed = query("help", "--index", "曲面 光顺 zebra curvature")
        self.assertEqual(mixed, query("help", "--index", "曲面", "光顺", "zebra", "curvature"))
        self.assertEqual(mixed, query("help", "--index", "curvature  ZEBRA，光顺、曲面 zebra"))
        # The CLI sorts JSON object keys. Consumers must not depend on their order.
        wire = json.loads(canonical(mixed))
        self.assertEqual(wire["recommended_tool"], "surface-scan")
        self.assertEqual(wire["search_ranking"][0], "surface-scan")
        self.assertEqual(set(wire["search_ranking"]), set(wire["model_tools"]))
        self.assertEqual(wire["example_argv"][0], "surface-scan")
        self.assertIn("loft", wire["model_tools"])
        self.assertLess(len(canonical(mixed)), 5900)
        for words, tool in (("曲面 smooth zebra", "surface-scan"), ("口周 光顺", "sculpt"),
                            ("下颊 下唇", "sculpt"), ("未知词 斑马纹", "surface-scan"),
                            ("尺寸 包围盒", "inspect --delivery")):
            row = query("help", "--index", words)
            self.assertEqual(row["首选工具"], tool, words)
            self.assertEqual(row["search_ranking"][0], tool)
        for words in ("xyzunknown 未登记词", "不要 减面", "skip zebra"):
            self.assertFalse(query("help", "--index", words)["匹配"])
        for words in ("inspect --delivery", "inspect   --delivery", "inspect --delivery 尺寸"):
            data = query("help", "--index", words)
            self.assertEqual(list(data["工具"]), ["inspect --delivery"])
            self.assertEqual(data["工具"]["inspect --delivery"]["inventory_argv"][-1], "--list")

    def test_short_help(self):
        from morpheion_core import json_io as json

        for key in ["cloth", "ornaments", "transfer"]:
            short = query("help", key)
            full = query("help", key, "--verbose")
            self.assertEqual(short["用法"], full["用法"])
            self.assertEqual(set(short["展开配方"]["字段"]), set(full) - set(short))
            self.assertLess(len(json.dumps(short)), len(json.dumps(full)))
        self.assertIn("--next", str(query("help", "preview")))
        self.assertNotIn("--next", str(query("plan", "twist")["待查"]))
        self.assertIn("工具试片", query("plan", "contact"))
        self.assertNotIn("--example", query("plan", "contact")["实模入口"])

    def test_exact_specialist_help(self):
        for mode in MODES:
            with self.subTest(mode=mode):
                def no_execution(_):
                    raise AssertionError("mode help must be metadata only")
                data, code = dispatch(["help", *mode.split()], no_execution)
                self.assertEqual(code,0)
                self.assertEqual(data, query("help",mode))
                self.assertEqual(data["tool"],mode)
                self.assertEqual(data["命令模板"],template(mode))
                self.assertIn("mode_details",query("help",mode,"--verbose"))
        self.assertIn("--list", query("help","inspect","--delivery")["usage"])
        self.assertEqual(query("help","blender")["topic"],"blender")
        self.assertIn("plugins", query("help","--index","blender")["session_help"])
        self.assertIn("toolkit_version",query("help","version"))
        for args in [["inspect","--unknown"],["inspect","--delivery","test.blend"],["stop","now"]]:
            with self.assertRaises(ValueError):
                dispatch(["help",*args],lambda _:self.fail("unexpected execution"))
        with self.assertRaisesRegex(ValueError,"help --index"):
            query("help","not-a-command")

    def test_multiple(self):
        cases = [
            ("抬臂袖子穿模", "contact --scan", "颏部有一条黑线", "protect"),
            ("屈膝时像弯管", "overlap", "外侧有阴影断层", "protect"),
            ("双轴组合应变", "relay --coupled", "裙摆穿插", "contact --scan"),
            ("换重后足底打滑", "contact --balance", "鞋口穿脚", "contact --scan"),
            ("前臂旋腕收瘪", "flex --twist", "袖口穿手", "contact --scan"),
            ("袖身垂感发硬", "cloth", "袖口相穿", "contact --scan"),
            ("闭眼漏出虹膜", "figure face --preset", "眼角有暗边", "protect"),
            ("局部环切迁移", "mesh", "检查形差峰值", "compare"),
            ("局部试修", "preview --fit", "保护邻区", "protect"),
            ("头发出现断层", "groom", "复核投影遮挡", "cover"),
        ]
        for a, x, b, y in cases:
            for word in (a + "，" + b, b + "同时" + a):
                with self.subTest(word=word):
                    pending = routes(word)
                    self.assertTrue(all(any(t.startswith(k) for t in pending) for k in (x, y)), pending)
                    self.assertEqual(len(pending), len(set(pending)))
        self.assertEqual(len(routes("袖口穿手和眼睑黑线")), 2)
        for text in ("膝窝搭盖和双髋应变超限，还要查袖口穿手", "双髋应变超限，膝窝搭盖与袖口穿手"):
            for key in ("overlap --audit", "relay --coupled", "contact --scan"):
                self.assertIn(key, str(routes(text)))

    def test_scope(self):
        self.assertFalse(routes("不要减面"))
        self.assertFalse(routes("没有穿模"))
        self.assertNotIn("contact --scan", str(routes("没有穿模，但小腿轮廓不顺")))
        self.assertNotIn("mesh", str(routes("袖口穿手，不做减面")))
        self.assertTrue(query("plan", "膝关节禁止搭盖，袖子穿模")["只诊断"])
        self.assertEqual(query("plan", "屈膝，禁止搭盖")["运动方式"], "待判断")
        self.assertEqual(query("plan", "袖口穿手，xyz未知")["未识别子句"], [2])
        self.assertNotIn("grid", str(routes("对三角网格批量生成候选，按改善量排序")))
        self.assertEqual(routes("小腿四缘轮廓")[0].split()[0], "curves")
        self.assertEqual(routes("同机位同灯对比")[0].split()[0], "gallery")
        self.assertEqual(routes("轮廓法线图快渲")[0].split()[:2], ["dataset", "render"])
        self.assertIn("mesh --lod", str(routes("降面并保住屈膝形状")))
        self.assertEqual(routes("区外位移，区外位移"), routes("区外位移"))
        for q in ("主模，袖子穿模", "不要查@path", "合回"):
            with self.assertRaises(ValueError):
                query("plan", q)


if __name__ == "__main__":
    unittest.main()
