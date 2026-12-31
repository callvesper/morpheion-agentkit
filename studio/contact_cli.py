"""Run collision diagnostics only on a supplied file and an explicit table of objects."""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from morpheion_agentkit.contact_case import NAMES, example
from morpheion_agentkit.contact_plan import whole_links
from morpheion_agentkit.core import check
from loft_payload import publish
from storage import ROOT, sha


def recipe():
    return dict(对象={k: k for k in NAMES}, 配方=example())


def guide():
    return dict(
        用法="碰撞 --示例 [--工程]，碰撞 --扫描 工程.blend manifest.json [--写到 report-new.json]，碰撞 --复现 工程.blend report.json [时刻] [--全列 | --对象 代号]",
        受力="contact --balance --example 或 contact --balance tracks.json 或 contact --balance --scan scene.blend support.json。可加 --verbose、--write new.json。见 contact.md#balance。",
        受力示例="samples/balance.json。用 ./cli plan balance 查质量、支撑点、换重与加密复查。只检查给定假设、平面和时刻。",
        示例=recipe(),
        复验="碰撞自测、碰撞复验、碰撞复验 --桌面",
        详列="复现按当次求值重取全部异常位置，按对象对统计。--对象 使用清单代号。",
        含义="必接和可接按表面相交检查。近接用正间距范围mm，越界记失联，相穿另报。",
        留空="近接的范围mm 给 [下限,null] 只查最小间距，每对单列。仅禁止相交时保留普通检查，无需装配规则。",
        范围="只按明确输入和所列时刻检查网格表面。含异常时扫描返回 2。大段复验应保存报告。",
        分区说明="普通网格配对用 [对象代号,点组名]。可在配方的分区表指定点组与权重下限，或给出求值网格的连通点。逐件必接要分行声明。",
        分区示意={"活动件":{"左销":{"点组":"Pin.L","权重下限":0.01},"右销":{"连通点":35}}},
        注意="完整示例保留故障供定位，复验用同一现场演示拦截和修正，再恢复故障。",
    )


