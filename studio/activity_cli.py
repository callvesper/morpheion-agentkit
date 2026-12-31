"""CLI telemetry. No raw argv, mesh names, stack traces, environment or project paths."""

import collections
import datetime
import hashlib
from morpheion_core import json_io as json
import os
import time
import uuid

from command_catalog import COMMANDS, GROUPS, SESSION
from morpheion_core.activity import directory, emit, session_id
from morpheion_core.core import check
from storage import digest


def reason(error):
    from morpheion_core.bridge import WorkerError
    if isinstance(error, WorkerError):
        return "worker"
    if isinstance(error, PermissionError):
        return "permissions"
    if isinstance(error, FileNotFoundError):
        return "input"
    if isinstance(error, TimeoutError):
        return "timeout"
    msg = str(error).lower()
    for pattern, label in (
        ("插件与源码", "plugin"),
        ("摘要", "digest"),
        ("拓扑", "topology"),
        ("unknown", "usage"),
        ("参数", "usage"),
        ("no such file", "input"),
        ("复原", "restore"),
        ("撤回", "restore"),
        ("测站", "station"),
        ("反例", "counterexample"),
        ("blender", "blender"),
    ):
        if pattern in msg:
            return label
    return type(error).__name__


def _measurements(op, data):
    """Keep counts only. User-selected dimension names and object IDs never enter the log."""
    metrics = {}
    if data.get("preview_only") is True and data.get("renderer") == "cpu_raster":
        metrics["quick_views"] = len(data.get("images", []))
        metrics["raster_ms"] = round(1000 * data.get("preview_seconds", 0))
    if op == "plan":
        if "entries" in data:
            metrics["planned_checks"] = len(data["entries"])
        if "unresolved_symptoms" in data:
            metrics["unresolved_symptoms"] = len(data["unresolved_symptoms"])
        if "未识别子句" in data:
            metrics["unresolved_clauses"] = len(data["未识别子句"])
    if type(data.get("启动次数")) is int and "进程" in data and "请求秒" in data:
        metrics["worker_starts"] = data["启动次数"]
        metrics["worker_reuse"] = int(not data["启动次数"])
    if type(data.get("worker_starts")) is int:
        metrics["worker_starts"] = data["worker_starts"]
    if type(data.get("cold_processes")) is int:
        metrics["cold_processes"] = data["cold_processes"]
    if data.get("cold_open") is True:
        metrics["cold_processes"] = 1
        metrics["checks_failed"] = int(data.get("passed", data.get("通过")) is False)
        rows = data.get("objects", [data])
        metrics["dimension_checks"] = sum(len(r.get("dimensions", r.get("宽高", {}))) for r in rows)
        metrics["geometry_checks"] = sum(len(r.get("geometry_maxima", {})) for r in rows)
        metrics["relation_checks"] = len(data.get("relations", []))
    parts = data.get("部件")
    if type(parts) is dict:
        for key, field in (("求值点", "vertices"), ("三角面", "triangles"), ("自交对", "intersections")):
            counts = [part[key] for part in parts.values() if type(part) is dict and type(part.get(key)) is int]
            if counts:
                metrics[field] = sum(counts)
    return metrics


