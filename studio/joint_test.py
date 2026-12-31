"""关节剖面的独立试片。两张内褶片交叉，外缘设一处凸起和一处凹处。"""

from pathlib import Path
from morpheion_core import json_io as json
import tempfile
from xml.etree import ElementTree
import numpy as np

from morpheion_core.core import check
from morpheion_core.sections import profile_span
from storage import canonical
from joint_sections import run, load, validate, axes, curvature, measure, peaks, matched


def span_tests():
    """Same area on every station can hide a zigzag. Use actual section hits."""
    x = np.array([-4., -2., 1., 5.])
    q = np.array([0., 2., -1., 3.])

    def read(a, b):
        points = np.column_stack([x, a])
        opposite = np.column_stack([x, b])
        segments = np.stack((np.vstack([points[:-1], opposite[:-1]]),
                             np.vstack([points[1:], opposite[1:]])), 1)
        return measure(segments, [], {"站位mm": x.tolist(), "半径mm": 20}, 0)["沿段"]

    bend = read(6 + q, -6 + q)
    swell = read(6 + q, -6 - q)
    check(bend["厚度"]["起伏mm"] == 0 and bend["中线"]["起伏mm"] == 4
          and bend["中线"]["反弯段mm"] == [-2., 1.]
          and np.isclose(bend["中线"]["反弯度"], 90), "等厚反弯定位错误")
    check(swell["中线"]["起伏mm"] == 0 and swell["厚度"]["起伏mm"] == 8, "误把增厚判成中线偏移")
    arc = read(6 + x*x/10., -6 + x*x/10.)
    check(arc["上"]["切线摆幅度"] > 45 and arc["上"]["反弯段mm"] is None, "单向弧线出现反弯")
    line = read(6 + x*.25, -6 + x*.25)
    check(line["中线"]["切线摆幅度"] == line["中线"]["整段弦偏mm"] == 0., "斜直线误报")
    few = profile_span([-2, 1, 5], [2, 4, 2])
    check(few["反弯度"] is None and few["整段弦偏mm"] == 2, "三站无法区分反弯与单向弧线")
    missing = dict.fromkeys(bend)
    rows = [dict(样本=[dict(各刀=[dict(沿段=a), dict(沿段=b)])])
            for a, b in [(line, missing), (swell, bend)]]
    summary = peaks(rows, 0)
    check(summary["中线"] == dict(有效=3, 总计=4, 峰值=dict(姿势序=1, 刀序=1, 反弯度=90.))
          and summary["厚度"]["峰值"]["刀序"] == 0, "跨姿或跨刀反弯峰值错误")
    return bend["中线"]


def movement_test():
    # The peak alone is identical in both traces, but the reversal moved one segment.
    stations = [-3., -1., 1., 3., 5.]
    def cut(values):
        if not values:
            return {"沿段": dict.fromkeys(("上", "下", "中线", "厚度"))}
        x, y = np.array(stations), np.array(values)
        c = np.column_stack([x, y + 8])
        d = np.column_stack([x, y - 8])
        seg = np.stack((np.vstack([c[:-1], d[:-1]]), np.vstack([c[1:], d[1:]])), 1)
        return measure(seg, [], {"站位mm": stations, "半径mm": 24}, 0, segments=True)

    before, after = [0, 0, 2, 2, 2], [0, 0, 0, 2, 2]
    rows = [dict(样本=[dict(各刀=[cut(a), cut(b)]) for a, b in
                       ((before, before), (after, None), (None, None))])]
    sources = [dict(反弯汇总=peaks(rows, j)) for j in range(3)]
    matched(rows, sources, stations)
    change = sources[1]["反弯汇总"]["中线"]["同段对照"][0]
    check(change["可比"] == change["新增缺测"] == 1 and change["首处缺测"]["刀序"] == 1
          and change["最大增加"]["区间mm"] == [1., 3.] and change["最大增加"]["差度"] == 45.
          and change["最大减少"]["差度"] == -45., "同峰移位、缺测或方向错误")
    other = sources[0]["反弯汇总"]["中线"]["同段对照"][1]
    check(other["恢复"] == 1 and other["最大增加"]["区间mm"] == [-1., 1.], "交换基准未换向")
    no_data = sources[2]["反弯汇总"]["下"]["同段对照"][0]
    check(no_data["可比"] == 0 and no_data["最大减少"] is None, "失测误报改善")
    check(sources[1]["反弯汇总"]["厚度"]["同段对照"][0]["最大增加"] is None, "等厚变化误报")
    check("逐段反弯度" not in canonical(rows), "临时逐段数组不应写出")
    return change


