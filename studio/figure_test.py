"""Input and regression checks against public CLI routes and analytic fixtures."""

import csv
from pathlib import Path
import tempfile
from figure_io import output, read, save, samples
from figure_stats import distribution, fingerprint
from storage import sha
from figure_cli import command


def rejects(fn):
    try:
        fn()
    except (ValueError, KeyError, TypeError):
        return
    raise AssertionError("invalid data accepted")


def files(dest):
    status = read(dest / "STATIC_ACCEPTANCE_STATUS.json")
    assert status["pixel_provenance"] == "FITTED"
    assert {
        p.name: sha(p) for p in dest.iterdir() if p.name != "STATIC_ACCEPTANCE_STATUS.json"
    } == status["文件"]
    assert "<!--DATA-->" not in (dest / "index.html").read_text()


def stats(folder):
    src = folder / "input"
    out = folder / "report"
    command(["全身对标", "--示例", str(src)], False)
    cfg = read(src / "recipe.json")
    cfg["参照"][0]["名称"] = "=一</script><script>window.X=1"
    cfg["参照"][1]["单位"] = "原生"
    save(src / "recipe.json", cfg)
    cmd = ["全身对标", str(src / "recipe.json"), str(out)]
    note, rc = command(cmd, False)
    assert not rc and note["已比"] == 34 and note["样本"] == 4
    d = read(out / "result.json")
    m = d["指标"]
    assert m["头身数"]["组数"] == 2 and m["头身数"]["样本数"] == 3
    assert abs(m["头身数"]["当前"] - 100 / 12) < 1e-7
    a, b = [d["样本"][i]["指标"] for i in (1, 2)]
    assert set(a) == set(b)
    assert max(abs(a[k] - b[k]) for k in a) < 1e-5
    thigh = (18**2 + 1) ** 0.5
    assert (
        abs(m["大腿/小腿"]["当前"] - thigh / 18) < 1e-8
        and abs(m["膝位"]["当前"] - thigh / (18 + thigh)) < 1e-8
    )
    assert len(read(out / "reference.json")["分布"]) == 7
    assert distribution([("a", 1), ("a", 3), ("b", 4)], 2)["中秩百分位"] == 0.25
    assert distribution([("a", 1), ("a", 3), ("b", 4)], 2)["中位"] == 3
    assert "</script><script>window.X" not in (out / "index.html").read_text()
    with (out / "ratios.csv").open(encoding="utf-8-sig") as fp:
        assert next(csv.reader(fp))[-3].startswith("'=")
    rejects(lambda: command(cmd, False))
    files(out)
    old = cfg["参照"][0]
    for patch in [
        dict(名称=cfg["当前"]["名称"]),
        dict(数据摘要="错"),
        dict(锚高=[0, 1, 2]),
        dict(额外=1),
        dict(关节={"a": {}}),
    ]:
        cfg["参照"][0] = dict(old, **patch)
        save(src / "坏.json", cfg)
        rejects(lambda: samples(src / "坏.json"))
    save(
        src / "opening.json",
        dict(
            标点={
                "胸厚": dict(高=80, 状态="开链或分叉", 厚=3, 宽=4, 前=0, 后=3, 围=99),
                "腰窄": dict(高=50, 状态="自交", 厚=3, 宽=4, 前=0, 后=3, 围=99),
            }
        ),
    )
    v = fingerprint((dict(量形="opening.json"), src, dict(名称="试样", 单位="mm")))
    assert "胸围" not in v["尺寸"] and "腰围" not in v["尺寸"]
    assert "头身数" not in v["指标"]
    rejects(lambda: fingerprint((dict(标高=dict(足底=12, 颅顶=10)), src, dict(名称="x"))))
    (src / "坏.json").write_text('{"model_reference": [], "model_reference": []}')
    rejects(lambda: read(src / "坏.json"))

    def fail():
        with output(folder / "失败") as wd:
            save(wd / "partial.json", {})
            raise ValueError("simulated")

    rejects(fail)
    assert not (folder / "失败").exists()
    return dict(
        等比=True,
        同组等权=True,
        异单位=True,
        断环无围=True,
        拒绝重复=True,
        拒绝错源=True,
        禁止覆盖=True,
        失败不留半成品=True,
        已比=note["已比"],
    )


