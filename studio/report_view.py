"""Bounded views over explicit JSON files. Never resolve paths contained in reports."""
import hashlib
from itertools import islice
import json
import math
from pathlib import Path
import re

from morpheion_core import json_io

USAGE = ("report FILE.json [--level summary|diagnostic|detail|raw|visual] "
         "[--pointer JSON_POINTER] [--offset N --limit N] [--compare BEFORE.json]")
MAX_BYTES = 64 * 1024 * 1024
SUMMARY_CHARS = 2000
PAGE_CHARS = 4800
SCAN_LIMIT = 8192
_MISSING = object()
_IMAGE = re.compile(r"\.(png|jpe?g|webp|exr|tiff?|bmp|gif|svg)$", re.I)
_ARTIFACT = re.compile(r"\.(blend|jsonl?|np[yz]|csv|html?|mp4|webm)$", re.I)
_STATUS = {"passed", "verified", "status", "ok", "blocked", "exit_code", "reset",
           "recovery_needed", "state", "stage", "retry_safe", "acceptance"}
_ISSUES = {"issues", "issues_found", "warnings", "error", "error_code", "error_message", "failed",
           "violations", "failures", "missing", "rejected", "missing_evidence", "reason", "hints"}
_ADVICE = {"advice", "next", "next_action", "next_step", "recommendation", "recommended_tool",
           "available_actions", "recovery", "command_template", "justification", "review_command"}
_METRICS = {"metrics", "measurements", "measurement_summary", "dimensions", "geometry", "stats",
            "triangles", "vertices", "boundary_edges", "evaluated_boundary_edges", "evaluated_vertices",
            "loose_edges", "loose_vertices", "non_manifold_edges", "self_intersections",
            "uv_layers", "embedded_recipes", "scale_length", "unit_system", "unit", "actual", "target",
            "tolerance", "deviation"}
_PRIORITY = ("error_code", "error_message", "passed", "verified", "model_status", "status", "blocked",
             "exit_code", "issues", "warnings", "recovery", "advice", "recommended_tool",
             "model_reset", "recovery_needed", "dimensions", "geometry", "metrics", "artifacts",
             "project", "model_parts", "measurement_diagnosis")


def _encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return data


def _finite(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Non-finite JSON number")
    return value


def _read(filename):
    p = Path(filename)
    if p.suffix.lower() != ".json" or p.is_symlink() or not p.is_file():
        raise ValueError("Expected an explicit regular JSON report file")
    with p.open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Report exceeds 64 MiB")
    return (json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique, parse_constant=_finite,
                       parse_float=_finite), hashlib.sha256(raw).hexdigest())


def _child(path, key):
    return path + "/" + str(key).replace("~", "~0").replace("/", "~1")


def _resolve(value, pointer):
    if not pointer:
        return value
    if not pointer.startswith("/") or re.search(r"~(?![01])", pointer):
        raise ValueError("Use an RFC 6901 pointer such as /regions/0")
    for token in pointer[1:].split("/"):
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(value, dict) and key in value:
            value = value[key]
        elif isinstance(value, list) and re.fullmatch("0|[1-9][0-9]{0,9}", key) and int(key) < len(value):
            value = value[int(key)]
        else:
            return _MISSING
    return value


def _preview(value):
    if isinstance(value, (dict, list)):
        return dict(container="array" if isinstance(value, list) else "object", size=len(value))
    if isinstance(value, str) and len(value) > 200:
        return dict(preview=value[:200], length=len(value), truncated=True)
    if type(value) is int and value.bit_length() > 650:
        return dict(number_digits=len(str(abs(value))), truncated=True)
    return value


def _children(data, priority=False):
    if isinstance(data, list):
        yield from enumerate(data)
    elif isinstance(data, dict):
        if priority:
            for key in _PRIORITY:
                if key in data:
                    yield key, data[key]
        for key, value in data.items():
            if not priority or key not in _PRIORITY:
                yield key, value


