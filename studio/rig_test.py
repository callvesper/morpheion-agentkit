"""Regression tests for weights, followers, inverse skinning and frame interpolation."""

import unittest
from copy import deepcopy

import numpy as np

from morpheion_agentkit.articulation import Layers, angles, axis, mirrored
from morpheion_agentkit.function_mesh import unpack
from morpheion_agentkit.motion_frames import at, between, quaternion, rotation
from morpheion_agentkit.pose import matrices, plan, projected, stamp
from morpheion_agentkit.pose_correct import apply, solve, surface_targets
from morpheion_agentkit.cage import direct
from morpheion_agentkit.skinfield import Binding
from rig_cli import example, interpolate


def proposal(doc, ctrl, raw):
    return dict(
        来源=stamp(doc),
        控制=stamp(ctrl),
        绑定=stamp(raw),
        补形=[
            dict(
                名称="承压",
                姿势="复合",
                点移mm=[[0, 0.06, -0.1, 0.09], [3, 0.0, 0.12, 0.0]],
                限移mm=0.3,
                同用={"旋臂": 0.45},
            )
        ],
    )


def joint_proposal(doc, ctrl, raw):
    spec = proposal(doc, ctrl, raw)
    spec["补形"][0].update(
        联合目标mm={"旋臂": [[0, 0.042, -0.031, 0.046], [3, -0.023, 0.049, -0.004]]},
        容差mm=0.005,
    )
    return spec


def automatic_example(doc, ctrl, mixed):
    """Generate targets from a forward deformation, withholding the middle pose."""
    raw = deepcopy(mixed)
    raw["试姿"] = [
        dict(名称=name, 旋转度={"支架": [0, angle, 0]})
        for name, angle in zip(("起", "初", "中", "末", "峰"), (0, 10, 20, 30, 40))
    ]
    raw["试姿"][0]["回位"] = True
    rig = Binding(doc, ctrl, raw)
    v = unpack(doc["部件"][0]["形体"]["函数面"])[1]
    u = v.copy()
    u[[0, 3]] += [[0.04, -0.03, 0.06], [0.02, 0.05, 0]]

    def goal(i, gain):
        rot = rig.poses[i][2]
        d = gain * (rig.deform(u, rot) - rig.deform(v, rot))
        return [[j, *d[j].tolist()] for j in (0, 3)]

    row = dict(
        名称="承压",
        姿势="峰",
        点移mm=goal(5, 1),
        限移mm=0.2,
        同用={k: "自动" for k in ("起", "初", "中", "末")},
        联合目标mm={"初": goal(2, 0.15625), "末": goal(4, 0.84375)},
        驱动值={x["名称"]: x["旋转度"]["支架"][1] for x in raw["试姿"]},
    )
    return raw, dict(来源=stamp(doc), 控制=stamp(ctrl), 绑定=stamp(raw), 补形=[row])


def surface_example(doc, ctrl, raw, stage="蒙皮后", local=False):
    """One full surface and one shuffled partial patch of the same mixed-weight body."""
    spec = proposal(doc, ctrl, raw)
    row = spec["补形"][0]
    del row["点移mm"]
    binding = Binding(doc, ctrl, raw)
    _, v, table = unpack(doc["部件"][0]["形体"]["函数面"])
    faces = [f[1 : 1 + int(f[0])] for f in table]
    poses = {}
    for name, ref, rot, _ in binding.poses[1:]:
        p = binding.positions(v, ref)
        q = p.copy()
        q[[0, 3]] += row["同用"].get(name, 1) * np.array([[0.04, -0.03, 0.06], [0.02, 0.05, 0]])
        if stage == "蒙皮后":
            p, q = binding.deform(p, rot), binding.deform(q, rot)
        sample = poses[name] = {}
        if local:
            m = np.eye(4)
            m[:3, :3], m[:3, 3] = matrices([25, -30, 17]), [90, 50, -32]
            sample["局部到世界"] = m.tolist()
            p, q = [(u - m[:3, 3]) @ m[:3, :3] for u in (p, q)]
        if name == row["姿势"]:
            sample.update(基面=direct(p, faces), 目标=direct(q, faces))
        else:
            sample["点对mm"] = [[j, *p[j].tolist(), *q[j].tolist()] for j in (3, 0)]
    row["目标面"] = dict(阶段=stage, 坐标系="局部mm" if local else "世界mm", 逐姿=poses)
    return spec


