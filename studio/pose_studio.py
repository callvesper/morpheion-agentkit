"""Build, sample and read back a multi-object control model in a disposable scene."""

import hashlib
import numpy as np
from morpheion_agentkit.pose import plan, projected
from morpheion_agentkit.core import check
from morpheion_agentkit.routes import number
from morpheion_agentkit.live import Frame, tree, array
from morpheion_agentkit.actuator import apply, install, reset
from morpheion_agentkit.cage import grouped_hits
from loft_payload import restore
from loft_studio import separate, snapshot, evaluate, save_study


def exercise(c, scene, doc, program, expected, settings, *, observe=None, rest=None):
    centers, edits, cases = settings
    master = program["主件"]
    roles = {o["部件"]: o for o in scene.objects if o.get("部件")}
    check(len(roles) == len(expected) and set(roles) == set(expected), "动作样件部件变化")
    groups = {k["名称"]: k.get("面组", []) for k in doc["部件"]}
    results = []
    if rest is None:
        rest = {}
    first = not rest
    check(
        (first and cases[0][0] == "静止") or (not first and set(rest) == set(roles)),
        "分批动作缺少静止基准",
    )
    try:
        for title, weights, rotation in cases:
            apply(c, roles, master, edits, centers, weights, rotation)
            target = projected(expected, centers, edits, weights, rotation)
            frame = Frame(c)
            detail = dict(
                名称=title, 求值峰差mm=0, 静区峰移mm=0, 静区点=0, 自交={}, 交叉=[], 移动点={}, 求值摘要={}
            )
            region = {}
            trees = {}
            boxes = {}
            for name, obj in roles.items():
                data = frame.surface(obj.name)
                p, f = data["v"], data["f"]
                if first and not results:
                    rest[name] = p.copy()
                if not any(rotation.get(name, ())):
                    fixed = np.ones(len(p), dtype=bool)
                    for action, weight in weights.items():
                        if weight and name in edits[action]:
                            fixed[edits[action][name][0]] = False
                    stay = float(np.linalg.norm((p - rest[name])[fixed], axis=1).max(initial=0))
                    if stay >= 0.001:
                        check(observe is not None, f"{title} 的 {name} 静区偏移 {stay:.6f} mm")
                        from morpheion_agentkit.pose_brush import drift

                        detail.setdefault("静区超差", {})[name] = drift(p - rest[name], fixed, 0.001)
                    detail["静区峰移mm"] = max(detail["静区峰移mm"], round(stay, 8))
                    detail["静区点"] += int(fixed.sum())
                err = np.linalg.norm(p - target[name], axis=1)
                maxerr = float(err.max())
                check(
                    np.isfinite(maxerr) and (maxerr < 0.001 or observe is not None),
                    f"{title} 的 {name} 控制求值超差 {maxerr:.6f} mm",
                )
                if maxerr >= 0.001:
                    from morpheion_agentkit.pose_brush import drift

                    detail.setdefault("求值超差", {})[name] = drift(
                        p - target[name], np.ones(len(p), bool), 0.001
                    )
                detail["求值峰差mm"] = max(detail["求值峰差mm"], round(maxerr, 8))
                detail["移动点"][name] = int(
                    np.count_nonzero(np.linalg.norm(p - expected[name], axis=1) > 0.001)
                )
                sig = hashlib.sha256(np.ascontiguousarray(p))
                sig.update(np.ascontiguousarray(f))
                detail["求值摘要"][name] = sig.hexdigest()
                b = tree(data)
                pairs = [(a, z) for a, z in b.overlap(b) if a < z and not set(f[a]).intersection(f[z])]
                if pairs:
                    detail["自交"][name] = len(pairs)
                    if groups[name]:
                        owner = array(
                            frame.evaluated(obj.name).data.loop_triangles, "polygon_index", 1, "i"
                        ).ravel()
                        region[name] = grouped_hits(p, f, owner, pairs, groups[name])[:6]
                low, high = p.min(0), p.max(0)
                for other, bt in trees.items():
                    a, z = boxes[other]
                    if np.any(high < a) or np.any(z < low):
                        continue
                    hits = bt.overlap(b)
                    if hits:
                        i, j = hits[0]
                        detail["交叉"].append(
                            dict(
                                部件=[other, name],
                                交叉对=len(hits),
                                首对中心mm=p[f[j]].mean(0).round(4).tolist(),
                            )
                        )
                trees[name] = b
                boxes[name] = (low, high)
            if region:
                detail["自交分区"] = region
            if observe:
                observe(frame, boxes, trees, detail, weights, rotation)
            results.append(detail)
    finally:
        reset(c, roles, master, edits, centers)
    return results