def landmark_tests():
    from figure_curves import chord, cut_limb
    from scan_cli import sample
    import numpy as np

    # Nonuniform stations and a tilted baseline. Width and thickness peak separately.
    grid = np.array([0, 0.1, 0.18, 0.4, 0.5, 0.9])
    a = np.array([-5, 5, -3, 3]) + grid[:, None] * [10, 10, -5, -5]
    a[2, :2] += [-2, 1]
    a[3, 3] += 4
    row = dict(轮廓=a.tolist(), 断开=[1, 5])
    span = [0.1, 0.5]
    h = chord(row, grid, span)
    assert h["弦高"] == [2, 1, 0, 4] and h["弦峰站"] == [2, 2, None, 3]
    assert h["宽厚峰站"] == [2, 3] and h["宽厚峰"] == [13, 10]
    assert chord(row, grid, [0.1, 0.18]) == dict(缺测="弦段内无中间站")
    row["断开"] = [4]
    assert chord(row, grid, span) == dict(缺测="弦段内跳变")
    row["轮廓"][2] = "开环"
    assert chord(row, grid, span) == dict(缺测="弦段内缺站")

    v, f = sample()
    # Rotate the entire arm and mirror it without reversing the palm labels.
    p, q = np.array([0, 0, 90]), np.array([0, 0, 20])
    hand = dict(食指根=[-4, 0, 10], 中指根=[0, 0, 10], 小指根=[4, 0, 10])
    for side, sign in zip("左右", [1, -1]):
        rot = np.array([[0, sign, 0], [-1, 0, 0], [0, 0, 1]])
        fingers = {name: x @ rot for name, x in hand.items()}
        r, err = cut_limb(v @ rot, f, p, q, side, [1], None, palm=fingers)
        assert not err and r["掌轴夹角度"] == 0
        assert np.allclose(r["轮廓"][0], [-20, 20, -15, 17])
        assert np.allclose(r["小指向"], rot[0]) and np.allclose(r["掌心向"], rot[1])
    for bad in [
        {},
        dict(hand, 中指根=q),
        dict(hand, 中指根=[10, 0, 20]),
        dict(hand, 中指根=[0, 10, 20]),
    ]:
        assert cut_limb(v, f, p, q, "左", [1], None, palm=bad)[0] is None


