"""Aggregate CLI and DSH timings independently. Never display free-form log fields."""
from collections import Counter, defaultdict
import datetime
import hashlib
import json
import math
from pathlib import Path
import re
import zipfile

from command_catalog import COMMANDS, SESSION
from morpheion_core import json_io
from morpheion_core.activity import directory, session_id
from morpheion_core.core import check

USAGE = "audit [--session latest|ID | --sessions | --compare A B] [--days N] [--bottlenecks] | audit --dsh FILE [--bottlenecks]"
CLI_TOOLS = set(COMMANDS) | set(SESSION) | {"test", "verify", "figure", "help"}
HOST_TOOLS = {
    "bash", "read", "write", "edit", "apply_patch", "glob", "grep", "read_image",
    "job_list", "job_output", "job_kill", "timeline_tree", "timeline_tasks",
    "timeline_pull", "skill", "present", "todo_write", "ask_user_question",
} | {
    prefix + "_" + suffix for prefix in ("formkit", "morpheion_agentkit")
    for suffix in ("search", "plan", "execute", "diagnose", "status", "review")
}
REASONS = {
    "worker", "permissions", "timeout", "input", "restore", "plugin", "digest",
    "topology", "usage", "station", "counterexample", "blender", "guard",
    "command", "no_candidate", "ValueError", "TypeError", "OSError", "RuntimeError",
}
COUNT_KEYS = {
    "worker_starts", "worker_reuse", "dimension_checks", "geometry_checks", "relation_checks", "checks_failed",
    "cold_processes", "quick_views", "raster_ms", "vertices", "triangles", "intersections",
    "planned_checks", "unresolved_clauses", "unresolved_symptoms",
}
FIT_KEYS = {
    "fresh", "reused", "accepted", "rejected", "frame_reads", "runtime_hits",
    "compute_runs", "worker_hits", "cold_checks", "numeric_runs", "visual_runs",
    "fresh_views", "reused_views",
}
MAX_LINE = 8 * 1024 * 1024
MAX_FILE = 128 * 1024 * 1024
MAX_CALLS = 100000


def _count(v):
    return type(v) is int and 0 <= v <= 2**53


def _number(v):
    return type(v) in (float, int) and 0 <= v < 10**16 and math.isfinite(v)


def _lines(stream, stats, loads):
    """Bound memory even for a compressed, corrupt or partial last record."""
    while raw := stream.readline(MAX_LINE + 1):
        check(len(raw) <= MAX_LINE, "Audit record exceeds 8 MiB")
        try:
            row = loads(raw)
            if isinstance(row, dict):
                yield row
                continue
        except (ValueError, RecursionError, OverflowError):
            pass
        stats["malformed"] += 1


def _rank(rows):
    def top(metric):
        return [dict(tool=op, **row) for op, row in sorted(
            rows.items(), key=lambda kv: (-kv[1][metric], kv[0]))[:5] if row[metric]]
    return dict(by_duration=top("duration_ms"), by_errors=top("errors"), by_repetition=top("repeated"))


def _summary(entries, bottlenecks):
    """One entry per invocation. Time sums are not wall time when calls overlap."""
    tools = defaultdict(Counter)
    total, measurements, fit, causes = Counter(), Counter(), Counter(), Counter()
    seen = {}
    for op, key, ms, code, fields in entries:
        counts = Counter(calls=1, completed=int(code is not None), errors=int(code == 1),
                         blocked=int(code == 2), repeated=int(key in seen),
                         after_failure=int(seen.get(key) in (1, 2)),
                         timed=int(ms is not None), duration_ms=ms or 0)
        if key is not None:
            seen[key] = code
        if fields.get("matched") is False:
            counts["unmatched"] += 1
        if code in (1, 2):
            reason = fields.get("reason")
            causes[reason if type(reason) is str and reason in REASONS else "other"] += 1
        metrics = fields.get("metrics")
        if isinstance(metrics, dict):
            measurements.update({k: metrics[k] for k in COUNT_KEYS if _count(metrics.get(k))})
        fit.update({k: fields[k] for k in FIT_KEYS if _count(fields.get(k))})
        total.update(counts)
        tools[op].update(counts)
    for row in [total, *tools.values()]:
        row.setdefault("calls", 0)
        row["duration_ms"] = round(row["duration_ms"], 3)
    report = dict(totals=dict(total), tools=dict(tools))
    if measurements:
        report["measurements"] = dict(measurements)
    if fit:
        report["fit"] = dict(fit)
    if causes:
        report["failure_causes"] = dict(causes)
    if bottlenecks:
        report["bottlenecks"] = _rank(tools)
    return report


