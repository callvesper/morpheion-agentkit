"""Read only the paths supplied by the caller. Never follow paths embedded in a report."""

from morpheion_core import json_io as json
import sys
from pathlib import Path

from diagnosis import diagnose, example, schema
from morpheion_core.core import check
from storage import canonical
from tool_index import NEXT


def guide():
    from measurement_readers import READERS

    return {
        "intent": ["plan --intent-schema", "plan --from-spec checks.json", "plan --intent intent.json", "plan --recipe geometry.json --stage refine", "help --capabilities --category topology"],
        "实测入口": [
            "plan --report report.json [--report more.json] [--verbose]",
            "plan --report audit.json --sample NAME",
            "plan --input measurements.json",
            "plan --example | ./cli plan -",
            "plan --schema",
        ],
        "说明文件": "diagnosis.md",
        "报告类型": sorted({kind for kind, _, _ in READERS}),
        "按命令支持": NEXT,
        "工具查询": "help --index WORD",
        "直接诊断": "受支持的测量命令末尾可加 --next。测量报告和退出码保留。",
        "说明": "优先用真实测量。文字主题仅供选择首测入口，样例和自测不代表模型通过。",
    }


def read(arg):
    def unique(entries):
        check(len(dict(entries)) == len(entries), "重复的 JSON 字段")
        return dict(entries)

    if arg == "-":
        raw = sys.stdin.read()
    elif arg.lstrip().startswith("{"):
        raw = arg
    else:
        path = Path(arg)
        check(path.suffix.lower() != ".blend", "工程网格请用 surface-scan MODEL.blend --object NAME")
        check(path.is_file(), "测量报告应为显式 JSON 文件")
        raw = path.read_text("utf-8-sig")
    obj = json.loads(raw, object_pairs_hook=unique)
    canonical(obj)
    return obj


def command(args):
    if args == ["--schema"]:
        return schema(), 0
    if args == ["--example"]:
        return example(), 0
    sources = []
    sample = None
    verbose = False
    it = iter(args)
    for arg in it:
        if arg == "--verbose" and not verbose:
            verbose = True
        elif arg == "--sample" and sample is None:
            sample = next(it, None)
            check(sample and not sample.startswith("--"), "需要样本名")
        elif arg in ("--input", "--report"):
            data = next(it, None)
            check(data and not data.startswith("--"), "请指定报告文件或标准输入 -")
            sources.append(data)
        elif arg == "-" or arg.lstrip().startswith("{"):
            sources.append(arg)
        else:
            raise ValueError("plan --report report.json [--sample NAME] [--verbose] 或 plan --schema")
    check(sources and sources.count("-") <= 1, "需要一份或多份量测，标准输入最多一次")
    return diagnose([read(arg) for arg in sources], verbose, sample), 0


def with_next(name, args, run):
    check(
        name in NEXT
        and (name != "inspect" or (args[:1] == ["--delivery"] and "--example" not in args and "--list" not in args))
        and args.count("--next") == 1,
        "此命令不支持 --next，请查 help plan",
    )
    args.remove("--next")
    # Observe full in-memory evidence once. Keep the normal short response on stdout.
    compact = "--verbose" not in args and (
        (name in ("overlap", "joint", "flex") and ("--audit" in args or "--preflight" in args))
        or (name == "preview" and "--rank" in args)
        or (name == "relay" and "--coupled" in args)
        or (name == "protect" and "--capture" not in args and "--example" not in args)
    )
    raw, status = run([name, *args, *(["--verbose"] if compact else [])])
    result = annotate(raw)
    if compact and isinstance(raw, dict):
        if name == "preview":
            result = {k: result[k] for k in ("结果", "排序统计", "耗时秒", "实测诊断")}
        elif name == "relay":
            for key in ("solve", "observations", "attribution", "settings"):
                result.pop(key, None)
        elif name == "protect":
            keep = ("结论", "有响应姿势", "拦截姿势", "有提示姿势", "目标联动姿势", "实测诊断")
            result = {k: result[k] for k in keep if k in result}
            result.update(姿势数=len(raw["姿势"]), 审阅=str(Path(args[1]) / "index.html"))
            shaded = sum("着色" in row for row in raw["姿势"])
            if shaded:
                result["着色姿势"] = shaded
        else:
            from overlap_audit import summary

            result = summary(result)
    return result, status


def annotate(data):
    """An unsupported report must not swallow an otherwise successful tool result."""
    if not isinstance(data, dict):
        return data
    try:
        result = diagnose([data])
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, AttributeError):
        result = {"模式": "缺少可用报告", "只诊断": True, "查阅": "plan --schema"}
    return {**data, "实测诊断": result}