def execute(args, command):
    from interface import FLAGS, TOPICS

    if (os.environ.get("MORPHEION_AGENTKIT_LOG") == "0"
            or args[:2] == ["status", "--log"] or args[:1] == ["audit"]):
        return command()
    raw = args[0] if args else "help"
    op = (
        raw
        if raw in COMMANDS or raw in SESSION or raw in ("figure", "test", "verify", "help")
        else "other"
    )
    if args[1:] == ["--help"] or raw in ("--help", "-h"):
        op = "help"
    mode = "query" if op in ("plan", "help", "report") else "check" if op in ("verify", "test") else "operation"
    flags = sorted({a[2:] for a in args if a.startswith("--") and a[2:] in FLAGS})
    if op == "plan" and (
        "--report" in args or "--input" in args or
        ("--intent" not in args and any(a == "-" or a.lstrip().startswith("{") for a in args[1:]))
    ):
        mode = "diagnosis"
    if "check" in flags:
        mode = "check"
    if "example" in flags or op == "example":
        mode = "example"
    meta = {"id": uuid.uuid4().hex, "op": op, "mode": mode, "flags": flags}
    meta["session_id"] = session_id()
    # Hash argv as a tuple, including argument boundaries. stdin and file
    # contents are deliberately not read. Equal hashes are only retry clues.
    meta["request_digest"] = hashlib.sha256(
        b"\0".join(os.fsencode(a) for a in [meta["session_id"], *args])
    ).hexdigest()[:24]
    if op == "plan":
        topic = " ".join(args[1:]).lower()
        meta["topic"] = (
            topic
            if topic in TOPICS or topic in GROUPS
            else hashlib.sha256(topic.encode("utf-8", "replace")).hexdigest()[:16]
        )
    start = time.monotonic()
    emit("start", **meta)
    end = {"code": 1}
    try:
        data, code = command()
        end["code"] = code
        try:
            if isinstance(data, dict):
                counters = _measurements(op, data)
                if counters:
                    end["metrics"] = counters
                if op == "plan":
                    end["matched"] = (bool(data["entries"] or data.get("symptom_checks"))
                                      if "entries" in data else data.get("匹配") is not False)
                    route = (
                        str(data.get("建议") or data.get("编辑入口") or "").replace("./cli ", "").split()
                    )
                    if route and route[0] == "help":
                        route = route[1:]
                    if route and route[0] in COMMANDS.keys() | GROUPS.keys() | {"figure"}:
                        end["route"] = route[0]
                    elif data.get("首选工具") in COMMANDS:
                        end["route"] = data["首选工具"]
                diagnosis = data.get("实测诊断", data if op == "plan" else {})
                if diagnosis.get("模式") == "实测诊断":
                    end["decision"] = diagnosis["步骤"][0]["规则"]
                    end["route"] = diagnosis["首选工具"]
                if op == "preview" and "rank" in flags:
                    end["ranking"] = data.get("排序统计", {})
                elif op in ("brush", "preview", "review") and "fit" not in flags:
                    info = data.get("复核", data)
                    peak = info.get("原峰同位度")
                    end["stroke"] = {
                        k: data[k] for k in ("候选", "初筛合格") if type(data.get(k)) is int
                    }
                    if isinstance(peak, list) and len(peak) == 2:
                        end["stroke"]["同位降幅度"] = round(peak[0] - peak[1], 6)
                    if data.get("保留原件"):
                        end["reason"] = "no_candidate"
                if op == "detail" and "surface" in flags and "试形" in data and "原面" in data:
                    end["surface"] = {
                        "before": data["原面"],
                        "after": data["试形"],
                        "scale": data["系数"],
                    }
                if op == "preview" and "fit" in flags:
                    end.update(data.get("统计", {}))
                    if "运行" in data:
                        runtime = data["运行"]
                        end.update(
                            frame_reads=runtime["帧读取数"],
                            runtime_hits=int(runtime["复用环境校验"]),
                            compute_runs=int(runtime["试修进程"] is not None),
                            worker_hits=int(runtime["复用进程"]),
                            cold_checks=int(runtime["冷开进程"] is not None),
                            numeric_runs=int(runtime["报告"] == "数值"),
                            visual_runs=int(runtime["报告"] == "三向对照"),
                            fresh_views=runtime["生成视图帧"],
                            reused_views=runtime["复用视图帧"],
                        )
                    end["regions"] = [
                        {
                            "case": digest([data["装配摘要"], a["名称"]])[:16],
                            "trial": digest(a["帧指纹"])[:16],
                            "status": a["状态"],
                            "before": a["原超差mm"],
                            "gain": a["改善mm"],
                            "source": a["代理"]["原局部点"],
                            "proxy": a["代理"]["代理点"],
                            "levels": a["代理"]["粗化层数"],
                            "auto": a["代理"]["模式"] == "自动",
                            "budget_mm": a["代理"].get("误差预算mm"),
                            "bound_mm": a["代理"].get("含写键误差上界mm"),
                            "fresh": a["计算"],
                            "reused": a["复用"],
                            "blocks": a["原因"],
                        }
                        for a in data.get("区域", [])
                    ]
                if code and "reason" not in end:
                    end["reason"] = "guard" if code == 2 else "command"
        except (TypeError, KeyError, ValueError, AttributeError, IndexError, OverflowError):
            # Never change a tool result just because its optional telemetry is incomplete.
            end = {"code": code, "partial": True}
        return data, code
    except BaseException as exc:
        end["reason"] = reason(exc)
        raise
    finally:
        emit("finish", **meta, **end, ms=round(1000 * (time.monotonic() - start), 3))