def _kind(key, inherited):
    label = key.removeprefix("model_")
    if label in _STATUS:
        return "status"
    if label in _ISSUES:
        return "issue"
    if label in _ADVICE:
        return "advice"
    if label in _METRICS or label.endswith(("_mm", "_mm2", "_mm3", "_deg", "_count")):
        return "metric"
    return inherited


def _signals(value, pointer, *, summary=False):
    """Return exact source pointers. A nested check never implies an overall pass."""
    remaining = SCAN_LIMIT if summary else None

    def walk(obj, path, inherited, depth):
        nonlocal remaining
        if remaining is not None:
            if not remaining:
                raise _ScanEnd
            remaining -= 1
        for key, val in _children(obj, summary and depth < 2):
            ptr = _child(path, key)
            if len(ptr) > PAGE_CHARS:
                if summary:
                    raise _ScanEnd
                raise ValueError("Pointer exceeds the page budget. Use --level raw")
            yield from walk(val, ptr, _kind(str(key), inherited), depth + 1)
            if _IMAGE.search(str(key)):
                yield dict(kind="image", pointer=ptr, value=_preview(str(key)))
        if isinstance(obj, (dict, list)):
            return
        # A recommendation ending in e.g. "--spec targets.json" remains advice.
        kind = inherited
        if isinstance(obj, str) and inherited not in ("advice", "status", "issue"):
            if _IMAGE.search(obj):
                kind = "image"
            elif _ARTIFACT.search(obj):
                kind = "artifact"
        if kind:
            yield dict(kind=kind, pointer=path, value=_preview(obj))

    category = None
    for part in pointer.split("/")[1:]:
        category = _kind(part, category)
    yield from walk(value, pointer, category, 0)


class _ScanEnd(Exception):
    pass


def summarize(value):
    """Pure, bounded projection of a standard-library JSON value, with relative pointers."""
    result = {"root": _preview(value), "items": [], "scan_limited": False, "omitted": False}
    buckets = {k: [] for k in ("status", "issue", "advice", "metric", "artifact", "image")}
    try:
        for row in _signals(value, "", summary=True):
            bucket = buckets[row["kind"]]
            if len(row["pointer"]) > 500:
                result["omitted"] = True
                continue
            # A late failed sub-check must not disappear behind a long list of successes.
            failed = (row["kind"] == "status" and row["value"] is False
                      and row["pointer"].endswith(("/passed", "/ok", "/verified", "/model_reset")))
            if failed:
                bucket.insert(0, row)
            else:
                bucket.append(row)
            if len(bucket) > 12:
                bucket.pop()
                result["omitted"] = True
    except _ScanEnd:
        result.update(scan_limited=True, omitted=True)
    # Round robin keeps measurements from displacing errors, advice or artifact references.
    for i in range(12):
        for bucket in buckets.values():
            if len(bucket) > i:
                result["items"].append(bucket[i])
                if len(_encode(result)) > SUMMARY_CHARS:
                    result["items"].pop()
                    result["omitted"] = True
    if isinstance(value, dict):
        result["keys"] = []
        for key in islice(value, 12):
            if len(key) <= 200:
                result["keys"].append(key)
                if len(_encode(result)) > SUMMARY_CHARS:
                    result["keys"].pop()
                    break
        if len(result["keys"]) != len(value):
            result["omitted"] = True
        if len(_encode(result)) > SUMMARY_CHARS:
            del result["keys"]
    return result


def _differences(old, new, path):
    if type(old) is type(new) and isinstance(old, (list, dict)):
        for key, child in _children(new):
            prior = (old.get(key, _MISSING) if isinstance(old, dict)
                     else old[key] if key < len(old) else _MISSING)
            yield from _differences(prior, child, _child(path, key))
        for key, child in _children(old):
            deleted = key not in new if isinstance(new, dict) else key >= len(new)
            if deleted:
                yield dict(change="removed", pointer=_child(path, key), before=_preview(child))
    elif old is _MISSING:
        yield dict(change="added", pointer=path, after=_preview(new))
    elif new is _MISSING:
        yield dict(change="removed", pointer=path, before=_preview(old))
    elif type(old) is not type(new) or old != new:
        yield dict(change="changed", pointer=path, before=_preview(old), after=_preview(new))