def bake(c, group, source, program, settings, titles):
    """Bake the evaluated polygon split, never re-tessellate a posed quad."""
    from loft_payload import publish
    from morpheion_agentkit.cage import direct

    centers, edits, cases = settings
    files = {}
    try:
        for name, weights, rotation in cases:
            if name not in titles:
                continue
            apply(c, group.parts, program["主件"], edits, centers, weights, rotation)
            frame = Frame(c)
            items = []
            for spec in source["部件"]:
                ob = group.parts[spec["名称"]]
                mesh = frame.surface(ob.name)
                data = frame.evaluated(ob.name).data
                old = array(data.loop_triangles, "polygon_index", 1, "i").ravel()
                check((np.diff(old) >= 0).all(), "求值分面顺序变化，不能转移面组")
                tags = [
                    [int(old.searchsorted(a)), int(old.searchsorted(b)), k, m]
                    for a, b, k, m in spec.get("面组", [])
                ]
                raw = direct(mesh["v"], mesh["f"].tolist())
                items.append(dict(spec, 面组=tags, 形体=dict(函数面=raw)))
            files[name] = str(publish(dict(部件=items)))
    finally:
        reset(c, group.parts, program["主件"], edits, centers)
    return files


def check_action(c, data, options, progress):
    check(
        type(options) is dict
        and set(options) - {"补光", "定位", "面角", "视窗", "合缝", "测隙", "定形", "定形轮廓"}
        == {"样件", "静帧"},
        "动作选项无效",
    )
    save = options["样件"]
    fill = number(options.get("补光", 0), 0, 2, "补光")
    check(save or not fill, "补光只适用于样件")
    titles = options["静帧"]
    locate = options.get("定位", False)
    corners = options.get("面角", False)
    check(type(corners) is bool and (not corners or locate), "面角复查只用于定位")
    check(type(locate) is bool and not (locate and (save or titles)), "动作定位不能写样件或静帧")
    check(type(save) is bool and type(data) is dict and set(data) == {"基准", "控制"}, "无效动作请求")
    source = restore(data["基准"])
    program = restore(data["控制"])
    audit = {}
    leaks, addresses = [], {}
    settings = plan(source, program, audit=audit, leaks=leaks if locate else None)
    centers, edits, cases = settings
    check(
        type(titles) is list
        and all(type(t) is str for t in titles)
        and len(set(titles)) == len(titles)
        and len(titles) <= 8
        and set(titles) <= {k for k, _, _ in cases},
        "静帧档位无效",
    )
    from morpheion_agentkit.sight import series, inspect

    windows = {}
    if options.get("视窗") is not None:
        check(locate, "动作视窗只用于定位")
        windows = series(options["视窗"], [i["名称"] for i in source["部件"]], [k for k, _, _ in cases])
    previous = snapshot(c)
    try:
        with separate(c, source) as group:
            baseline = evaluate(c, group)
            check(not baseline["提示"], "静态基准待复核 " + str(baseline["提示"]))
            check(all(not q["求值边界边数"] for q in baseline["部件"].values()), "姿势验证需要闭合部件")
            original = {
                k: array(o.data.vertices, "co", 3).astype(float) * group.unit
                for k, o in group.parts.items()
            }
            install(group, program, centers, edits)

            seams = {}
            seal_report = []
            verifying = options.get("测隙", False)
            if "合缝" in options:
                from morpheion_agentkit.seam import preflight

                check(corners and type(verifying) is bool, "合缝需要面角读数")
                seams = preflight(options["合缝"], original, edits, cases)
                seal_report = [None] * len(options["合缝"])
            from morpheion_agentkit.imprint import gauges, profiles

            sections = gauges(options.get("定形轮廓"), {label for label, _, _ in cases})
            check(not sections or "定形" in options, "定形轮廓只用于定形")
            immutable = None
            if "定形" in options:
                target, moved = options["定形"]
                check(
                    corners
                    and target in original
                    and type(moved) is list
                    and moved
                    and all(type(i) is int and 0 <= i < len(original[target]) for i in moved)
                    and moved == sorted(set(moved)),
                    "定形缓存与控制不匹配",
                )
                immutable = np.ones(len(original[target]), dtype=bool)
                immutable[moved] = False
            audits = {}

            def identify(frame, boxes, trees, row, *_):
                from morpheion_agentkit.packet import surface_id

                if not addresses:
                    for name, obj in group.parts.items():
                        mesh = frame.surface(obj.name)
                        addresses[name] = surface_id(mesh["v"], mesh["f"])
                if row["名称"] in windows:
                    row["视窗"] = inspect(windows[row["名称"]], boxes, trees)
                if corners:
                    from morpheion_agentkit.quad_audit import QuadAudit

                    row["面角"] = {}
                    for name, obj in group.parts.items():
                        data = frame.surface(obj.name)
                        mesh = frame.evaluated(obj.name).data
                        if immutable is not None and name == target:
                            if row["名称"] in sections:
                                row["定形轮廓"] = profiles(data["v"], data["f"], sections[row["名称"]])
                            row["笔外摘要"] = hashlib.sha256(
                                np.ascontiguousarray(data["v"][immutable])
                            ).hexdigest()
                            digest = hashlib.sha256(array(mesh.loops, "vertex_index", 1, "i"))
                            digest.update(array(mesh.polygons, "loop_start", 1, "i"))
                            layer = mesh.uv_layers.get("放样展开")
                            check(
                                layer is not None and len(layer.uv) == len(mesh.loops), "定形时角点 UV 遗失"
                            )
                            digest.update(array(layer.uv, "vector", 2))
                            row["面序与UV摘要"] = digest.hexdigest()
                        if name not in audits:
                            groups = next(r.get("面组", []) for r in source["部件"] if r["名称"] == name)
                            audits[name] = QuadAudit.from_mesh(mesh, groups)
                        owners = array(mesh.loop_triangles, "polygon_index", 1, "i").ravel()
                        row["面角"][name] = audits[name].read(data["v"], data["f"], owners)

                for index, name, request in seams.get(row["名称"], []):
                    from morpheion_agentkit.seam import adjust, lines, sheet_topology

                    geom = frame.surface(group.parts[name].name)
                    faces = audits[name].q
                    sheet_topology(faces, request["strips"])
                    if verifying:
                        entry = lines(geom["v"], request, True)[0]
                    else:
                        entry = adjust(geom["v"], geom["f"], faces, request)
                    seal_report[index] = dict(部件=name, 档位=row["名称"], **entry)

            def sampler(scene):
                progress("姿势", len(cases), "档")
                return exercise(
                    c, scene, source, program, original, settings, observe=identify if locate else None
                )

            report = sampler(group.scene)
            bad = [r for r in report if r["自交"] or r["交叉"] or "静区超差" in r or "求值超差" in r]
            out = dict(
                控制=list(edits),
                转轴=list(centers),
                复测档数=len(report),
                最大求值差mm=max(r["求值峰差mm"] for r in report),
                静区峰移mm=max(r["静区峰移mm"] for r in report),
                **audit,
                未过=[
                    {
                        k: r[k]
                        for k in ("名称", "自交", "自交分区", "交叉", "静区超差", "求值超差")
                        if k in r
                    }
                    for r in bad
                ],
                分档=report,
                范围="每档独立求值，未插值的中间姿势和连续运动未覆盖",
            )
            if seams:
                check(all(seal_report), "合缝缺少实际求值")
                out["合缝"] = seal_report
            if windows:
                out["视窗"] = {row["名称"]: row["视窗"] for row in report if "视窗" in row}
                for title, views in out["视窗"].items():
                    for key, rec in views.items():
                        if rec["状态"] not in ("可见", "遮挡") or rec["边界截到目标"]:
                            out["未过"].append(dict(名称=title, 视窗=key, 原因="视窗缺测、共深或截断"))
            if corners:
                from morpheion_agentkit.quad_audit import summarize

                out.update(
                    面角=summarize(report),
                    面角口径="四边面投影局部非凸供复查。实际剖分的退化或反向三角另列并拦截。",
                )
                for row in report:
                    for name, entry in row["面角"].items():
                        if entry["反向三角面数"] or entry["全部退化三角数"]:
                            out["未过"].append(
                                dict(名称=row["名称"], 部件=name, 原因="三角面退化或四边面剖分反向")
                            )
            if locate:
                out.update(误带=leaks, 静止指纹=addresses)
                if leaks:
                    out["未过"].append(dict(名称="作用域", 原因=["动作误带"]))
            if titles and not bad:
                out["静帧"] = bake(c, group, source, program, settings, titles)
            if save and not bad:
                master = group.parts[program["主件"]]
                master.select_set(True)
                group.scene.view_layers[0].objects.active = master
                out.update(save_study(group, data, sampler, report, fill))
                out["补光"] = fill
                check(out["回读"] == report, "形态回读与首轮不一致")
                out["回读一致"] = True
            elif save:
                out["未写样件"] = "有穿插，请先复查对应档位"
    finally:
        check(snapshot(c) == previous, "动作样件未回位")
    return dict(**out, 回位=True)


def read_windows(c, source, specs):
    from morpheion_agentkit.sight import inspect, prepare

    before = snapshot(c)
    try:
        with separate(c, source) as group:
            check(
                set(group.objects) == set(group.parts.values()),
                "视窗不含装饰，请将需要参与遮挡的装饰转为独立网格部件",
            )
            windows = prepare(specs, group.parts)
            frame = Frame(c)
            meshes = {name: frame.surface(ob.name) for name, ob in group.parts.items()}
            boxes = {k: (m["v"].min(0), m["v"].max(0)) for k, m in meshes.items()}
            trees = {k: tree(m) for k, m in meshes.items()}
            results = inspect(windows, boxes, trees)
    finally:
        check(snapshot(c) == before, "视窗测量后未回位")
    return dict(窗口=results, 回位=True)