def foot_tests(folder):
    """Asymmetric bellows on a flat plate, then a rigid tilt. No character input."""
    import numpy as np
    from figure.foot import sample, strip
    from figure.query import run

    # The bottom is horizontal at the ends. Only the inner half arches.
    v, f = [], []
    for i in range(51):
        u = i / 50
        arch = max(0, 1 - abs(u - 0.54) / 0.16)
        width = np.interp(u, [0, 0.32, 0.54, 0.80, 1], [70, 70, 44, 54, 54])
        high = 30 + 170 * np.clip((u - 0.72) / 0.1, 0, 1)
        for x in np.linspace(-0.5, 0.5, 11):
            v.append([x * width, 200 * u, 10 * arch * max(0, -2 * x)])
        v.extend([[width / 2, 200 * u, high], [-width / 2, 200 * u, high]])
        for k in range(13):
            a, b = 13 * i + k, 13 * i + (k + 1) % 13
            if i:
                f.extend([[a - 13, b - 13, b], [a - 13, b, a]])
    for end in (0, 50):
        c = len(v)
        v.append([0, 4 * end, 14])
        for k in range(13):
            a, b = 13 * end + k, 13 * end + (k + 1) % 13
            f.append([b, a, c] if not end else [a, b, c])
    v, f = np.array(v), np.array(f)
    angle = np.deg2rad(24.0)
    c, s = np.cos(angle), np.sin(angle)
    tilted = v @ np.array([[1, 0, 0], [0, c, s], [0, -s, c]])
    cfg = dict(side="left", tibia_mm=465)

    def readout(v, f, spec=cfg):
        return sample(spec, [(1, v, f)])["frames"][0]

    orig = readout(v, f)
    assert orig["inner_height_mm"] > 4 and orig["outer_height_mm"] == 0
    assert orig["inner_peak_u"] == 0.54 and orig["pitch_deg"] == 0
    right = readout(
        v * [-2, 2, 2] + [60, 21, 12], f[:, ::-1], dict(side="right", tibia_mm=930, ground_mm=12)
    )
    assert (
        right["inner_height_mm"] == 2 * orig["inner_height_mm"]
        and right["waist_ratio"] == orig["waist_ratio"]
    )
    spec, track = folder / "foot.json", folder / "foot.npz"
    args = ["foot", "--section", str(spec), "--mesh", str(track)]
    save(spec, dict(cfg, pitch_deg=24))
    np.savez(track, v=[v, v + [3, 0, 0], tilted, v], f=f, t=[1, 1.5, 2, 3])
    r = run(args)
    assert r["measured_frames"] == [2] and r["support_count"] > 0
    rest, slid, raised, back = r["frames"]
    assert np.isclose(slid["support_drift_mm"], 3) and slid["shin_translation_residual_mm"] == 0
    assert raised["pitch_deg"] == 24 and raised["length_mm"] == orig["length_mm"]
    assert raised["fold_gain_deg"] < 1e-4 and back["support_drift_mm"] == 0
    assert "waist_ratio" not in rest and "reach_mm" not in slid
    assert readout(v + [0, 0, 1], f)["support_drift_mm"] is None
    assert readout(v + [0, 0, 1], f)["floor_gap_mm"] == 1
    save(spec, dict(cfg, pitch_deg=53))
    assert run(args)["measured_frames"] == []
    peaks = run([*args, "--summary"])
    assert peaks["measured"] == 0 and peaks["peaks"]["reach_mm"] is None
    assert np.allclose(peaks["peaks"]["pitch_deg"], [2, 24])
    rejects(lambda: readout(v, f[1:]))
    rejects(lambda: readout(np.vstack((v, v)), np.vstack((f, f + len(v)))))
    rejects(lambda: sample(cfg, [(1, v, f), (2, v, f[::-1])]))
    rejects(lambda: sample(cfg, [(1, v, f), (1, v, f)]))
    rejects(lambda: readout(v, f, dict(cfg, support_ids=[-1])))
    rejects(lambda: readout(v, f, dict(cfg, tibia_mm=False)))
    rejects(lambda: readout(v, f, dict(cfg, side="auto")))
    rejects(lambda: readout(v, f, dict(cfg, heel_start_u=1.5)))
    # A vertical back wall has no isolated heel peak. Preserve the other measurements.
    opts = dict(cfg, curves=True)
    assert "heel_arc_mm" not in orig
    save(spec, dict(opts, pitch_deg=0))
    report = run(args)
    flat, _, missing, _ = report["frames"]
    assert "curves_200mm" not in missing and flat["heel_arc_mm"] is None
    assert flat["midfoot_depth_mm"] == 30 and flat["medial_drop_mm"] == 5
    assert run([*args, "--summary"])["peaks"]["heel_arc_mm"] is None
    np.savez(track, v=[v, v + [0, 0, 35], v - [0, 0, 0.074]], f=f, t=[1, 2, 2.5])
    floor = run([*args, "--summary"])["peaks"]
    assert floor["floor_gap_mm"] == [2, 35] and np.allclose(floor["min_floor_gap_mm"], [2.5, -0.074])
    ids = report["patch_ids"]
    assert readout(v, f, dict(opts, patch_ids=ids)) == flat
    for pair in (None, {}, dict(ids, heel=ids["front"]), dict(ids, front=[True]), dict(ids, heel=[len(v)])):
        rejects(lambda pair=pair: readout(v, f, dict(opts, patch_ids=pair)))
    rejects(lambda: readout(v, f, dict(cfg, curves=1)))
    # Move the centre of the cap back by 5 mm. Now a real local peak exists.
    bulb = v.copy()
    bulb[-1, 1] += 5
    custom = readout(bulb, f, opts)
    mirror = readout(
        bulb * [-2, 2, 2] + [4, 6, 12],
        f[:, ::-1],
        dict(side="right", tibia_mm=930, ground_mm=12, curves=True),
    )
    assert 12 < custom["heel_arc_mm"] < 22 and custom["rear_setback_mm"] > 0
    for key in ("heel_arc_mm", "rear_setback_mm", "medial_drop_mm", "midfoot_depth_mm"):
        assert np.isclose(2 * custom[key], mirror[key])
    # A sudden dorsal jump must not be counted as an extra-thick foot.
    step = v.copy()
    step[(step[:, 1] > 80) & (step[:, 2] >= 30), 2] += 60
    assert readout(step, f, opts)["midfoot_depth_mm"] is None

    # The second skin crosses every station, so no inter-station jump
    # can reveal it. Use the same low ring as the independent control.
    stations = [41.5, 74, 90, 108]
    low = strip(v, f, stations)
    both = np.vstack((v, v + [0, 0, 115]))
    faces = np.vstack((f, f + len(v)))
    notes = []
    assert np.allclose(strip(both, faces, stations, notes), low)
    assert len(notes) == len(stations)
    assert all(r["sole_closed"] and r["excluded_components"] == 1 for r in notes)
    # A second toe in the sole band must still affect the measured width.
    toes = strip(np.vstack((v, v + [80, 0, 4])), faces, stations)
    assert np.allclose(toes[:, 3] - low[:, 3], 80) and np.allclose(toes[:, 1] - low[:, 1], 4)
    # Cutting away a lower side must not silently select a closed upper ring.
    torn = f[~np.isin(f, np.arange(0, 51 * 13, 13)).any(1)]
    assert np.isnan(strip(both, np.vstack((torn, f + len(v))), stations)[:, 1]).all()


