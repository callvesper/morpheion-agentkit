"""Mechanics at bends, width and twist on separate rings, protected roots and follower mapping."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.groom import Plan, Profile, layout
from morpheion_agentkit.groom_along import carry, closest, derivative
from morpheion_agentkit.groom_case import along, example, paths
from morpheion_agentkit.locks import Lock, describe


def recipe():
    return along()["配方"]


def stack():
    return [l for items in describe(paths()).values() for l in items]


def straight(name="主", x=0.0, pin=2, ribbon=False):
    return Lock(
        dict(
            名称=name,
            层="组",
            类型="片" if ribbon else "束",
            横点=12,
            宽向=[1, 0, 0],
            固定点=pin,
            路径=[[x, 0.0, 25.0 * k, 6.0, 2.0, 0.0] for k in range(5)],
        )
    )


def span(host, seat, **kwargs):
    group = dict(
        名称="一",
        主束=[host.name],
        沿束=[[0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0], [0.26, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0], *seat],
        **kwargs,
    )
    return dict(名称="调整", 组=[group], 限移mm=50.0, 主伸缩范围=[0.2, 2.0])


def move(plan, lock):
    p = lock.points
    ranges = layout(dict(束组=[lock.spec]))[0]
    d, _ = plan.offsets(ranges, p)
    return (p + d).reshape(lock.rings.shape)


class AlongTest(unittest.TestCase):
    def test_stroke(self):
        from morpheion_agentkit.groom_along import stroke

        s = straight()
        r = stroke(s, 0.55, 0.41, [1.0, 2.0, 0.1], 0.86, 0.8, 5.0, 9.0)
        p = Plan(r).bind([s])
        m = move(p, s)
        self.assertTrue(np.array_equal(m[:5], s.rings[:5]))
        self.assertTrue(np.array_equal(m[-1], s.rings[-1]))
        self.assertGreater(float(abs(m - s.rings).max()), 1.9)

    def test_tip(self):
        from morpheion_agentkit.groom_along import stroke

        s = straight(pin=1)
        r = stroke(s, 1.0, 1.0, [0.0, 1.0, 2.0], 1.0, 1.0, 0.0, 5.0)
        m = move(Plan(r).bind([s]), s)
        np.testing.assert_allclose(m[-1], s.rings[-1] + [0.0, 1.0, 2.0], atol=1.0e-7)
        self.assertTrue(np.array_equal(m[0], s.rings[0]))
        with self.assertRaises(ValueError):
            stroke(s, 1.0, 1.0, [0.0, 0.0, 0.0], 1.0, 1.0, 0.0, 5.0)
        with self.assertRaises(ValueError):
            stroke(straight(pin=5), 0.4, 0.3, [0.0, 1.0, 2.0], 1.0, 1.0, 0.0, 6.0)

    def test_same_layer(self):
        doc = recipe()
        Plan(doc)
        for rule in [
            dict(后束={}),
            dict(后束={"弧束": ["青弧"]}),
            dict(后束={"弧束": ["边线", "边线"]}),
            dict(后束={"其他": ["金线"]}),
            dict(夹露上限=-1),
            dict(夹露上限=True),
        ]:
            with self.assertRaises(ValueError):
                Plan(dict(doc, 层次=[dict(doc["层次"][1], **rule)]))

    def test_derivative(self):
        profile = Profile([[0.0, 0.0], [0.17, 1.4], [0.7, 1.7], [0.86, 1.2], [1.0, -2.0]], (-2, 2))
        # The two second derivatives may differ at a knot. Test knot slopes directly.
        np.testing.assert_allclose(derivative(profile, profile.t), profile.m, atol=1.0e-13)
        t = np.linspace(-0.1, 1.1, 101) + 0.00027
        h = 1.0e-7
        np.testing.assert_allclose(
            derivative(profile, t), (profile(t + h) - profile(t - h)) / (2.0 * h), atol=2.0e-6
        )

    def test_turn(self):
        a = np.array([[0.0, 0.0, 1.0], [0.0, -1.0, 0.0]])
        b = np.array([[0.6, 0.0, 0.8], [0.0, -0.8, 0.6]])
        v = np.array([[1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
        np.testing.assert_allclose(carry(a, b, a), b, atol=1.0e-12)
        q = carry(a, b, v)
        np.testing.assert_allclose((q * b).sum(1), 0.0, atol=1.0e-12)
        np.testing.assert_allclose((q * q).sum(1), 1.0, atol=1.0e-12)
        with self.assertRaises(ValueError):
            carry(a, -a, v)

    def test_identity(self):
        s = straight()
        cfg = span(s, [[1, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0]])
        p = Plan(cfg).bind([s])
        self.assertTrue(np.array_equal(s.rings, move(p, s)))

    def test_scale_roll(self):
        s = straight()
        cfg = span(s, [[0.75, 0.0, 0.0, 0.0, 0.6, 1.4, 30.0], [1, 0.0, 0.0, 0.0, 0.6, 1.4, 30.0]])
        shape = move(Plan(cfg).bind([s]), s)
        np.testing.assert_allclose(shape[-1, 0], [1.8 * np.cos(np.pi / 6), 0.9, 100.0], atol=1.0e-9)
        np.testing.assert_allclose(shape[-1, 3], [-0.7, 1.4 * np.cos(np.pi / 6), 100.0], atol=1.0e-9)
        self.assertTrue(np.array_equal(shape[:5], s.rings[:5]))

    def test_ribbon(self):
        s = straight(ribbon=True)
        p = Plan(span(s, [[1.0, 2.0, 4.0, 6.0, 0.7, 0.8, 0.0]])).bind([s])
        m = move(p, s)
        np.testing.assert_allclose(m[-1, 0], [-0.1, 4.0, 106.0], atol=1.0e-9)
        np.testing.assert_allclose(m[-1, -1], [4.1, 4.0, 106.0], atol=1.0e-9)

    def test_curve_guide(self):
        source = stack()
        cfg = recipe()
        snapshot = deepcopy(cfg)
        p = Plan(cfg).bind(source)
        s = next(l for l in source if l.name == "青弧")
        m = move(p, s)
        _, ctrl = layout(dict(束组=[s.spec]))
        delta, _ = p.offsets(ctrl, s.keys[:, :3])
        np.testing.assert_allclose(s.keys[:, :3] + delta, m[:: s.steps].mean(1), atol=1.0e-7)
        self.assertEqual(cfg, snapshot)

    def test_folded(self):
        coords = [[0, 0, 0], [0, 0, 30], [10, 0, 45], [30, 0, 45], [40, 0, 30], [40, 0, 0]]
        s = Lock(
            dict(
                名称="绕线",
                层="甲",
                路径=[[*v, 2.0, 1.0, 0.0] for v in coords],
                宽向=[0, 1, 0],
                分段=6,
                固定点=2,
            )
        )
        p = Plan(span(s, [[0.5, 0.0, 0.0, 0.0, 1.0, 1.0, 0.0], [1.0, 0.0, 9.0, 0.0, 1.0, 1.0, 0.0]])).bind(
            [s]
        )
        m = move(p, s)
        np.testing.assert_allclose(m[0], s.rings[0])
        np.testing.assert_allclose(m[-1], s.rings[-1] + [0.0, 9.0, 0.0])

    def test_registered(self):
        s = straight()
        stripe = straight("随", 3.0)
        p = Plan(span(s, [[1, 0.0, 0.0, 0.0, 2.0, 1.0, 0.0]], 随束=["随"], 随束半径mm=4.0)).bind(
            [s, stripe]
        )
        tips = move(p, stripe)[-1].mean(0)
        np.testing.assert_allclose(tips, [6.0, 0.0, 100.0], atol=1.0e-8)
        np.testing.assert_allclose(closest(stripe.center, s), stripe.distance / 100.0)
        with self.assertRaises(ValueError):
            closest(stripe.center[::-1], s)

    def test_far(self):
        s = straight()
        with self.assertRaisesRegex(ValueError, "超出指定半径"):
            Plan(span(s, [[1, 0.0, 0.0, 0.0, 2.0, 1.0, 0.0]], 随束=["随"], 随束半径mm=1.0)).bind(
                [s, straight("随", 2.0)]
            )

    def test_pin(self):
        cfg = recipe()
        cfg["组"][0]["沿束"][1][4] = 0.7
        with self.assertRaisesRegex(ValueError, "固定根段"):
            Plan(cfg).bind(stack())

    def test_unbound(self):
        p = Plan(recipe())
        s = stack()[0]
        with self.assertRaisesRegex(ValueError, "绑定"):
            move(p, s)
        with self.assertRaisesRegex(ValueError, "缺少"):
            p.bind([s])
        p.bind(stack())
        with self.assertRaisesRegex(ValueError, "坐标"):
            p.bound[s.name].shift(s.points + 1.0)
        with self.assertRaises(ValueError):
            p.bound[s.name].shift(s.points[:-1])

    def test_bad_coords(self):
        for pos, value in [
            (0, -0.1),
            (1, True),
            (4, 0.0),
            (4, 8.1),
            (5, -1.0),
            (6, 400.0),
            (1, float("nan")),
        ]:
            f = recipe()
            f["组"][0]["沿束"][3][pos] = value
            with self.assertRaises(ValueError):
                Plan(f)

    def test_invalid_maps(self):
        for v in [
            {"缺少": [[0, 0], [1, 1]]},
            {"金线": []},
            {"金线": [[0, 0], [0.9, 1]]},
            {"金线": [[0, 0], [1, 0]]},
            {"金线": [[0, 0.5], [1, 0.35]]},
        ]:
            r = recipe()
            r["组"][0]["对位"] = v
            with self.assertRaises(ValueError):
                Plan(r)

    def test_inversion(self):
        s = straight()
        with self.assertRaises(ValueError):
            Plan(span(s, [[1, 1.0, 2.0, -130.0, 1.0, 1.0, 0.0]])).bind([s])
        with self.assertRaises(ValueError):
            Plan(dict(span(s, [[1, 1.0, 2.0, 0.0, 0.34, 1.0, 0.0]]), 强度=1.7))

    def test_mixed(self):
        r = recipe()
        more = example()["配方"]["组"][0]
        more.update(主束=["边线"], 随束=[])
        for line in more["收幅"]:
            line[1] += 48.0
        r["组"].append(more)
        s = stack()
        p = Plan(r).bind(s)
        self.assertEqual(len(p.paths), 1)
        for l in s:
            if l.name == "底面":
                self.assertTrue(np.array_equal(move(p, l), l.rings))
            else:
                self.assertFalse(np.array_equal(move(p, l), l.rings))

    def test_overrun(self):
        s = straight()
        p = Plan(dict(span(s, [[1.0, 7.0, 2.0, 1.0, 1.0, 1.0, 0.0]]), 限移mm=6.0)).bind([s])
        with self.assertRaisesRegex(ValueError, "限移"):
            move(p, s)


def run():
    x = unittest.TextTestRunner(verbosity=0).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(AlongTest)
    )
    if not x.wasSuccessful():
        raise ValueError("沿束测试失败")
    return dict(沿束自测=x.testsRun)