def _local(days, stats):
    groups = defaultdict(dict)
    latest = {}
    n = 0
    today = datetime.date.today()
    for i in reversed(range(days)):
        path = directory() / ((today - datetime.timedelta(i)).isoformat() + ".jsonl")
        if path.parent.is_symlink() or not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as stream:
            for row in _lines(stream, stats, json_io.loads):
                event = row.get("event")
                if event not in ("start", "finish"):
                    continue  # Hot-loop and worker API counts may overlap these calls.
                sid = row.get("session_id")
                if sid is None:
                    stats["legacy_events"] += 1
                    continue
                ident, when = row.get("id"), row.get("time")
                if not (type(sid) is str and re.fullmatch("s_[0-9a-f]{20}", sid)
                        and type(ident) is str and re.fullmatch("[0-9a-f]{32}", ident)
                        and _number(when) and type(row.get("op")) is str):
                    stats["malformed"] += 1
                    continue
                if event == "finish" and not (_number(row.get("ms")) and _count(row.get("code"))):
                    stats["malformed"] += 1
                    continue
                records = groups[sid]
                if ident not in records:
                    n += 1
                    check(n <= MAX_CALLS, "Too many calls. Narrow --days")
                pair = records.setdefault(ident, {})
                if event in pair:
                    stats["duplicates"] += 1
                    continue
                # Discard optional per-region arrays and historical raw reports.
                keep = {"op", "code", "ms", "matched", "reason", "metrics", "request_digest"} | FIT_KEYS
                pair[event] = {k: row[k] for k in keep & row.keys()}
                latest[sid] = max(when, latest.get(sid, 0))
    return groups, sorted(latest, key=latest.get, reverse=True)


def _cli(days, selection, bottlenecks):
    stats = Counter()
    groups, order = _local(days, stats)
    info = dict(source="cli", days=days, scan=dict(stats))
    if selection is None:
        info["sessions"] = [dict(session_id=s, calls=len(groups[s])) for s in order[:100]]
        info["session_count"] = len(order)
        return info

    def report(selector):
        if selector == "latest" and not order:
            return dict(session_id=None, totals=dict(calls=0), tools={})
        sid = order[0] if selector == "latest" else selector if selector in groups else session_id(selector)
        check(sid in groups, "Unknown session in window. Use audit --sessions or increase --days")
        entries = []
        for pair in groups[sid].values():
            row = pair.get("finish") or pair["start"]
            op = row["op"] if row["op"] in CLI_TOOLS else "other"
            key = row.get("request_digest")
            entries.append((op, key if type(key) is str else None, row.get("ms"), row.get("code"), row))
        out = _summary(entries, bottlenecks)
        out["session_id"] = sid
        out["unfinished"] = sum("finish" not in p for p in groups[sid].values())
        out["missing_starts"] = sum("start" not in p for p in groups[sid].values())
        return out

    if isinstance(selection, tuple):
        left, right = (report(s) for s in selection)
        a, b = left["totals"], right["totals"]
        return dict(info, baseline=left, candidate=right,
                    delta={k: round(b.get(k, 0) - a.get(k, 0), 3) for k in set(a) | set(b)})
    return dict(info, **report(selection))


def _union_ms(spans):
    total = last = 0
    for start, end in sorted(spans):
        total += max(0, end - max(start, last))
        last = max(end, last)
    return total


