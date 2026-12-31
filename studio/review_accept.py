"""End-to-end projections on explicit anonymous soft pad and contact block."""

import json
from pathlib import Path
from morpheion_agentkit.core import check
from morpheion_agentkit.pose import plan
from morpheion_agentkit.routes import canonical
from morpheion_agentkit.review_data import checked, read_file


def read(report, field):
    return json.loads(Path(report[field]).read_bytes())


def returns(quiet=True, only=None):
    from topology_cli import command
    from series_cli import command as series
    from review_cli import retrieve

    source = "多级" if only == "多级" else "迁移"
    dense, rc = command(["--示例", source, "--扫段", "4"], False, quiet)
    check(not rc and dense["回位"] and dense["已开档"] == 0, "未生成带控制的密网")
    t = dense["拓扑码"]
    items = {}
    examples = [
        ("平缓", 220, 222, 0.001),
        ("细节", 515, 222, 0.028),
        ("保护", 220, 518, 0.001),
    ]
    if only == "多级":
        examples = [("多级", 515, 222, 0.009)]
    for label, k, pin, height in examples:
        if only is not None and label != only:
            continue
        ops = canonical([dict(半径=2 if label == "多级" else 4, 控点=[dict(定位=k, 法向=height)], 保护=[pin])])
        fine, code = series([dense["配方"], ops, "--部件", "软垫", "--回装"], False, quiet)
        check(code == 0 and dense["进程"] == fine["进程"], "密网原笔未通过")
        path = Path(fine["配方"])
        start = path.read_bytes()
        out, code = command(["--回传", t, str(path), "--定位", "--扫段", "4"], True, quiet)
        check(
            out["进程"] == dense["进程"] and out["回位"] and not out["已开档"] and not out["提示"],
            "回传未回位",
        )
        check(
            (code == 0 and "配方" in out)
            if label == "平缓"
            else (code == 2 and "配方" not in out and "控制" not in out),
            "回传接受状态错误",
        )
        data = checked(read_file(out["定位文件"]))
        pins = data["点组"]["回传保护"]
        check(pins == [pin] and out["选区数"] == len(out["选区"]), "回传保护点或选区错误")
        if label == "平缓":
            plan(read(out, "配方"), read(out, "控制"))
            check(
                out["实际求值"]["复测档数"] == 9 and out["实际求值"]["双向峰差mm"] < 0.001,
                "平缓位移控制回读异常",
            )
        elif label in ("细节", "多级"):
            check(len(data["点组"]["回传超差"]) > 0 and "重投影" in out["未过"][0], "未拦截局部细节")
        else:
            check(
                data["点组"]["保护失准"] == [pin]
                and not data["点组"]["回传超差"]
                and "保护点" in out["未过"][0],
                "未拦截保护失准",
            )
        redo = retrieve(out["回传码"], False)
        undo = retrieve(out["回传码"], True)
        check(
            redo["配方"] == str(path)
            and all(undo[k] == dense[k] for k in ("配方", "控制"))
            and start == path.read_bytes(),
            "回传后原笔或撤回不一致",
        )
        items[label] = out
    return dense, items


def summary(dense, items):
    return dict(
        进程=dense["进程"],
        回位=True,
        已开档=0,
        原笔可取回=True,
        撤笔一致=True,
        回传档数=items["平缓"]["实际求值"]["复测档数"],
        结果={
            label: {k: o["回传"][k] for k in ("重投影峰差mm", "峰点", "超差点数", "保护失准点数")}
            for label, o in items.items()
        },
    )


def back_desktop(dense, items):
    from adaptive_desktop import run

    data = dict(
        密网=read(dense, "配方"),
        密控=read(dense, "控制"),
        细节=read_file(items["细节"]["定位文件"]),
        保护=read_file(items["保护"]["定位文件"]),
    )
    return run(review=("回传", data, ["超差", "保护点", "保护失准"]))