def curves(folder):
    from figure_curves import cut_limb, mask_caps
    from morpheion_core.body_scan import arm_join, component
    import numpy as np

    landmark_tests()
    foot_tests(folder)
    src, out = folder / "input", folder / "result"
    command(["曲线对标", "--示例", str(src)], False)
    cfg = read(src / "recipe.json")
    # Offset and scale to verify both registrations in the current unit.
    row = cfg["参照"][0]
    offset = np.array([103.0, 27.0, 19.7])
    with np.load(src / row["数据"]) as data:
        v, f = data["v"] + offset, data["f"]
    np.savez(src / "move.npz", v=v, f=f)
    row.update(
        数据="move.npz",
        数据摘要=sha(src / "move.npz"),
        中线=float(offset[0]),
        锚高=(np.array(row["锚高"]) + offset[2]).tolist(),
    )
    for joints in row["关节"].values():
        for key, vec in joints.items():
            joints[key] = (vec + offset).tolist()
    cfg["参照"][1]["仅单看"] = True
    save(src / "recipe.json", cfg)
    cmd = ["曲线对标", str(src / "recipe.json"), str(out)]
    r, code = command(cmd, True)
    assert not code and len(r["剖面"]) == 10
    files(out)
    a = {}
    for b in r["剖面"]:
        cur, other, third = b["读数"]
        assert cur["有效"] == other["有效"] == 61
        assert np.allclose(cur["轮廓"], other["轮廓"], atol=2e-5)
        assert np.allclose(other["轮廓"], b["分组中位"], atol=1e-6)
        assert set(b["组数"]) == {1}
        a[b["部位"]] = cur["轮廓"]
    for k in ("大腿", "小腿", "上臂", "前臂"):
        assert np.allclose(a["左" + k], a["右" + k])
    assert r["剖面"][1]["读数"][2]["截面跨度"] != r["剖面"][0]["读数"][2]["截面跨度"]
    # A ray outside a concave ring must not be mistaken for an enclosed bone.
    path = np.array(
        [[-2, -2], [2, -2], [2, 2], [1, 2], [1, -1], [-1, -1], [-1, 2], [-2, 2], [-2, -2]]
    )
    assert component(np.stack((path[:-1], path[1:]), 1), 0, center_y=0)["状态"] == "骨轴出环"
    border = arm_join([dict(高=10, 宽=23), dict(高=10.5, 宽=47)], 32)
    assert (
        border["末站"] == 10
        and arm_join([dict(高=10, 宽=23), dict(高=10.5, 宽=25)], 32) is None
    )
    assert cut_limb(v, f, [0, 0, 0], [0, 1, 0], "右", [0], 0)[0] is None
    assert mask_caps([[-5, 5, -5, 5], [-2, 2, -2, 2], "缺测", "缺测"])[1] == "疑似截面封口"
    row.update(仅单看=True)
    cfg.update(部位=["前臂"], 侧别=["左"])
    save(src / "recipe.json", cfg)
    single, _ = command([*cmd[:-1], str(folder / "单边")], True)
    assert len(single["剖面"]) == 1 and not any(single["剖面"][0]["分组中位"])
    assert single["剖面"][0]["可比站对"] == 122
    for patch in [
        dict(站数=1),
        dict(侧别=["上"]),
        dict(部位=["脊柱"]),
        dict(掌面配准=True),
        dict(弦段={"小腿": [0.1, 0.5]}),
        dict(弦段={"前臂": [0.5, 0.1]}),
        dict(距远端={"前臂": [20]}),
        dict(距远端={"前臂": [False]}),
    ]:
        save(src / "recipe.json", dict(cfg, **patch))
        rejects(lambda: command([*cmd[:-1], str(folder / "失败")], False))
    for item, scale in [(cfg["当前"], 1), (row, 0.7)]:
        j = item["关节"]["左"]
        for k, x in zip(("食指根", "中指根", "小指根"), (-1, 0, 1)):
            j[k] = (j["腕"] + np.array([x, 0, -3]) * scale).tolist()
    cfg.update(掌面配准=True, 距远端={"前臂": [-3, 0, 3]}, 弦段={"前臂": [0.11, 0.53]})
    save(src / "recipe.json", cfg)
    run, _ = command([*cmd[:-1], str(folder / "palm")], True)
    b = run["剖面"][0]
    cur, other, third = b["读数"]
    assert b["配准"] == "掌面等比" and third["缺站"] == {"缺少掌面指根": len(b["站位"])}
    assert np.allclose((np.array(b["站位"])[b["距远端"]] - 1) * 44, [-3, 0, 3])
    assert np.allclose(cur["轮廓"], other["轮廓"], atol=2e-5)
    assert np.allclose(cur["弦段"]["弦高"], other["弦段"]["弦高"], atol=2e-5)
    return dict(
        足底与提踵=True,
        掌面配准=True,
        远端加站=True,
        弦高与断站=True,
        等比平移=True,
        镜像对齐=True,
        仅单看=True,
        两种躯干对齐=True,
        拒绝轴外环=True,
        接臂拦截=True,
        封口截断=True,
        剖面=len(r["剖面"]),
    )


def verify(name):
    from planning import plan

    topic = {"全身对标": "身材比例", "曲线对标": "胸腰臀", "局部保护": "邻区保护"}[name]
    assert all(plan(q)["复查入口"] == name + "复验" for q in (topic, name))
    with tempfile.TemporaryDirectory() as t:
        if name == "局部保护":
            from local_test import verify as local_test

            return local_test(Path(t))
        fn = {"全身对标": stats, "曲线对标": curves}[name]
        return fn(Path(t))