def _page(rows, offset, limit):
    page = dict(items=[], offset=offset, next_offset=None)
    for row in islice(rows, offset, None):
        if len(page["items"]) == limit or len(_encode(page)) + len(_encode(row)) > PAGE_CHARS - 32:
            if not page["items"]:
                raise ValueError("Pointer exceeds the page budget. Use --level raw")
            page["next_offset"] = offset + len(page["items"])
            break
        page["items"].append(row)
    return page


def _options(args):
    if not args or len(args) % 2 == 0:
        raise ValueError(USAGE)
    opts = {}
    for name, value in zip(args[1::2], args[2::2]):
        if name in opts or name not in ("--compare", "--level", "--pointer", "--offset", "--limit"):
            raise ValueError(USAGE)
        opts[name] = value
    if opts.get("--level") == "raw" and any(x in opts for x in ("--offset", "--limit", "--compare")):
        raise ValueError("raw is unpaged and cannot be compared")
    level = opts.get("--level", "detail" if "--limit" in opts or "--offset" in opts else "summary")
    if level not in {"summary", "diagnostic", "detail", "raw", "visual"}:
        raise ValueError(USAGE)
    if "--compare" in opts:
        if level not in ("summary", "detail"):
            raise ValueError("Use --compare with summary or detail")
        level = "changes"
    if level == "summary" and ("--offset" in opts or "--limit" in opts):
        raise ValueError("Use --level detail to page through the report")
    offset, limit = opts.get("--offset", "0"), opts.get("--limit", "20")
    if not re.fullmatch("[0-9]{1,10}", offset) or not re.fullmatch("[0-9]{1,3}", limit) or not 1 <= int(limit) <= 100:
        raise ValueError("Use a nonnegative offset and 1–100 items per page")
    return level, opts.get("--pointer", ""), int(offset), int(limit), opts.get("--compare")


def command(args):
    """Read explicit wire JSON first. Decode CLI aliases only at the final output boundary."""
    level, pointer, offset, limit, before = _options(args)
    data, sha = _read(args[0])
    selected = _resolve(data, pointer)
    result = dict(level=level, pointer=pointer, source_sha256=sha)
    if selected is _MISSING and before is None:
        raise ValueError("Pointer not found")
    if level == "changes":
        previous, result["before_sha256"] = _read(before)
        prior = _resolve(previous, pointer)
        if prior is selected is _MISSING:
            raise ValueError("Pointer not found in either report")
        rows = _differences(prior, selected, pointer)
    elif level == "summary":
        result["summary"] = summarize(selected)
    elif level == "raw":
        result["data"] = selected
        # Explicit raw retrieval retains even a legacy ASCII field name exactly.
        # Other alphabets are quoted as JSON text to keep the outer keys ASCII.
        def ascii_fields(value):
            if isinstance(value, dict):
                return all(k.isascii() and ascii_fields(v) for k, v in value.items())
            return not isinstance(value, list) or all(map(ascii_fields, value))

        if ascii_fields(selected):
            return json_io.RawReport(result), 0
        result["data_encoding"] = "json-text"
        result["data"] = json.dumps(selected, ensure_ascii=True, separators=(",", ":"))
    elif level == "detail":
        if isinstance(selected, (list, dict)):
            rows = (dict(pointer=_child(pointer, k), value=_preview(v)) for k, v in _children(selected))
        else:
            rows = [dict(pointer=pointer, value=_preview(selected))]
    else:
        rows = _signals(selected, pointer)
        if level == "visual":
            rows = (row for row in rows if row["kind"] == "image")
            result["references_only"] = True
    if level not in ("summary", "raw"):
        result.update(_page(rows, offset, limit))
    if level != "raw" and len(_encode(result)) > PAGE_CHARS + 512:
        raise ValueError("Pointer exceeds the page budget. Use --level raw")
    return json_io.loads(_encode(result)), 0