def summary(days):
    check(type(days) is int and 1 <= days <= 366, "天数应为 1 至 366")
    root = directory()
    starts = set()
    done = set()
    ops = collections.defaultdict(collections.Counter)
    calls = collections.defaultdict(collections.Counter)
    issues = collections.Counter()
    routes = collections.Counter()
    decisions = collections.Counter()
    modes = collections.Counter()
    misses = collections.Counter()
    fit = collections.Counter()
    cases = {}
    latest = {}
    seen = set()
    invalid = 0
    today = datetime.date.today()
    for j in reversed(range(days)):
        path = root / ((today - datetime.timedelta(j)).isoformat() + ".jsonl")
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as f:
            for line in f:
                try:
                    row = json.loads(line)
                    kind = row["event"]
                    op = row["op"]
                    if kind == "start":
                        starts.add(row["id"])
                    elif kind == "finish":
                        done.add(row["id"])
                        ops[op].update(
                            次数=1,
                            异常=int(row["code"] == 1),
                            拦截=int(row["code"] == 2),
                            毫秒=row["ms"],
                        )
                        modes[row["mode"]] += 1
                        for k in ("stroke", "surface", "ranking"):
                            if row.get(k):
                                latest[op] = row[k]
                        if row.get("reason"):
                            issues[row["reason"]] += 1
                        if "decision" in row:
                            decisions[row["decision"]] += 1
                        if "route" in row:
                            routes[row["route"]] += 1
                        if row.get("matched") is False:
                            misses[row["topic"]] += 1
                        for k in (
                            "fresh",
                            "reused",
                            "rejected",
                            "accepted",
                            "frame_reads",
                            "runtime_hits",
                            "compute_runs",
                            "worker_hits",
                            "cold_checks",
                            "numeric_runs",
                            "visual_runs",
                            "fresh_views",
                            "reused_views",
                        ):
                            if k in row:
                                fit[k] += row[k]
                        issues.update(row.get("blocks", {}))
                        for item in row.get("regions", []):
                            key = item["case"]
                            trial = item["trial"]
                            case = cases.setdefault(key, {"尝试": 0, "重复": 0})
                            if (key, trial) in seen:
                                case["重复"] += 1
                            else:
                                case["尝试"] += 1
                            seen.add((key, trial))
                            case.update(
                                最近状态=item["status"],
                                最近原超差mm=item["before"],
                                最近改善mm=item["gain"],
                                原局部点=item["source"],
                                代理点=item["proxy"],
                                粗化层数=item.get("levels"),
                                自动选层=item.get("auto"),
                                误差预算mm=item.get("budget_mm"),
                                含写键误差上界mm=item.get("bound_mm"),
                                最近拦截=item["blocks"],
                            )
                    elif kind == "api":
                        calls[op].update(
                            次数=row["count"], 异常=row["errors"], 拦截=row["blocked"], 毫秒=row["ms"]
                        )
                except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
                    invalid += 1
    for counter in [*ops.values(), *calls.values()]:
        counter["毫秒"] = round(counter["毫秒"], 3)
    return {
        "日志目录": str(root),
        "天数": days,
        "已启用": os.environ.get("MORPHEION_AGENTKIT_LOG") != "0",
        "已结束": len(done),
        "未见结束": len(starts - done),
        "损坏行": invalid,
        "座舱": ops,
        "分类": modes,
        "模块": calls,
        "未匹配": misses,
        "推荐": routes,
        "实测首因": decisions,
        "原因": issues,
        "试修": fit,
        "按区最近结果": cases,
        "最近单次实测": latest,
        "范围": "按本地自然日。模块可能嵌套，耗时不可与座舱相加。未见结束含运行中任务。",
    }, 0