def _host(stream, bottlenecks):
    calls, results, spans = {}, {}, []
    stats, usage = Counter(), Counter()
    images = Counter()
    after_offload = False
    start = end = None
    valid = False
    for row in _lines(stream, stats, json.loads):
        kind, data, when = row.get("type"), row.get("data"), row.get("time")
        if kind == "session":
            check(not valid and row.get("version") == 4, "Expected one DSH v4 session")
            valid = True
            continue
        if kind not in ("turn/start", "turn/end", "step/start", "assistant/message", "tool/call", "tool/result",
                        "image/offload", "assistant/attempt"):
            continue
        if type(data) is not dict or not _count(when):
            stats["malformed"] += 1
            continue
        if kind == "image/offload":
            targets = data.get("targets")
            if isinstance(targets, list):
                images["events"] += 1
                images["offloaded"] += sum(len(t["imageIndexes"]) for t in targets
                                            if isinstance(t,dict) and isinstance(t.get("imageIndexes"),list))
                after_offload = True
        elif kind == "assistant/attempt":
            # Inspect only typed failure codes, never record free-form messages or model text.
            chunks = data.get("stream")
            if isinstance(chunks,list):
                for section in chunks:
                    block = section.get("chunk") if isinstance(section,dict) else None
                    reason = block.get("reason") if isinstance(block,dict) else None
                    failure = reason.get("failure") if isinstance(reason,dict) else None
                    if isinstance(failure,dict) and failure.get("code") == "IMAGE_OFFLOAD_REQUIRED":
                        images["budget_failures"] += 1
                        break
        elif kind == "turn/start":
            after_offload = False
            start = min(start, when) if start is not None else when
        elif kind == "turn/end":
            end = max(end, when) if end is not None else when
        elif kind == "step/start":
            stats["steps"] += 1
        elif kind == "assistant/message":
            # Only read the top-level usage counters, never message or stream bodies.
            counts = data.get("usage")
            if isinstance(counts, dict):
                for field in ("inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens", "totalTokens"):
                    if _count(counts.get(field)):
                        usage[field] += counts[field]
                if after_offload and _count(counts.get("inputTokens")):
                    images["next_input_tokens"] += counts["inputTokens"]
            after_offload = False
        else:
            is_call = kind == "tool/call"
            source = data if is_call else data.get("message")
            ident = source.get("callId" if is_call else "toolCallId") if isinstance(source, dict) else None
            if not (isinstance(ident, str) and 0 < len(ident) <= 512):
                stats["malformed"] += 1
                continue
            store = calls if is_call else results
            if ident in store:
                stats["duplicates"] += 1
                continue
            check(len(store) < MAX_CALLS, "Too many DSH events")
            if is_call:
                name = data.get("name")
                op = name if type(name) is str and name in HOST_TOOLS else "other"
                args = data.get("arguments")
                key = hashlib.sha256((name + "\0" + args).encode("utf-8", "replace")).digest() if (
                    type(name) is str and type(args) is str) else None
                calls[ident] = (when, op, key)
            else:
                if type(source.get("isError")) is not bool:
                    stats["missing_error_flag"] += 1
                results[ident] = (when, int(source.get("isError") is True))
    check(valid, "Expected DSH session.v4.jsonl")
    entries = []
    for ident, (at, op, key) in calls.items():
        done, code = results.get(ident, (None, None))
        ms = None
        if done is not None:
            if done >= at:
                spans.append((at, done))
                ms = done - at
            else:
                stats["invalid_timestamps"] += 1
        entries.append((op, key, ms, code, {}))
    # Host status is available on tool/result only. Do not conflate a
    # successful host call with an application-level validation pass.
    out = _summary(entries, False)
    out.pop("failure_causes", None)
    for summary in [out["totals"], *out["tools"].values()]:
        summary.pop("blocked", None)
    if bottlenecks:
        out["bottlenecks"] = _rank(out["tools"])
    out.update(source="dsh", scan=dict(stats), tool_wait_ms=_union_ms(spans),
               elapsed_ms=(end-start if start is not None and end is not None and end >= start else None),
               unfinished=len(calls.keys()-results.keys()), missing_starts=len(results.keys()-calls.keys()),
               usage=dict(usage))
    if images:
        out["image_context"] = dict(images)
    return out


def _dsh(filename, bottlenecks):
    path = Path(filename)
    try:
        check(not path.is_symlink() and path.is_file() and path.stat().st_size <= MAX_FILE,
              "Expected a regular DSH export up to 128 MiB")
        if path.suffix.lower() == ".zip":
            with zipfile.ZipFile(path) as archive:
                matches = [item for item in archive.infolist() if item.filename == "session.v4.jsonl"]
                check(len(matches) == 1 and matches[0].file_size <= MAX_FILE,
                      "Expected a single session.v4.jsonl member up to 128 MiB")
                with archive.open(matches[0]) as stream:
                    return _host(stream, bottlenecks)
        check(path.suffix.lower() == ".jsonl", "Expected a .jsonl or .zip file")
        with path.open("rb") as stream:
            return _host(stream, bottlenecks)
    except (OSError, RuntimeError, EOFError, zipfile.BadZipFile, UnicodeError, NotImplementedError):
        raise ValueError("Cannot read DSH export") from None


def command(args):
    args = list(args)
    selected, days, bottlenecks, filename = "latest", 7, False, None
    seen = set()
    while args:
        option = args.pop(0)
        check(option not in seen, USAGE)
        seen.add(option)
        if option == "--bottlenecks":
            bottlenecks = True
        elif option == "--days":
            check(args and re.fullmatch(r"\d{1,3}", args[0]), USAGE)
            days = int(args.pop(0))
            check(1 <= days <= 366, USAGE)
        elif option == "--sessions":
            selected = None
        elif option == "--compare":
            check(len(args) >= 2 and not any(x.startswith("--") for x in args[:2]), USAGE)
            selected = (args.pop(0), args.pop(0))
        elif option in ("--dsh", "--session"):
            check(args and args[0] and not args[0].startswith("--"), USAGE)
            if option == "--dsh":
                filename = args.pop(0)
            else:
                selected = args.pop(0)
        else:
            raise ValueError(USAGE)
    check(len(seen & {"--sessions", "--compare", "--session", "--dsh"}) <= 1, USAGE)
    check(not ("--dsh" in seen and "--days" in seen), USAGE)
    check(not ("--sessions" in seen and "--bottlenecks" in seen), USAGE)
    report = _dsh(filename, bottlenecks) if filename else _cli(days, selected, bottlenecks)
    return json_io.loads(json.dumps(report, allow_nan=False)), 0