class TestRig(unittest.TestCase):
    def setUp(self):
        self.d, self.c, self.b = example()
        self.rig = Binding(self.d, self.c, self.b)
        self.p = {row["名称"]: unpack(row["形体"]["函数面"])[1] for row in self.d["部件"]}
        self.spec = proposal(self.d, self.c, self.b)

    def test_surface_transfer(self):
        from morpheion_agentkit.pose import expansion

        raw = dict(self.b, 权重={"支架": [[0, 0.25], [3, 0.64]]}, 保护=[1])
        for stage in ("蒙皮前", "蒙皮后"):
            for local in (True, False):
                spec = surface_example(self.d, self.c, raw, stage, local)
                before = stamp(spec)
                ctrl, bound, notes, points = apply(self.d, self.c, raw, spec, include_targets=True)
                self.assertEqual(stamp(spec), before)
                self.assertEqual((ctrl, bound), apply(self.d, self.c, raw, points)[:2])
                ids, delta = expansion(ctrl["形态"]["承压"]["甲"], self.rig.count)
                np.testing.assert_array_equal(ids, [0, 3])
                np.testing.assert_allclose(delta, [[0.04, -0.03, 0.06], [0.02, 0.05, 0]], atol=1e-8)
                detail = notes["承压"]["目标面转换"]["逐姿"]
                self.assertEqual(detail["旋臂"]["缺测点数"], self.rig.count - 2)
                self.assertLess(notes["承压"]["回投峰差mm"], 1e-7)

    def test_surface_guards(self):
        source = surface_example(self.d, self.c, self.b)
        sample = source["补形"][0]["目标面"]["逐姿"]
        pairs = sample["旋臂"]["点对mm"]
        for change in [
            dict(点对mm=pairs[:1]),
            dict(点对mm=pairs * 2),
            dict(点对mm=[[-1, *pairs[0][1:]]]),
            dict(局部到世界=np.eye(4).tolist()),
            dict(点对mm=[[3, 0, 0, 0, 0, 0, 0], pairs[1]]),
        ]:
            invalid = deepcopy(source)
            invalid["补形"][0]["目标面"]["逐姿"]["旋臂"].update(change)
            self.assertRaises(ValueError, apply, self.d, self.c, self.b, invalid)
        _, p, f = unpack(sample["复合"]["目标"])
        for extra in (dict(阶段="蒙皮前"), dict(坐标系="米"), dict(逐姿={})):
            invalid = deepcopy(source)
            invalid["补形"][0]["目标面"].update(extra)
            self.assertRaises(ValueError, apply, self.d, self.c, self.b, invalid)
        raw = dict(self.b, 保护=[3])
        with self.assertRaisesRegex(ValueError, "保护点"):
            apply(self.d, self.c, raw, dict(source, 绑定=stamp(raw)))
        local = surface_example(self.d, self.c, self.b, local=True)
        local["补形"][0]["目标面"]["逐姿"]["复合"]["局部到世界"][0][0] *= 2
        self.assertRaises(ValueError, apply, self.d, self.c, self.b, local)
        sample["复合"]["目标"] = direct(p, [r[1 : 1 + int(r[0])] for r in f[::-1]])
        with self.assertRaisesRegex(ValueError, "面序"):
            apply(self.d, self.c, self.b, source)

    def test_surface_zero_and_missing(self):
        poses = surface_example(self.d, self.c, self.b)["补形"][0]["目标面"]
        point = poses["逐姿"]["旋臂"]["点对mm"][0]
        point[4:] = point[1:4]
        data, _ = surface_targets(self.d, self.rig, "复合", poses)
        self.assertEqual(data["联合目标mm"]["旋臂"][-1], [3, 0, 0, 0])
        poses["逐姿"]["旋臂"]["点对mm"].pop(0)
        with self.assertRaisesRegex(ValueError, "缺测"):
            surface_targets(self.d, self.rig, "复合", poses)

    def test_section_target(self):
        from morpheion_agentkit.forms import deform_sections
        from morpheion_agentkit.loft import build

        mesh, _ = build(dict(截面=[[0, 40, 36], [120, 40, 36]], 环点=32, 分段=48))
        _, q = deform_sections(
            mesh, dict(选点=768, 增量=[[20, 0, 0, 0, 0], [60, 1, -0.5, 0.2, 0.4], [100, 0, 0, 0, 0]])
        )
        doc = dict(部件=[dict(名称="甲", 形体=dict(函数面=direct(mesh["v"], mesh["faces"])))])
        from morpheion_agentkit.pose import sparse

        shift = np.array([0.125, 0, 0])
        ctrl = dict(
            来源=stamp(doc),
            主件="甲",
            转轴={},
            形态={"已有": {"甲": sparse(mesh["v"], mesh["v"] + shift)}},
            复测=[dict(名称="基面", 形态={"已有": 1})],
        )
        raw = dict(
            self.b,
            来源=stamp(doc),
            随骨={},
            保护=[0],
            试姿=[dict(名称="复合", 动作="基面", 旋转度={"根": [15, 0, 0]})],
        )
        rig = Binding(doc, ctrl, raw)
        expected = rig.deform(q + shift, rig.poses[1][2])
        goal = dict(
            阶段="蒙皮后", 坐标系="世界mm", 逐姿={"复合": dict(目标=direct(expected, mesh["faces"]))}
        )
        spec = proposal(doc, ctrl, raw)
        spec["补形"] = [dict(名称="截面", 姿势="复合", 限移mm=2, 目标面=goal)]
        program, bound, notes = apply(doc, ctrl, raw, spec)
        result = Binding(doc, program, bound)
        _, name, rot, _ = result.poses[1]
        actual = result.deform(result.positions(mesh["v"], name), rot)
        np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-6)
        self.assertGreater(notes["截面"]["点数"], 100)

    def test_replay_request(self):
        from rig_cli import run

        raw, spec = automatic_example(self.d, self.c, self.b)
        for request, gap in (
            (["承压", "支架", "Y"], None),
            (["承压", "支架", "Q"], 4),
            (["承压", "未知", "Y"], 4),
            (["缺少", "支架", "Y"], 4),
        ):
            with self.assertRaises(ValueError):
                run(self.d, self.c, raw, export=True, corrections=spec, gap=gap, audit=request)
        with self.assertRaises(ValueError):
            run(
                self.d,
                self.c,
                self.b,
                export=True,
                corrections=self.spec,
                gap=4,
                audit=["承压", "支架", "Y"],
            )

    def test_rotation(self):
        for x, y, z in [
            (0.0, 0.0, 0.0),
            (34.0, 90.0, 43.0),
            (19.0, -90.0, 14.0),
            (-59.0, 47.0, -135.0),
            (179.0, 3.0, 179.0),
            (32.0, -97.0, 0.0),
        ]:
            a = [x, y, z]
            r = matrices(a)
            np.testing.assert_allclose(rotation(quaternion(a)), r, atol=1.0e-12)
            np.testing.assert_allclose(matrices(angles(r)), r, atol=1.0e-12)
            np.testing.assert_allclose(mirrored(mirrored(r)), r, atol=1.0e-12)
        self.assertRaises(ValueError, angles, np.diag([1, 1, -1]))
        self.assertRaises(ValueError, axis, [0.0, 0.0, 0.0], 1.0)

    def test_shortest(self):
        src = [0.0, 0.0, 170.0]
        dst = [0.0, 0.0, -170.0]
        target = matrices([0.0, 0.0, 180.0])
        np.testing.assert_allclose(between(src, dst, 0.5), target, atol=1.0e-12)
        raw = dict(
            self.b, 试姿=[dict(名称="一", 旋转度={"支架": src}), dict(名称="二", 旋转度={"支架": dst})]
        )
        program, replay = interpolate(self.d, self.c, raw, 2)
        r = Binding(self.d, program, replay)
        np.testing.assert_allclose(matrices(r.poses[3][2]["支架"]), target, atol=1.0e-11)
        self.assertRaises(ValueError, interpolate, self.d, self.c, raw, 25)

    def test_neutral_pause(self):
        raw = dict(self.b, 试姿=[dict(名称=str(t), 旋转度={"支架": [0.0, 0.0, t]}) for t in (-36, 36)])
        ctrl, replay = interpolate(self.d, self.c, raw, 2)
        self.assertEqual(len(replay["试姿"]), 4)
        self.assertTrue(replay["试姿"][2]["回位"])
        replay["试姿"][2]["旋转度"] = {"支架": [0.0, 3.0, 0.0]}
        self.assertRaises(ValueError, Binding, self.d, ctrl, replay)

    def test_endpoints(self):
        ref = self.rig
        for i in (1, 7, 13, 19):
            values, turn, bones = at(ref, i, 6)
            name, key, actual, _ = ref.poses[((i - 1) // 6) % 3]
            for k in ref.keys:
                np.testing.assert_allclose(
                    bones.get(k, np.eye(3)), matrices(actual.get(k, [0.0, 0.0, 0.0])), atol=1.0e-10
                )
            self.assertEqual(values.get("伸展", 0.0), ref.cases[key][0].get("伸展", 0.0))
        self.assertRaises(ValueError, at, ref, 20, 6)
        self.assertRaises(ValueError, at, ref, 3.5, 6)

    def test_layers(self):
        b = Layers(self.d, "甲")
        b.bone("根", [0, 0, 0], [0, 0, 1])
        b.bone("次", [0, 0, 1], [0, 0, 2], "根")
        b.bone("支架", [0, 0, 2], [1, 0, 3], "根")
        b.paint([0, 1], {"次": 0.75})
        b.paint([0, 2], {"支架": 0.5})
        rig = Binding(self.d, self.c, b.result(self.b["试姿"], bits=12))
        np.testing.assert_array_equal(rig.w[:3], [[0.125, 0.375, 0.5], [0.25, 0.75, 0.0], [0.5, 0.0, 0.5]])
        self.assertRaises(ValueError, b.paint, [0, 0], {"次": 0.3})
        self.assertRaises(ValueError, b.paint, [1], {"次": 0.9, "根": 0.3})
        self.assertRaises(ValueError, b.paint, [6], {"未知": 0.2})
        self.assertRaises(ValueError, b.result, self.b["试姿"], limit=2)

    def test_follower(self):
        r = self.rig
        values, turn, bones = at(r, 8, 5)
        dst = projected(self.p, *plan(self.d, self.c)[:2], values, turn)
        result = r.assembly(dst, bones)
        t = r.transforms(bones)[1]
        np.testing.assert_allclose(result["乙"], dst["乙"] @ t[:3, :3].T + t[:3, 3])
        np.testing.assert_array_equal(r.assembly(self.p, {})["乙"], self.p["乙"])
        for joined in ({"甲": "根"}, {"丙": "根"}, {"乙": "空"}):
            self.assertRaises(ValueError, Binding, self.d, self.c, dict(self.b, 随骨=joined))

    def test_inverse(self):
        self.b["权重"] = {"支架": [[0, 0.25], [3, 0.64]]}
        before = deepcopy((self.c, self.b))
        rig = Binding(self.d, self.c, self.b)
        ctrl, raw, record = apply(self.d, self.c, self.b, proposal(self.d, self.c, self.b))
        other = Binding(self.d, ctrl, raw)

        def xyz(r, ctrl, i):
            _, key, rot, _ = r.poses[i]
            mesh = projected(self.p, *plan(self.d, ctrl)[:2], *r.cases[key])
            return r.assembly(mesh, rot)

        orig = xyz(rig, self.c, 2)
        final = xyz(other, ctrl, 2)
        target = np.zeros_like(orig["甲"])
        target[[0, 3]] = [[0.06, -0.1, 0.09], [0.0, 0.12, 0.0]]
        np.testing.assert_allclose(final["甲"] - orig["甲"], target, atol=1.0e-7)
        np.testing.assert_array_equal(final["乙"], orig["乙"])
        self.assertLess(record["承压"]["回投峰差mm"], 1.0e-7)
        self.assertEqual(before, (self.c, self.b))

    def test_joint_targets(self):
        from morpheion_agentkit.pose import expansion

        self.b["权重"] = {"支架": [[0, 0.25], [3, 0.64]]}
        spec = joint_proposal(self.d, self.c, self.b)
        before = deepcopy((self.c, self.b, spec))
        ctrl, raw, records = apply(self.d, self.c, self.b, spec)
        rig = Binding(self.d, ctrl, raw)
        ids, delta = expansion(ctrl["形态"]["承压"]["甲"], rig.count)
        row = spec["补形"][0]
        note = records["承压"]
        self.assertLess(note["联合均方根mm"], note["单姿外推均方根mm"])
        self.assertLess(note["回投峰差mm"], row["容差mm"])
        self.assertEqual(before, (self.c, self.b, spec))
        # Independent design matrix from three unit displacements through the forward rig.
        blocks, goals = [], []
        for name, action, rot, _ in rig.poses[1:]:
            gain = rig.cases[action][0]["承压"]
            base = rig.deform(self.p["甲"], rot)
            mat = np.stack([rig.deform(self.p["甲"] + v, rot) - base for v in np.eye(3)], axis=2)
            blocks.append(mat[ids] * gain)
            goal = row["点移mm"] if name == row["姿势"] else row["联合目标mm"][name]
            goals.append(np.array(goal)[:, 1:])
            errors = np.linalg.norm(blocks[-1] @ delta[..., None] - goals[-1][..., None], axis=1)
            self.assertAlmostEqual(note["逐姿"][name]["峰差mm"], errors.max())
        for matrix, expected, actual in zip(np.concatenate(blocks, 1), np.concatenate(goals, 1), delta):
            np.testing.assert_allclose(actual, np.linalg.lstsq(matrix, expected, rcond=None)[0], atol=1e-8)

    def test_joint_guards(self):
        spec = joint_proposal(self.d, self.c, self.b)
        for fields in [
            dict(联合目标mm={}),
            dict(联合目标mm={"复合": []}),
            dict(联合目标mm={"旋臂": [[3, 0, 0, 0]]}),
            dict(容差mm=-1),
            dict(同用={"旋臂": 0}),
            dict(容差mm=1e-9),
        ]:
            row = {**spec["补形"][0], **fields}
            self.assertRaises(ValueError, apply, self.d, self.c, self.b, dict(spec, 补形=[row]))
        self.b["权重"] = {"支架": [[0, 0.5]]}
        self.b["试姿"][0]["旋转度"] = {"支架": [0, 180, 0]}
        with self.assertRaisesRegex(ValueError, "旋臂.*压扁"):
            apply(self.d, self.c, self.b, joint_proposal(self.d, self.c, self.b))

    def test_automatic_curve(self):
        raw, spec = automatic_example(self.d, self.c, dict(self.b, 权重={"支架": [[0, 0.25], [3, 0.64]]}))
        for sign in (1, -1):
            settings = deepcopy(spec)
            for k in settings["补形"][0]["驱动值"]:
                settings["补形"][0]["驱动值"][k] *= sign
            before = deepcopy((raw, settings))
            ctrl, out, notes = apply(self.d, self.c, raw, settings)
            self.assertEqual(before, (raw, settings))
            np.testing.assert_allclose(notes["承压"]["强度区间"], [0, 40 * sign], atol=1e-8)
            levels = {x["名称"]: x["形态"]["承压"] for x in ctrl["复测"] if "承压" in x["形态"]}
            self.assertEqual(raw["试姿"][0], out["试姿"][0])
            np.testing.assert_allclose(
                [levels[x["动作"]] for x in out["试姿"][1:]], [0.15625, 0.5, 0.84375, 1], atol=1e-7
            )

    def test_automatic_with_manual(self):
        raw, spec = automatic_example(self.d, self.c, self.b)
        row = spec["补形"][0]
        del row["驱动值"]
        row["同用"] = {"初": "自动", "末": 0.84375, "中": 0.5, "起": "自动"}
        row["联合目标mm"]["起"] = [[0, 0, 0, 0], [3, 0, 0, 0]]
        _, out, notes = apply(self.d, self.c, raw, spec)
        self.assertAlmostEqual(notes["承压"]["同用"]["初"], 0.15625)
        self.assertEqual(notes["承压"]["同用"]["末"], 0.84375)
        self.assertEqual(notes["承压"]["自动强度"]["起"], 0)
        self.assertNotIn("动作", out["试姿"][0])
        # With inconsistent observations the primary alone is not optimal.
        noisy = joint_proposal(self.d, self.c, self.b)
        noisy["补形"][0].update(同用={"旋臂": "自动"}, 容差mm=0.1)
        _, _, report = apply(self.d, self.c, self.b, noisy)
        self.assertGreater(report["承压"]["迭代"], 1)
        self.assertLess(report["承压"]["联合均方根mm"], report["承压"]["单姿外推均方根mm"])

    def test_automatic_guards(self):
        raw, spec = automatic_example(self.d, self.c, self.b)
        row = spec["补形"][0]
        for change in [
            dict(驱动值=None),
            dict(驱动值={}),
            dict(驱动值=dict(row["驱动值"], 初=True)),
            dict(驱动值=dict(row["驱动值"], 末=10)),
            dict(联合目标mm={"初": row["联合目标mm"]["初"]}),
            dict(驱动值=dict(row["驱动值"], 峰=15)),
            dict(点移mm=[[0, 0, 0, 0], [3, 0, 0, 0]]),
        ]:
            with self.subTest(change=change):
                self.assertRaises(
                    ValueError, apply, self.d, self.c, raw, dict(spec, 补形=[dict(row, **change)])
                )
        del row["驱动值"]
        self.assertRaises(ValueError, apply, self.d, self.c, raw, spec)

    def test_guards(self):
        params = self.spec
        for k in ("来源", "控制", "绑定"):
            self.assertRaises(ValueError, apply, self.d, self.c, self.b, {**params, k: "0" * 64})
        for fields in (
            dict(点移mm=[[0, 0, 0, 0]]),
            dict(限移mm=0.02),
            dict(点移mm=[[9, 1, 0, 0]]),
            dict(作用域=dict(面组=["端面"])),
            dict(同用={"复合": 1.0}),
            dict(名称="伸展"),
            dict(姿势="无"),
        ):
            row = {**params["补形"][0], **fields}
            self.assertRaises(ValueError, apply, self.d, self.c, self.b, dict(params, 补形=[row]))
        self.assertRaises(
            ValueError,
            apply,
            self.d,
            self.c,
            self.b,
            dict(params, 补形=params["补形"] + [dict(params["补形"][0], 名称="二")]),
        )
        self.b["保护"] = [0]
        self.assertRaises(ValueError, apply, self.d, self.c, self.b, proposal(self.d, self.c, self.b))

    def test_singular(self):
        r = Binding(self.d, self.c, dict(self.b, 权重={"支架": [[0, 0.5]]}))
        self.assertRaises(ValueError, solve, r, {"支架": [0, 180, 0]}, [0], [[0.1, 0, 0]], 1.0)