def sample(folder):
    check(not folder.exists(), "示例目录须为空缺路径")
    folder.mkdir(parents=True)
    v, f = [], []
    for pts in [
        [(-26, 3), (26, 15)],
        [(-26, 15), (26, 3)],
        [(-27, -18), (-10, -24), (0, -18), (10, -15), (27, -19)],
    ]:
        first = len(v)
        for x, y in pts:
            v.extend([[x, y, -12], [x, y, 18]])
            a = len(v) - 4
            if a >= first:
                f.extend([[a, a + 1, a + 2], [a + 1, a + 3, a + 2]])
    p = np.array(v, dtype=float)
    j = np.array([[-80, 60, 0], [0, 0, 0], [80, 60, 0]], float)
    rot = np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]], float)
    v = np.stack([p, p @ rot + [12, 27, 80]])
    chain = np.stack([j, j @ rot + [12, 27, 80]])
    np.savez(folder / "fold.npz", v=v, j=chain, f=f)
    # 第二组额外补一个无关三角面，改变拓扑和比例。
    distant = np.array([[200, 200, 100], [220, 200, 100], [200, 220, 100]], float)
    alt = np.concatenate([v, np.stack([distant, distant @ rot + [12, 27, 80]])], axis=1)
    tri = np.array(f + [[len(p), len(p) + 1, len(p) + 2]])
    np.savez(folder / "variant.npz", v=alt * 2, j=chain * 2, f=np.stack([tri, tri[::-1]]))
    cfg = dict(
        名称="折片测量",
        取向="屈曲",
        姿势=["原位", "整体转动"],
        半径mm=49,
        偏移mm=[-7, 0, 9],
        首段归一mm=100,
        站位mm=[-35, -20, -10, 0, 10, 20, 35],
        内褶框mm=[-10, 10, 0, 19],
        样本=[dict(名="折片", 数据="fold.npz"), dict(名="两倍尺寸", 数据="variant.npz")],
    )
    file = folder / "recipe.json"
    file.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n")
    return file