def verify(quiet=True, desktop=False, sample=False):
    from topology_cli import command as topo
    from review_cli import command
    from session_client import study
    from pose_accept import example as blocks
    from morpheion_agentkit.peak import score
    from plugin_build import build

    build()
    dense, back = returns(quiet)
    report = summary(dense, back)
    pid = dense["进程"]

    def run(args, rc=0):
        value, status = command(args, True, quiet)
        check(
            status == rc
            and (
                "进程" not in value or (value["进程"] == pid and value["回位"] and value["已开档"] == 0)
            ),
            "复查状态或进程变化",
        )
        return value

    for v in back.values():
        test = run([v["回传码"]])
        check(
            test["复现一致"] and test["峰点"] == v["回传"]["峰点"] and "配方" not in test, "B 码复查错误"
        )
    arg = [dense["拓扑码"], "--扫段", "4"]
    result = run([*arg, "--峰值", "全部"])
    cases = result["实际求值"]["分档"]
    check(len(cases) == 9, "实际档数不符")
    for k, info in result["对照"].items():
        expected = max(cases, key=lambda case: score(case, k))
        check(info["峰值"] == score(expected, k) and info["档位"] == expected["名称"], "未定位到全程峰值")
        again = run([info["复查码"]])
        check(again["复现一致"] and again["对照"][k] == info, "P 码复查不一致")
    check(result["对照"]["法向"]["档位"] != result["对照"]["形差"]["档位"], "峰档未分开")
    middle = run([*arg, "--档", "段1·2/4"])
    check(middle["对照"]["法向"]["形态"] == {"横移": 0.25, "顶起": 0.25}, "中间档值改变")
    gated = run([*arg, "--法向上限", "0.01"], 2)
    check(gated["未过"] and gated["对照"] and "配方" not in gated, "法向未过项丢失")
    static = run(["--示例", "平滑", "--峰值", "形差"])
    check(
        static["对照"]["形差"]["峰值"] > 0.001 and static["实际求值"]["复测档数"] == 1, "平滑试片形差不符"
    )
    doc, ctrl = blocks()
    rot, rc = topo(
        [
            canonical(doc),
            canonical([dict(操作="细分", 全部=True, 保面=True)]),
            "--部件",
            "乙",
            "--控制",
            canonical(ctrl),
        ],
        False,
        quiet,
    )
    check(not rc and rot["进程"] == pid, "转轴件前置检查失败")
    tilted = run([rot["拓扑码"], "--档", "组合"])
    check(tilted["对照"]["法向"]["旋转度"] == {"乙": [3.0, 4.0, 5.0]}, "转角未复现")
    checks = []
    for source, pose, notes in ((dense, result, list(back.values())), (rot, tilted, [])):
        payload = dict(
            基面=read(source, "配方"),
            控制=read(source, "控制"),
            回传=[read_file(x["定位文件"]) for x in notes],
            峰值=read_file(pose["对照"]["法向"]["定位文件"]),
        )
        r, meta = study(payload, "安装包迁移复查", quiet)
        check(pid == meta["进程"] and r["复现还原"] and r["读回失败回退"], "复查组件拦截不完整")
        checks.append(r)
    report.update(
        安装包=checks,
        峰值档位={k: v["档位"] for k, v in result["对照"].items()},
        复现三项=True,
        复测档数=len(cases),
        回传复核数=len(back),
        指定中间档=True,
        平滑形差mm=static["对照"]["形差"]["峰值"],
    )
    if desktop:
        report["回传桌面"] = back_desktop(dense, back)
        report["峰值桌面"] = run([result["对照"]["法向"]["复查码"], "--桌面"])["视口"]
        report["原笔桌面"] = run([back["细节"]["回传码"], "--桌面"])["视口"]
    if sample:
        report["可调试片"] = sample_archive(dense, back, result["对照"], quiet)
    return report


