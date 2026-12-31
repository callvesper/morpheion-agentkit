"""Positive and negative cases, including actual Blender add-on export -> CLI."""

import os, subprocess
from pathlib import Path
import numpy as np
from local_compare import analyze, contributions, layers
from figure_io import read, save
from morpheion_agentkit.local_guard import Protection, world_corners
from storage import sha


def verify(folder):
    from figure_cli import command
    from figure_test import rejects, files
    from addon_reference import archive, verified

    source = folder / "input"
    command(["局部保护", "--示例", str(source)], False)
    src = source / "recipe.json"
    cfg = read(src)
    main, code = command(["局部保护", str(src), str(folder / "正常")], True)
    assert not code and main["有响应姿势"] == 3 and main["结论"] == "保护通过"
    files(folder / "正常")
    with np.load(source / cfg["拓扑"]) as data:
        f, t, l = data["f"], data["target"], data["locked"]
    with np.load(source / cfg["帧"][2]["数据"]) as data:
        a, b = data["a"], data["b"]
    g = Protection(len(a), f.ravel(), np.full(len(f), 4), t, l)
    # Exercise a genuinely unknown changed vertex per zone.
    c = b.copy()
    for j, name in enumerate(["邻环", "区外", "保护"]):
        ids = g.parts[name]
        if name == "区外":
            ids = np.setdiff1d(ids, g.locked)
        i = ids[len(ids) // 2]
        c[i, 1] += [0.07, 0.002, 0.004][j]
        hit = g.evaluate(a, c)
        assert any(
            r["区域"] == name and r["检查"] == "位移" and i in r["峰值"]["点号"]
            for r in hit["拦截"]
        )
    corrupt = source / "坏.npz"
    np.savez(corrupt, a=a, b=c)
    save(
        source / "坏.json",
        dict(cfg, 帧=[dict(名称="越界", 时刻=1, 数据=corrupt.name, 摘要=sha(corrupt))]),
    )
    out, rc = command(["局部保护", str(source / "坏.json"), str(folder / "拦截")], False)
    assert rc == 2 and out["结论"] == "拦截"
    files(folder / "拦截")
    # A no-op cannot be mistaken for protection of a real edit.
    save(source / "rest.json", dict(cfg, 帧=cfg["帧"][:1]))
    out, rc = command(["局部保护", str(source / "rest.json"), str(folder / "空")], False)
    assert rc == 2 and out["结论"] == "无响应"
    # Reverse a face by moving the apex through the opposite edge.
    p = np.array([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [1.0, 1, 0], [2.0, 1, 0], [2.0, 0, 0]])
    corners = np.array([0, 1, 2, 1, 3, 2, 1, 5, 3])
    sizes = np.array([3, 3, 3])
    q = p.copy()
    q[0] = [1.0, 1.0, 0.0]
    guard = Protection(6, corners, sizes, [0, 1, 2, 3])
    assert any(a["检查"] == "法线转角" for a in guard.evaluate(p, q)["拦截"])
    turn = next(h for h in guard.evaluate(q, p)["拦截"] if h["检查"] == "法线转角")
    assert turn["峰值"]["共边邻面"] == [dict(面号=1, 前度=180.0, 后度=0.0)]
    # Sharp edge across polygons is intentional. Vary one corner on the other side
    # without touching positions, and retain the measured increase within its face.
    na = np.repeat(np.eye(3), 3, axis=0)
    nb = na.copy()
    nb[3] = [0, 0, 1.]
    smooth = guard.evaluate(p, p, na=na, nb=nb)
    assert not smooth["拦截"] and smooth["区域"]["目标"]["响应点"] == 0
    peak = smooth["着色"]["区域"]["内部"]["新增峰"]
    assert peak["前"] == 0 and peak["值"] == 90 and peak["面号"] == 1
    assert guard.shading(na, na)["区域"]["内部"]["转角峰"]["值"] == 0
    nb[3] = 0
    missing = guard.shading(na, nb)
    assert missing["缺测面角"] == 1 and missing["区域"]["内部"]["缺测面边"] == 2
    rejects(lambda: guard.evaluate(p, q, na=na))
    rejects(lambda: guard.evaluate(p, q, na=na, nb=nb[:-1]))
    normal = world_corners([[2., 1., 0.]], np.diag([2., 1., 1., 1.]))
    np.testing.assert_allclose(normal[0], np.array([1., 1., 0.]) / np.sqrt(2))
    allowed = Protection(6, corners, sizes, [0, 1, 2, 3], folds=[0, 1, 2])
    r = allowed.evaluate(p, q)
    assert any(x["检查"] == "内褶法线转角" for x in r["提示"])
    assert not any(x["检查"] == "法线转角" for x in r["拦截"])
    q[0] = q[1]
    assert any(x["检查"] == "退化面" for x in allowed.evaluate(p, q)["拦截"])
    rejects(lambda: Protection(6, corners, sizes, [0, 1, 2, 3], folds=[0, 1, 2, 3]))
    rejects(lambda: Protection(6, corners, sizes, [0, 1, 2, 3], locked=[1]))
    # The same index and winding must be present in two separate mesh inputs.
    first, second = source / "before.npz", source / "after.npz"
    np.savez(first, v=a, f=f)
    np.savez(second, v=b, f=f)

    def record():
        pair = dict(
            名称="点对",
            时刻=0,
            前=first.name,
            后=second.name,
            前摘要=sha(first),
            后摘要=sha(second),
        )
        save(source / "pair.json", dict(cfg, 帧=[pair]))
        return analyze(source / "pair.json")

    assert record()["结论"] == "保护通过"
    np.savez(second, v=b, f=f[::-1])
    rejects(lambda: analyze(source / "pair.json"))
    rejects(record)
    verified()
    env = dict(
        os.environ,
        BLENDER_USER_CONFIG=str(folder / "config"),
        BLENDER_USER_SCRIPTS=str(folder / "scripts"),
    )
    proc = subprocess.run(
        [
            os.environ["BLENDER"],
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            "-t",
            "4",
            "--python-exit-code",
            "1",
            "-P",
            str(Path(__file__).with_name("local_blender_test.py")),
            "--",
            str(archive()),
            str(source),
        ],
        text=True,
        capture_output=True,
        env=env,
    )
    if proc.returncode or "PROTECT_ZIP_OK" not in proc.stdout:
        raise RuntimeError((proc.stdout + proc.stderr)[-1500:])
    snap = analyze(source / "插件导出/recipe.json")
    assert snap["姿势"][0]["着色"]["有效面角"] == f.size
    blend = source / "sample.blend"
    h = sha(blend)
    save(source / "body.json", dict(装配=blend.name, 名称="grid", 网格="网格", 帧=1))
    body_dir = folder / "body"
    note, rc = command(["全身对标", "--取样", str(source / "body.json"), str(body_dir)], True)
    assert not rc and note["文件"] == {k: sha(body_dir / k) for k in ("faces.npz", "sample.json")}
    assert read(body_dir / "sample.json")["数据摘要"] == note["文件"]["faces.npz"]
    assert read(body_dir / "capture.json")["装配摘要"] == h
    summary, rc = command(
        ["局部保护", "--取样", str(source / "sample.json"), str(folder / "工厂取样")], True
    )
    assert not rc and summary["复原最大误差"] == 0 and h == sha(blend)
    result = analyze(folder / "工厂取样/recipe.json")
    assert result["姿势"][-1]["着色"] == snap["姿势"][0]["着色"]
    assert result["有响应姿势"] == 2 and result["结论"] == "保护通过"
    assert (
        result["姿势"][-1]["时刻"] == 1.5
        and result["位移峰"]["目标"]["值"] == snap["位移峰"]["目标"]["值"]
    )
    # Two controls that only move the grid together, plus an independent modifier.
    from planning import plan

    assert plan("分层误差归因")["复查入口"] == "局部保护复验"
    recipe = read(source / "sample.json")
    gain = dict(recipe["控制"][0], 层="增量")
    gate = dict(gain, 属性="使能", 层="使能")
    rejects(lambda: layers([gate]))
    rejects(lambda: layers([gate, gain, {}]))
    rejects(lambda: layers([gate, gain, dict(gain, 层="多余")]))
    assert layers([gate, gain, dict(gain, 属性="同组")]) == ["使能", "增量"]

    def capture(tag, other):
        save(source / "layers.json", dict(recipe, 控制=[gain, other]))
        dest = folder / tag
        summary, rc = command(
            ["局部保护", "--取样", str(source / "layers.json"), str(dest)], True
        )
        assert not rc and summary["复原最大误差"] == 0 and h == sha(blend)
        report = dest / "report"
        result, rc = command(["局部保护", str(dest / "recipe.json"), str(report)], True)
        files(report)
        assert (report / "shading.csv").is_file()
        assert (report / "layers.csv").is_file()
        return result, rc

    both, rc = capture("联动", gate)
    assert not rc and len(both["目标联动姿势"]) == 2
    for r in both["姿势"]:
        comparison = r["分层"]["对照"]
        assert [bool(v["区域"]["目标"]["响应点"]) for v in comparison] == [False, True] * 2
        assert abs(r["分层"]["联动"]["目标"]["位移峰"]["值"] - 1.3) < 1e-5
    separate, rc = capture("独立", dict(对象="网格", 层="平移", 修改器="横移", 前=0, 后=1))
    assert rc == 2 and not separate["目标联动姿势"]
    assert separate["姿势"][0]["分层"]["对照"][2]["拦截"]
    # Equal magnitudes with opposite signs still interact. A cancelled leak must block.
    u = contributions(g, ["甲", "乙"], a, a, b, b)
    assert abs(u["联动"]["目标"]["位移峰"]["值"] - 2.6) < 1e-6
    trial = dict(cfg, 来源=dict(控制=[gate, gain]), 帧=[cfg["帧"][0].copy()])
    save(source / "缺项.json", trial)
    rejects(lambda: analyze(source / "缺项.json"))
    np.savez(corrupt, a=a, b=b, x=c, y=a)
    trial["帧"][0].update(数据=corrupt.name, 摘要=sha(corrupt))
    save(source / "抵消.json", trial)
    cancelled = analyze(source / "抵消.json")
    assert not cancelled["姿势"][0]["拦截"] and cancelled["结论"] == "拦截"
    rejects(lambda: contributions(g, ["甲", "乙"], a, b, b[:-1], a))
    rejects(lambda: contributions(g, ["甲", "乙"], a, b, b * np.nan, a))
    return dict(
        双层联动=True,
        修改器独立=True,
        反向等幅=True,
        抵消拦截=True,
        邻环=True,
        区外=True,
        显式保护=True,
        内褶分列=True,
        退化拦截=True,
        换面拒绝=True,
        空操作不通过=True,
        插件回装=True,
        半帧取样=True,
        控制还原=True,
        前后导出一致=True,
        分角法线=True,
        缺测面角=True,
        共边邻面归向=True,
    )
