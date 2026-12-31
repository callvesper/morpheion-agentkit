import subprocess, math
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from morpheion_core import json_io as json
from figure_guide import guide as g, spindle

d = g.load()
keys = ("二次元游戏", "女性", "综合")


def result(k, x):
    return g.calculate(d, *keys, "腰胯外缘", {k: x})["结果"][0]


r = result("腰宽", 160)
assert [round(x, 1) for x in r["建议区间"]] == [311.2, 317.8]
assert math.isclose(result("腰胯最大横宽", r["参考值"])["参考值"], 160)
assert not g.calculate(d, "写实", *keys[1:])["结果"]
assert not g.calculate(d, *keys[:2], "成年女性")["结果"]
young = g.calculate(d, *keys[:2], "少女")["结果"]
assert young and all(a["比例区间"] is None for a in young)
for digit in ("食指", "中指", "无名指", "小指"):
    length = digit + "骨长"
    parts = g.calculate(d, *keys, "手部", {length: 80})["结果"]
    assert len(parts) == 3 and all(r["组数"] == 2 for r in parts)
    assert math.isclose(sum(r["参考值"] for r in parts), 80)
    for row in parts:
        reverse = g.calculate(d, *keys, "手部", {row["目标"]: row["参考值"]})
        assert math.isclose(reverse["结果"][0]["参考值"], 80)
assert not g.calculate(d, *keys[:2], "少女", "手部")["结果"]
face = g.calculate(d, *keys, "下半脸", {"眼颏高": 100})["结果"]
assert len(face) == 6 and all(r["组数"] == 10 for r in face)
for row in face:
    reverse = g.calculate(d, *keys, "下半脸", {row["目标"]: row["参考值"]})
    assert math.isclose(reverse["结果"][0]["参考值"], 100)
assert not g.calculate(d, *keys[:2], "少女", "下半脸")["结果"]
assert not g.calculate(d, *keys[:2], "成年女性", "下半脸")["结果"]
for invalid in ["{}", '{"model_version":1,"model_version":2}']:
    try:
        g.decode(invalid)
    except ValueError:
        pass
    else:
        raise AssertionError()
rows = [[15, 0, 100, 10, 12, 0], [15, 0, 50, 10, 12, 0], [15, 0, 0, 10, 12, 0]]
recipe = dict(上界=100, 下界=0, 内缘=[0.5, 2], 外缘=[0.5, 4], 半厚=[0.5, 1])
assert spindle.apply(rows, recipe) == [rows[0], [18, 0, 50, 11, 13, 0], rows[2]]
assert rows[1][0] == 15
assert json.loads(
    subprocess.check_output([str(Path(__file__).with_name("cli")), "check"])
)["摘要"] == g.digest(d)
print("换算、缺测、单样本、导入校验、纺锤与入口通过")
from figure_guide.bridge import Bridge

for s in [0, 0.25, -0.4]:
    for k in [0.012, 0.017]:
        b = Bridge(
            dict(顶点=55, 曲率=k, 桥深=70, 平底半宽=5, 边缘落差=s, 转角宽=6, 转角高=4)
        )
        pts = b.sample(85)
        assert b.base(0) == 70 and b.crease(0) == 55 and b.crease(60) == b.crease(-60)
        assert b.corner(0) == (5, b.base(5)) and b.corner(1) == (11, 74 + s)
        assert all(
            math.isclose(x, -u) and math.isclose(y, v)
            for line in pts.values()
            for (x, y), (u, v) in zip(line, reversed(line))
        )
print("桥面六组系数和左右对称通过")

from figure_guide import torso

sample = Path(__file__).with_name("torso.json")
t = g.read(sample)
pen = torso.stroke(t)["截面变形"]
rows = pen["增量"]
assert len(rows) == 10 and rows[0][1:] == rows[-1][1:] == [0] * 4
for (_, width, front, back), (_, w, depth, x, y) in zip(t["截面"].values(), rows[1:-1]):
    assert x == 0 and w == width
    assert math.isclose(y - depth / 2, -front, abs_tol=1e-10)
    assert math.isclose(y + depth / 2, back, abs_tol=1e-10)
for i in range(3):
    result = torso.stroke(t, [int(i == j) for j in range(3)])["截面变形"]
    for k, row in zip(t["截面"], result["增量"][1:-1]):
        assert any(row[1:]) == (k in torso.STATIONS[i])
for bad in [dict(t, 选点=True), dict(t, 下界=60), dict(t, 保护=[-1]),
            dict(t, 截面={}), dict(t, 截面=dict(t["截面"], 胸峰=[381, 0, 0, math.nan]))]:
    try:
        torso.stroke(bad)
    except ValueError:
        continue
    raise AssertionError("躯干错误输入未拦截")
assert t == g.read(sample)
print("躯干八站前后缘、分区与错误输入通过")

leg = g.read(sample.with_name("legs.json"))
leg["截面"]["膝心"][1:] = [.1, .3, .2, -.1]
for side, sign in (("+X", 1), ("-X", -1)):
    for i in range(3):
        spec = torso.leg(dict(leg, 侧=side), [int(i == j) for j in range(3)])["截面变形"]
        assert spec["增量"][0][1:] == spec["增量"][-1][1:] == [0] * 4
        for key, (z, w, d, x, y) in zip(leg["截面"], spec["增量"][1:-1]):
            edges = [w / 2 - sign * x, w / 2 + sign * x, d / 2 - y, d / 2 + y]
            expected = leg["截面"][key][1:] if key in torso.LEG_STATIONS[i] else [0] * 4
            assert all(math.isclose(a, b, abs_tol=1e-10) for a, b in zip(edges, expected))
for bad in [dict(leg, 侧="左"), dict(leg, 截面=dict(leg["截面"], 膝心=[530, 1, 1, 1])), t]:
    try:
        torso.leg(bad)
    except ValueError:
        continue
    raise AssertionError("下肢预制错误输入未拦截")
print("双侧四缘、膝区分控及预制隔离通过")

arm = g.read(sample.with_name("arms.json"))
arm["截面"]["肘心"][1:] = [.1, -.1, .3, .2]
for side, sign in (("+X", 1), ("-X", -1)):
    trial = dict(arm, 侧=side, 腕点=[sign * 330, -40, 900], 肩点=[sign * 130, 5, 1300])
    for i in range(3):
        spec = torso.arm(trial, [int(i == j) for j in range(3)])["截面变形"]
        assert spec["原点"] == trial["腕点"]
        axis, width = spec["轴向"], spec["宽向"]
        assert width[0] > 0 and sign * width[2] > 0 and sign * axis[0] < 0
        assert abs(sum(x*y for x, y in zip(axis, width))) < 1e-10
        for key, (h, w, d, x, y) in zip(arm["截面"], spec["增量"][1:-1]):
            edges = [w/2 - sign*x, w/2 + sign*x, d/2 - y, d/2 + y]
            expected = arm["截面"][key][1:] if key in torso.ARM_STATIONS[i] else [0]*4
            assert all(math.isclose(a, b, abs_tol=1e-10) for a, b in zip(edges, expected))
for bad in [dict(arm, 肩点=arm["腕点"]), dict(arm, 腕点=[0, 0]), dict(arm, 上界=461),
            dict(arm, 肩点=[0, 0, -500]), dict(arm, 下界=-1), leg]:
    try:
        torso.arm(bad)
    except ValueError:
        continue
    raise AssertionError("上肢输入错误未拦截")
print("腕肩斜轴、四缘镜像、三段分控和轴长校验通过")