def sample_archive(dense, back, peaks, quiet):
    """A portable example separate from the code-only distribution."""
    import hashlib
    import tempfile
    import zipfile
    from storage import ROOT, sha
    from pose_cli import command as pose
    from project_export import command as project
    from plugin_build import ARCHIVE, verified

    from station_cli import command as station
    from topology_cli import command as topology
    from retention_cli import command as retain
    from review_cli import command as review

    pid = dense["进程"]
    directory = ROOT / "release"
    check(not directory.is_symlink(), "拒绝链接目录")
    directory.mkdir(exist_ok=True)
    out = directory / "review-check.zip"
    check(not out.is_symlink(), "拒绝链接文件")
    verified()
    files = {
        "morpheion-agentkit.zip": ARCHIVE.read_bytes(),
        "readme.txt": (
            "造型台 · 迁移复查试片\n\n"
            "解压试片，在 Blender 4.5 中从磁盘安装并启用 morpheion-agentkit.zip。\n"
            "每次只打开下面的一份工程。选中「试样 · 软垫」，在三维视图按 N，切换到「迁移复查」。\n"
            "看完一组先还原选区和姿势，回到静止后再换定位文件。与工程同名的 JSON 是回读记录。\n\n"
            "1  editable.blend  |  完整密网，642 点\n"
            "静止时选「station.json」并点「载入」。白点为测站，橙色和青色是两条等长截面。\n"
            "缩放或旋转视图，左下角始终按相同比例绘制弧长与法向高度。\n"
            "选「relay-detail.json」，载入后点「选超差点」，逐个查看 35 个超差点。另有平缓和保护两笔。\n"
            "选「refine-detail.json」或「refine-guard.json」可在试笔前的密网上看必留点和过渡点。\n"
            "选「peak-normal.json」，点「复现姿势」，依次看原线、新线与法向。形差和映射也有独立文件。\n\n"
            "2  mesh-detail.blend  |  同一细节原笔的补点结果，499 点\n"
            "载入「refine-detail.json」。红色 35 个必留点，青色 22 个过渡点。与第 1 组材料点一一对应。\n\n"
            "3  mesh-guard.blend  |  同一保护原笔的补点结果，445 点\n"
            "载入「refine-guard.json」。1 个必留点，2 个过渡点。\n\n"
            "4  mid.blend  |  带弧线补形的独立试片\n"
            "选「mid-normal.json」点「复现姿势」。对比「mid-deviation.json」和「mid-map.json」。\n"
            "每段 16 等分，追峰实测 6 档，三项峰值与独立密采 17 档一致。档间仍可能有更大偏差。\n"
        ).encode(),
    }
    projects = {}

    def passed(result):
        value, status = result
        check(
            not status
            and value["回位"]
            and value["进程"] == pid
            and not value["已开档"]
            and not value.get("未过"),
            "可调工程准备或回装未通过",
        )
        return value

    def add_project(name, source):
        sample = passed(pose([source["配方"], source["控制"], "--样件"], False, quiet))
        check(sample["回读一致"], "可调试片未通过回读")
        saved, status = project([sample["样件编号"], "--特写", "0", "0", "0", "16"])
        check(not status and saved["求值逐档一致"] and not saved["外部链接"], "工程回读有误")
        files[name + ".blend"] = Path(saved["工程"]).read_bytes()
        files[name + ".json"] = Path(saved["记录"]).read_bytes()
        check(hashlib.sha256(files[name + ".blend"]).hexdigest() == saved["sha256"], "工程已被改动")
        projects[name] = saved["工程"]

    add_project("可调工程", dense)
    sample_section = passed(
        station(
            [
                dense["拓扑码"],
                "--点",
                "220",
                "--半径",
                "4.5",
                "--尺度",
                "[3.1,3.8,4.5]",
                "--展开",
                "--查站",
                "220",
                "1",
                "--定位",
            ],
            False,
            quiet,
        )
    )
    cuts = read_file(sample_section["定位文件"])
    baseline = checked(read_file(back["细节"]["定位文件"]))["指纹"]["密网原面"]
    check(checked(cuts)["指纹"]["密网"] == baseline, "试片截面未绑定密网")
    files["测站-软垫.json"] = canonical(cuts).encode()
    for name, n in (("细节", 57), ("保护", 3)):
        trial = passed(
            retain([back[name]["回传码"], "--角下限", "24", "--定位", "--扫段", "4"], False, quiet)
        )
        data = read_file(trial["定位文件"])
        check(
            checked(data)["指纹"]["密网原面"] == baseline and trial["补点"]["新增点数"] == n,
            "试片补点记录来源不符",
        )
        files[f"补点-{name}.json"] = canonical(data).encode()
        add_project(name + "补点工程", trial)
    peak_source = passed(topology(["--示例", "段中", "--回装"], False, quiet))
    extra = passed(
        review(
            [peak_source["拓扑码"], "--追峰", "--扫段", "16", "--峰值", "全部", "--密采"], False, quiet
        )
    )
    check(
        extra["实际求值"]["复测档数"] == 6 and extra["追峰"]["密采对照"]["追峰"]["漏峰项目数"] == 0,
        "试片追峰实测异常",
    )
    add_project("段中工程", peak_source)
    for name, report in extra["对照"].items():
        record = read_file(report["定位文件"])
        check(
            checked(record)["拓扑码"] == peak_source["拓扑码"]
            and record["校验"][:20] == report["复查码"][1:],
            "段中峰值来源不符",
        )
        files[f"段中-{name}.json"] = canonical(record).encode()
    for title, kind, items in (("回传", "回传码", back), ("峰值", "复查码", peaks)):
        for name, r in items.items():
            data = read_file(r["定位文件"])
            raw = checked(data)
            check(
                raw["拓扑码"] == dense["拓扑码"]
                and raw["类型"] == title
                and data["校验"][:20] == r[kind][1:],
                "试片定位文件来源不符",
            )
            files[f"{title}-{name}.json"] = canonical(data).encode()
    total = sum(k.endswith(".json") and k[:-5] not in projects for k in files)
    archive = {specimen_name(k): v for k, v in files.items()}
    check(len(archive) == len(files), "重名试片")
    files = archive
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(v).hexdigest()}  {k}\n" for k, v in files.items()
    ).encode()
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        path = Path(tmp) / out.name
        with zipfile.ZipFile(path, "w") as z:
            for name, data in files.items():
                z.writestr(zipfile.ZipInfo(name), data, compress_type=zipfile.ZIP_DEFLATED)
        with zipfile.ZipFile(path) as z:
            check(
                z.namelist() == list(files) and all(z.read(k) == v for k, v in files.items()),
                "试片打包失败",
            )
        path.replace(out)
    return dict(
        试片包=str(out),
        sha256=sha(out),
        工程=projects["可调工程"],
        可调工程数=len(projects),
        定位文件数=total,
    )

def specimen_name(name):
    """Stable archive names shared by the builder and the cold-open verifier."""
    for label, slug in (
        ("可调工程", "editable"), ("细节补点工程", "mesh-detail"), ("保护补点工程", "mesh-guard"),
        ("段中工程", "mid"), ("测站-软垫", "station"), ("回传-", "relay-"), ("补点-", "refine-"),
        ("峰值-", "peak-"), ("段中-", "mid-"), ("平缓", "gentle"), ("保护", "guard"),
        ("细节", "detail"), ("法向", "normal"), ("映射", "map"), ("形差", "deviation"),
    ):
        name = name.replace(label, slug)
    check(name.isascii(), "未知试片文件")
    return name
