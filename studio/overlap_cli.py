"""Explicit-input, isolated contact-fold trials."""

import os, subprocess, tempfile
from morpheion_core import json_io as json
from pathlib import Path
import numpy as np
from morpheion_core.core import check
from storage import sha, canonical


def run(recipe, out):
    check(recipe.is_file() and not out.exists(), "配方须存在，输出须为新目录")
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        base = Path(tmp)
        proc = subprocess.run(
            [
                os.environ["BLENDER"],
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                "-t",
                "6",
                "--python-exit-code",
                "1",
                "-P",
                str(Path(__file__).with_name("overlap_native.py")),
                "--",
                str(recipe),
                str(base),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        check(proc.returncode == 0, proc.stdout[-1300:])
        result = json.loads((base / "overlap.json").read_text())
        check(not out.exists(), "输出已存在")
        base.rename(out)
    return result


def sample(folder):
    # Two open, non-adjacent triangular leaves. The folded leaf crosses the first.
    v = np.array(
        [
            [-20, -30, 0],
            [20, -30, 0],
            [0, 30, 0],
            [-20, 0, -10],
            [20, 0, -10],
            [0, 0, 10],
        ],
        float,
    )
    f = np.array([[0, 1, 2], [3, 4, 5]])
    w = np.eye(2)[[0, 0, 0, 1, 1, 1]]
    np.savez(folder / "example.npz", v=v, f=f, w=w, sv=v, sf=f, sw=w, mask=np.ones(6))
    data = dict(
        数据="example.npz",
        剖面标题="双三角试片",
        严格复查=True,
        外缘=[dict(区域序号=1, 方向="上", 站位mm=[0, 30])],
        骨=[
            dict(名="固定", 头=[0, 0, 0], 尾=[0, 1, 0]),
            dict(
                名="活动",
                父="固定",
                头=[0, 0, 0],
                尾=[0, 0, 10],
                轴=[1, 0, 0],
                控制="旋转",
                倍率=0.5,
            ),
        ],
        区域=[dict(骨="活动", 半径=32, 法向=[1, 0, 0], 偏移=[-3, 0, 3])],
        姿势=[{"旋转": 0}, {"旋转": 60}],
    )
    spec = folder / "example.json"
    spec.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    return spec


def readback(spec, out):
    """Rebuild from the input recipe, then compare the evaluated mounted object."""
    check(spec.is_file() and not out.exists(), "回读方案须存在，输出须为新目录")
    data = json.loads(spec.read_text())
    recipe = (spec.parent / data["配方"]).resolve()
    d = json.loads(recipe.read_text())
    paths = dict(
        回读方案=spec,
        配方=recipe,
        数据=recipe.parent / d["数据"],
        装配=spec.parent / data["装配"],
    )
    if "点号" in data:
        paths["点号"] = spec.parent / data["点号"]
    hashes = {k: sha(p) for k, p in paths.items()}
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        base = Path(tmp)
        run(recipe, base / "source")
        dest = base / "report"
        dest.mkdir()
        path = dest / "readback.json"
        proc = subprocess.run(
            [
                os.environ["BLENDER"],
                "-b",
                "--factory-startup",
                "--disable-autoexec",
                "-t",
                "5",
                "--python-exit-code",
                "1",
                "-P",
                str(Path(__file__).with_name("overlap_read.py")),
                "--",
                str(spec),
                str(base / "source/overlap.blend"),
                str(path),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        check(proc.returncode == 0, proc.stdout[-1300:])
        check(all(sha(paths[k]) == h for k, h in hashes.items()), "核对途中输入有变化")
        result = json.loads(path.read_text())
        result["输入"] = hashes
        result["独立姿势记录"] = sha(base / "source/overlap.json")
        path.write_text(canonical(result))
        check(not out.exists(), "输出已存在")
        dest.rename(out)
    return result


def test_mount(base, recipe):
    # Use the same bind geometry twice, but make the second rig follow the
    # wrong grant. A rest-only check accepts both.
    spec = base / "plan.json"
    spec.write_text(
        canonical(
            dict(
                装配="a/overlap.blend", 配方=recipe.name, 控制="搭盖控制", 目标="搭盖试件"
            )
        )
    )
    ok = readback(spec, base / "matched")
    check(ok["通过"] and ok["核对点"] == 6 and ok["峰差mm"] < 0.001, "同姿回读失败")
    # Isolate a known, topology-preserving, 2 mm overlay. The underlying
    # motion must match, and the visible result must still disclose the offset.
    code = base / "layer.py"
    code.write_text("""
import bpy,sys
obj=bpy.context.scene.objects['搭盖试件']
d=obj.modifiers.new('末端位移','DISPLACE')
d.direction='X'
d.mid_level=0.
d.strength=.002
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[-1],copy=True)
""")
    proc = subprocess.run(
        [
            os.environ["BLENDER"],
            "-b",
            "--factory-startup",
            "--disable-autoexec",
            str(base / "a/overlap.blend"),
            "-t",
            "3",
            "--python-exit-code",
            "1",
            "-P",
            str(code),
            "--",
            str(base / "overlay.blend"),
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    check(proc.returncode == 0, proc.stdout[-650:])
    cfg = json.loads(spec.read_text())
    cfg.update(
        装配="overlay.blend",
        隔离后置=["末端位移"],
        输出剖面=True,
        剖面标题="样片 & 分层",
        外缘=[dict(区域序号=1, 方向="上", 站位mm=[0, 30])],
    )
    spec.write_text(canonical(cfg))
    layered = readback(spec, base / "layered")
    row = layered["逐姿"][0]
    check(
        layered["通过"]
        and not layered["完整表面同形"]
        and abs(layered["完整表面峰差mm"] - 2) < 0.001
        and row["后置改动点"] == 6,
        "未分开记录后置与原关节",
    )
    for tag in ["独立试片", "完整装配"]:
        hits = row["纵剖"][tag]["外缘"][0]["各刀"]
        check(
            abs(hits[1]["距离mm"][0] - 30) < 0.001 and hits[1]["距离mm"][1] is None,
            "空站或共线量测异常",
        )
    check(
        "样片 &amp; 分层" in (base / "layered/section-01.svg").read_text(), "对照图缺少来源"
    )
    recipe_data = json.loads(recipe.read_text())
    recipe_data["骨"][1]["倍率"] = 0.25
    other = base / "scale.json"
    other.write_text(canonical(recipe_data))
    run(other, base / "wrong")
    ids = np.array([1, 3, 5])
    np.savez(base / "ids.npz", 装配=ids, 试片=ids)
    spec.write_text(
        canonical(
            dict(
                装配="wrong/overlap.blend",
                配方=recipe.name,
                控制="搭盖控制",
                目标="搭盖试件",
                点号="ids.npz",
            )
        )
    )
    bad = readback(spec, base / "mismatch")
    check(
        not bad["通过"]
        and bad["核对点"] == 3
        and bad["逐姿"][0]["超差点"] == 0
        and bad["逐姿"][1]["超差点"] > 0,
        "未检出活动层接错",
    )


def test_local(folder):
    """A hinged rectangle, unrelated to the original crossing-leaf specimen."""
    data = sample(folder)
    spec = json.loads(data.read_text())
    v = np.array([[x, y, 0] for y in (-20, 0, 20) for x in (-20, 20)], float)
    f = np.array([[0, 1, 2], [2, 1, 3], [2, 3, 4], [4, 3, 5]])
    w = np.eye(2)[[0, 0, 0, 0, 1, 1]]
    np.savez(folder / spec["数据"], v=v, f=f, w=w, strip=np.ones(6, bool))
    opts = dict(外缘=[dict(区域序号=1, 方向="右", 站位mm=[-5, -19, -25])], 外缘基准姿=2)
    spec.update(局部核查=[dict(点集="strip", 排除骨=["活动"])], **opts)
    data.write_text(canonical(spec))
    report = run(data, folder / "独立")
    mass = report["局部权重"]["strip"]
    check(
        mass["超过百万分之一点数"] == 2 and mass["排除骨权重峰值"] == 1,
        "排除骨统计遗漏",
    )
    entry = folder / "readback.json"
    entry.write_text(
        canonical(
            dict(
                装配="独立/overlap.blend",
                配方=data.name,
                控制="搭盖控制",
                目标="搭盖试件",
                **opts,
            )
        )
    )
    mounted = readback(entry, folder / "装配")
    for i, deg in enumerate((0, 30)):
        a, b = report["逐姿"][i], mounted["逐姿"][i]
        for part in ("完整装配", "独立试片"):
            for item in (a["折角"]["strip"], b["折角"][part]["strip"]):
                check(
                    item["共边数"] == 3
                    and item["单面边数"] == 6
                    and not item["多于两面边数"]
                    and abs(item["峰值度"] - deg) < 0.001
                    and (not i or item["峰值边点号"] == [2, 3]),
                    "铰接边核对失败",
                )
            for zone in (a, b["纵剖"][part]):
                delta = zone["外缘"][0]["各刀"][1]["相对基准变化mm"]
                check(
                    abs(delta[0] - (i - 1) * 5 / np.sqrt(3)) < 0.001
                    and delta[1:] == [None, None],
                    "基准姿方向或缺测处理异常",
                )


def test_separate(folder, spec):
    from overlap_guard import materials

    doc = json.loads(spec.read_text())
    src = folder / doc["数据"]
    with np.load(src) as d:
        raw = dict(d)
    mask = np.arange(len(raw["v"])) < 3
    np.savez(folder / "zones.npz", **raw, first=mask, second=~mask)
    doc.update(数据="zones.npz", 分离核查=[["first", "second"]])
    recipe = folder / "separate.json"
    recipe.write_text(canonical(doc))
    trial = run(recipe, folder / "分离")
    row = trial["逐姿"][0]
    check(row["严格复查"]["区内"] == 1 and not row["区外"], "试件不在区内")
    entry = folder / "two-zones.json"
    entry.write_text(
        canonical(
            dict(
                装配="a/overlap.blend", 配方=recipe.name, 控制="搭盖控制", 目标="搭盖试件"
            )
        )
    )
    full = readback(entry, folder / "分离回读")
    test = full["逐姿"][0]
    for pair in [row["分离核查"], *test["分离核查"].values()]:
        check(
            pair[0]["严格相穿对"] == 1
            and pair[0]["首例"]["面点号"] == [[0, 1, 2], [3, 4, 5]],
            "分离核查漏报区内相穿",
        )
    brief(trial)
    brief(full)
    check(
        trial["分离相穿峰数"] == 1
        and full["分离相穿峰数"] == {"独立试片": 1, "完整装配": 1},
        "简报没有列出相穿",
    )
    for wrong in (mask, ~mask[:4], (~mask).astype(int)):
        try:
            materials(doc, dict(first=mask, second=wrong), len(mask))
        except ValueError:
            continue
        raise ValueError("分离核查接收了重叠、点数错误或类型错误的点集")


def brief(report):
    """Keep material-pair warnings visible even in a short cockpit response."""
    rows = report.pop("逐姿")
    if rows and "分离核查" in rows[0]:

        def peak(items):
            return max(sum(p["严格相穿对"] for p in row) for row in items)

        tests = [row["分离核查"] for row in rows]
        if isinstance(tests[0], dict):
            report["分离相穿峰数"] = {k: peak(d[k] for d in tests) for k in tests[0]}
        else:
            report["分离相穿峰数"] = peak(tests)


def command(args, verbose):
    if args == ["帮助", "搭盖"]:
        return dict(
            用法="搭盖 recipe.json 新目录 | 搭盖 --示例 新目录 | 搭盖 --回读 plan.json 新目录 | overlap --audit audit.json [output-dir] | 搭盖复验",
            回读="方案指定配方、装配、目标、控制。可给装配和试片的点号、基准帧与容差mm。独立重建后逐姿比较，只读输入。",
            分层="回读方案可指定隔离后置、输出剖面、外缘和外缘基准姿。配方可用局部核查统计排除骨权重和共边折角。",
            运动判别="joint --preflight audit.json 或 flex --preflight audit.json。运动方式取刚性、留隙、搭盖或待判断。只读同一份轨迹。",
            分区验收="overlap --example sample 同时生成 sample/audit.json 和 sample/negative.json。读取 sections 轨迹，核对六个原点、两侧归属及交段两端。未过限值返回 2。",
            对标="输入显式参照，沿原材料量转角过渡宽、轴向折返、厚度和交点轨迹。详见 overlap.md。",
            分离核查="配方可给布尔点集名对，即使在搭盖区内，也逐姿单列两组完整面间的严格相穿。通过只表示回读同形。",
            输入="毫米制三角网格、骨与权重，可选已配准参照面和转移遮罩",
            输出="独立可调骨架、各姿势分区相交面数与平行纵剖交点。区内搭盖需看外观，区外另列。",
        )
    if args[:2] == ["搭盖", "--回读"]:
        check(len(args) == 4, "请查看 帮助 搭盖")
        dest = Path(args[3]).resolve()
        report = readback(Path(args[2]).resolve(), dest)
        check(
            report["通过"],
            f"回读未通过，活动点 {report['活动点']}，峰差 {report['峰差mm']:.6f} mm。详见 {dest / 'readback.json'}",
        )
        if not verbose:
            brief(report)
        return dict(目录=str(dest), **report)
    if args == ["搭盖复验"]:
        from overlap_test import verify as verify_audit

        count = verify_audit()
        with tempfile.TemporaryDirectory() as name:
            p = Path(name)
            spec = sample(p)
            data = run(spec, p / "a")
            row = data["逐姿"][0]
            check(
                row["区外"] == 0
                and row["区域"][0]["相交对"] == 1
                and all(len(line) == 1 for line in row["区域"][0]["交点"]),
                "搭盖试片复验失败",
            )
            check(
                row["严格复查"]["区内"] == 1 and data["最大严格区外"] == 0,
                "漏报严格交段",
            )
            check("双三角试片" in (p / "a/section-02.svg").read_text(), "图缺少配方标识")
            test_mount(p, spec)
            test_separate(p, spec)
            local = p / "铰接"
            local.mkdir()
            test_local(local)
            config = json.loads(spec.read_text())
            config["区域"][0]["偏心"] = [0, 100, 0]
            spec.write_text(json.dumps(config))
            check(run(spec, p / "b")["逐姿"][0]["区外"] == 1, "漏报区外相交")
            check(
                np.allclose(np.load(p / "a/weights.npy"), np.load(p / "example.npz")["w"]),
                "权重映射失败",
            )
            return dict(
                分区验收测试数=count,
                通过=[
                    "按运动方式和材料分区检查",
                    "弯管、塌陷与过平拦截",
                    "配准面转移",
                    "三站交点",
                    "区外相交",
                    "同姿回读",
                    "错接拦截",
                    "完整与关层分列",
                    "剖面标识",
                    "外缘与空站",
                    "跨姿外缘变化",
                    "排除骨权重与实际共边折角",
                    "分离点集区内相穿",
                    "严格相穿",
                ]
            )
    check(len(args) == 3 and args[0] == "搭盖", "请查看 帮助 搭盖")
    out = Path(args[2]).resolve()
    if args[1] == "--示例":
        out.mkdir()
        from overlap_study import sample as sample_motion
        spec = sample(out)
        sample_motion(out)
        out = out / "output"
    else:
        spec = Path(args[1]).resolve()
    report = run(spec, out)
    if args[1]=="--示例":
        report.update(验收配方=str(spec.parent/"audit.json"), 反例配方=str(spec.parent/"negative.json"))
    if not verbose:
        brief(report)
    return dict(目录=str(out), **report)