def verify():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        recipe = sample(root / "input")
        out = root / "result"
        result = run(recipe, out)
        check([s["倍率"] for s in result["来源"]] == [1, 0.5], "首段倍率错误")
        check(result["来源"][0]["反弯汇总"]["中线"]["峰值"] is None, "缺测不应报告峰值")
        for row in result["逐姿"]:
            ElementTree.parse(out / row["图"])
            for i, person in enumerate(row["样本"]):
                for sec in person["各刀"]:
                    check(
                        sec["框内"] == 1
                        and sec["框外"] == 0
                        and np.allclose(sec["交点mm"], [[0, 9]]),
                        "内褶交点错误",
                    )
                    bottom = sec["下"]
                    y = bottom["距离mm"]
                    check(
                        y[0] is y[-1] is None
                        and bottom["缺测"] == 2
                        and np.allclose(y[2:5], [24, 18, 15]),
                        "外缘缺测或读数错误",
                    )
                    top = sec["上"]
                    check(all(x is None for x in sec["沿段"].values()), "沿段趋势跨过缺测或多层")
                    check(
                        len(top["多层"]) == 4
                        and top["单层mm"][2] is None
                        and np.isclose(top["单层mm"][3], 9)
                        and top["相邻三站"] == [],
                        "同点误计多层或跨越歧义站位",
                    )
                    if i:
                        check(top["相对首列mm"][2] is None, "多层读数不能当作单层差")
                    tri = bottom["相邻三站"]
                    check(
                        len(tri) == 3 and tri[0]["弦偏mm"] > 3 and tri[-1]["弦偏mm"] < -2,
                        "凸凹符号或断站错误",
                    )
                    if i:
                        dif = bottom["相对首列mm"]
                        check(
                            dif[0] is dif[-1] is None and np.allclose(dif[1:-1], 0),
                            "刚体、比例或缺测差值错误",
                        )
        page = (out / "index.html").read_text()
        record = json.loads(page.split('id="source">', 1)[1].split("</script>", 1)[0])
        check(
            record["逐姿"] == result["逐姿"]
            and len(record["各线"]) == 2
            and str(root) not in page,
            "离线浏览页数据不符",
        )
        cfg = json.loads(recipe.read_text())
        cfg.update(
            取向="固定", 横向=[1, 0, 0], 纵向=[0, 1, 0], 内褶框mm=[1, 10, 1, 19], 偏移mm=[0, 21]
        )
        alt = recipe.with_name("fixed.json")
        alt.write_text(canonical(cfg))
        original = run(alt, root / "fixed")["逐姿"][0]
        check1, check2 = original["样本"][0]["各刀"]
        check(
            check1["框外"] == 1 and check2["线段数"] == 0 and check2["下"]["缺测"] == 7,
            "空刀或框外统计错误",
        )
        check(curvature([0, 10, 25], [3, 5, 8])[0]["弦偏mm"] == 0, "不等距站位错误")
        invalid = []

        def reject(name, func):
            try:
                func()
            except (ValueError, TypeError):
                invalid.append(name)
            else:
                raise ValueError("未拒绝" + name)

        fan = alt.with_name("angular.json")
        fan.write_text(canonical(dict(cfg, 横轴转角度=[0, 30, -90])))
        turns = run(fan, root / "angles")["逐姿"]
        check(len(turns) == 6 and [r["输入姿势序"] for r in turns] == [0, 0, 0, 1, 1, 1],
              "复切改变姿势顺序")
        axes0, axes1, axes2 = [np.asarray(row["样本"][0]["法横纵轴"]) for row in turns[:3]]
        check(np.allclose(axes0[1], axes1[1]) and np.allclose(axes0[0], -axes2[2])
              and np.isclose(axes1[2] @ axes0[0], .5) and turns[0]["样本"] == original["样本"],
              "横轴复切方向或原刀错误")
        reject("重复横轴角", lambda: validate(dict(cfg, 横轴转角度=[1, 1])))
        reject("横轴角越界", lambda: validate(dict(cfg, 横轴转角度=[181])))
        reject("平行轴", lambda: validate(dict(cfg, 纵向=cfg["横向"])))
        reject("重复站位", lambda: validate(dict(cfg, 站位mm=[0, 0])))
        reject(
            "缺少弯折",
            lambda: axes({"取向": "屈曲"}, np.array([[-1, 0, 0], [0, 0, 0], [1, 0, 0]])),
        )
        reject("覆盖目录", lambda: run(recipe, out))
        v, f, j = load(recipe.parent / "fold.npz", 2)
        data = root / "坏点.npz"
        np.savez(data, v=v, f=-1 - f, j=j)
        reject("负索引", lambda: load(data, 2))
        v[0, 0, 0] = np.nan
        np.savez(data, v=v, f=f, j=j)
        reject("非有限点位", lambda: load(data, 2))
        from joint_capture import capture, launch

        launch(["--试件", recipe.parent / "fold.npz", root / "fold.blend"])
        spec = root / "path.json"
        spec.write_text(
            canonical(
                dict(
                    装配="fold.blend",
                    网格="折片",
                    骨架="折轴",
                    骨链=["起", "折", "末"],
                    时刻=[1, 2.5, 4],
                    跟随骨="折",
                    点组=["全部"],
                )
            )
        )
        result = capture(spec, root / "提取")
        p, faces, chain = load(root / "提取/track.npz", 3)
        a, b, c = load(recipe.parent / "fold.npz", 2)
        check(
            np.isclose(result["毫米倍率"], 10)
            and np.array_equal(faces[1], b[0])
            and np.allclose(p, a[0], atol=1.0e-4)
            and np.allclose(chain, c[0], atol=1.0e-4),
            "装配跟随、单位或中间帧错误",
        )
        cfg = dict(
            名称="时刻核对",
            姿势=["一", "二", "三"],
            取向="屈曲",
            半径mm=49,
            偏移mm=[0],
            站位mm=[-10, 0, 10],
            样本=[dict(名="轴<一>", 数据="提取/track.npz", 时刻=[1, 2.5, 4])],
        )
        cfgfile = root / "时刻.json"
        cfgfile.write_text(canonical(cfg))
        recorded = run(cfgfile, root / "三姿势")
        check(
            recorded["来源"][0]["时刻"] == [1, 2.5, 4]
            and "轴<一>" not in (root / "三姿势" / "index.html").read_text(),
            "时刻或转义错误",
        )
        cfg["样本"][0]["时刻"] = [1, 4, 2.5]
        cfgfile.write_text(canonical(cfg))
        reject("时刻错序", lambda: run(cfgfile, root / "错序"))
        check(not (root / "错序").exists(), "失败后留下输出")
        return dict(
            通过=True,
            等厚反弯=span_tests(),
            同峰移位=movement_test(),
            复测="折片、异拓扑、两倍缩放、横轴多角复切、转动、变动面序、内褶、框外、凸凹、断站、多层、空刀、SVG、审阅页、装配取轨、跟随、场景比例、半帧",
            拒绝=invalid,
        )