def run_file(op, model, plan, moment=None, **options):
    from plugin_build import verified

    verified()
    model = Path(model).absolute()
    plan = Path(plan).absolute()
    check(
        model.suffix.lower() == ".blend"
        and model.is_file()
        and plan.is_file()
        and plan.suffix == ".json"
        and plan.stat().st_size <= 64 * 1024**2,
        "请指定本地 .blend 和不超过 64 MiB 的 .json",
    )
    source = sha(model)
    params = sha(plan)
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "report.json"
        env = dict(
            os.environ,
            HOME=tmp,
            XDG_CONFIG_HOME=tmp,
            XDG_CACHE_HOME=tmp,
            TMPDIR=tmp,
            PYTHONDONTWRITEBYTECODE="1",
            OPENBLAS_NUM_THREADS="1",
        )
        cmd = [
            os.environ["BLENDER"],
            "--factory-startup",
            "-b",
            "-Y",
            "-t",
            "4",
            "--python-exit-code",
            "1",
            str(model),
            "-P",
            str(ROOT / "contact_read.py"),
            "--",
            op,
            str(model),
            str(plan),
            str(target),
            str(moment) if moment is not None else "-",
            json.dumps(options, ensure_ascii=False),
        ]
        proc = subprocess.run(
            cmd,
            env=env,
            cwd=ROOT,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        check(not proc.returncode and target.is_file(), "碰撞核对失败 " + proc.stdout[-900:])
        check(source == sha(model) and params == sha(plan), "核对期间输入文件已变")
        data = json.loads(target.read_bytes())
        if op in ("--扫描", "--受力"):
            data.update(来源=source, 输入=params)
        return data


def command(args, detail=False):
    args = list(args)
    if args in (["--示例"], ["--示例", "--工程"]):
        doc = recipe()
        out = dict(清单=str(publish(doc)), 规则=doc)
        if "--工程" in args:
            from contact_study import export

            out.update(export(doc["配方"]))
        return out, 0
    if args and args[0] == "--复现":
        options = {}
        if len(args) >= 4 and args[-1] == "--全列" and args[-2] != "--对象":
            options["details"] = True
            args.pop()
        elif len(args) >= 5 and args[-2] == "--对象":
            options["member"] = args.pop()
            args.pop()
        check(len(args) in (3, 4) and (len(args) == 3 or not args[3].startswith("--")), "请查看 帮助 碰撞")
        return run_file(*args, **options), 0
    dest = None
    if len(args) >= 2 and args[-2] == "--写到":
        dest = Path(args[-1])
        args = args[:-2]
        check(
            dest.suffix == ".json"
            and dest.parent.is_dir()
            and not (dest.exists() or dest.is_symlink()),
            "请用 --写到 指定全新报告 .json",
        )
    balance = args[:1] == ["--受力"]
    if balance and len(args) == 2:
        from morpheion_agentkit.balance import solve
        from station import read_recipe
        from storage import digest

        data = read_recipe(str(ROOT/"samples/balance.json") if args[1] == "--示例" else args[1])
        result = dict(solve(data, detail or bool(dest)), 输入=digest(data))
    elif balance and len(args) == 4 and args[1] == "--扫描":
        result = run_file("--受力", *args[2:], detail=detail or bool(dest))
    else:
        check(len(args) == 3 and args[0] == "--扫描", "请查看 ./cli help contact")
        result = run_file(*args)
    if dest:
        payload = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        check(len(payload.encode()) <= 64 * 1024**2, "报告过大，请拆分时段")
        with dest.open("x", encoding="utf8") as f:
            f.write(payload)
    if balance:
        if not detail:
            result.pop("rows", None)
        if dest:
            result["报告"] = str(dest.absolute())
        return result, 0 if result["stats"]["ok"] else 2
    out = dict(统计=result["统计"], 来源=result["来源"], 校验=result["校验"])
    whole = whole_links(result["配方"])
    if whole:
        out.update(整件必接=whole, 提示="整件只需一处接触。逐件检查请为各分区分别声明必接。")
    if detail:
        out["逐帧"] = result["逐帧"]
    if dest:
        out["报告"] = str(dest.absolute())
    return out, 0 if result["统计"]["通过"] else 2


def verify():
    a, _ = command(["--示例", "--工程"])
    b, _ = command(["--示例", "--工程"])
    check(b["复用"] and a["冷开"] == b["冷开"], "试架复用不同")
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "actual.json")
        out, status = command(["--扫描", a["工程"], a["清单"], "--写到", path])
        check(status == 2 and out["统计"] == a["冷开"]["初查"], "实读没有保留异常")
        r, _ = command(["--复现", a["工程"], path, "2.75"])
        check(r["时刻"] == 2.75 and r["严格相穿对"] > 0, "未复现第二次穿插")
        all_hits, _ = command(["--复现", a["工程"], path, "2.75", "--全列"])
        filtered, _ = command(["--复现", a["工程"], path, "--对象", "扣"])
        check(all_hits["详列"]["位置"] == r["位置"] and filtered["详列"]["组合数"] == 0, "详列或空筛选错误")
        test = dict(frames=[1,1.25,1.5,1.75,2], mu=.5, band_mm=3., floor_mm=-11.9, max_sink_mm=.001,
                    bodies={"stop":dict(kg=1,meshes=["止挡"])}, supports={"seat":dict(meshes=["止挡"])})
        table = Path(tmp) / "plate.json"
        table.write_text(json.dumps(test))
        args = ["--受力","--扫描",a["工程"],str(table)]
        data, code = command(args, True)
        point = data["rows"][1]["cop_mm"]
        check(code == 0 and data["stats"]["witnesses"] == 3 and
              max(abs(point[0]-1),abs(point[1]+.2)) < 1e-5, "实模质心或支撑点不符")
        table.write_text(json.dumps(dict(test, min_margin_mm=5)))
        check(command(args)[1] == 2, "实模支撑余量不足仍被接收")
    return dict(a, 复用一致=True, 外部实读=True, 全列与筛选=True, 受力复验=data["stats"])


def desktop():
    from adaptive_desktop import run

    return run(review=("碰撞", example(), ("试架", "扫段", "交点", "脱开", "复读", "gap", "全列")))
