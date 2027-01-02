"""Isolated argv adapter for the local CLI. Only invoked by the preset's DSH bash tool."""

import contextlib
from functools import cache
import runpy
import hashlib
import json as wire
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path.cwd().resolve()
RUNTIME = Path(__file__).resolve().parent / "runtime"
CLI = RUNTIME / "studio/cli"
sys.path.insert(0, str(CLI.parent))
from morpheion_core import json_io as json
import task_evidence
import visual_evidence
from report_view import summarize
exclusive = runpy.run_path(str(CLI.parent / "file_lock.py"))["exclusive"]
HOME = ROOT / ".work/morpheion-agentkit-dsh"
LIMIT = 5900
DELIVERY_CATEGORIES = {"delivery", "topology", "dimensional_accuracy", "assembly_relation"}
VISUAL = "visual_comparison"
VISUAL_COMMAND = "views --quick model.blend --reference before.blend --gray --output comparison"


def needs_target(item):
    return bool(item.get("region") and item.get("category") in DELIVERY_CATEGORIES
                and not item.get("target"))


def next_step(item):
    if needs_target(item):
        return "请用 plan 的 from_spec 或 checks[].target 明确对象和指标，再按新编号关联冷开回执。"
    if item["category"] == VISUAL:
        return VISUAL_COMMAND
    return task_evidence.NEXT.get(item["category"], item["入口"])



def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def dump(data):
    return json.public_dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def runtime():
    """Materialize only trusted, byte-matched distribution members in the writable workspace."""
    manifest = json.loads((RUNTIME / "manifest.json").read_bytes())
    files = manifest["files"]
    tag = manifest["archive"]
    check(re.fullmatch("[0-9a-f]{64}", tag) and "cli" in files, "发行包摘要异常")
    folder = HOME / (".studio-" + tag[:20])
    create(HOME)
    check(not folder.is_symlink(), "运行目录异常")
    check(all(not Path(x).is_absolute() and ".." not in Path(x).parts for x in files), "发行包目录异常")
    if not folder.exists():
        with tempfile.TemporaryDirectory(dir=HOME) as td:
            stage = Path(td) / "runtime"
            for rel in files:
                dest = stage / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(CLI.parent / rel, dest)
                dest.chmod(0o700 if dest.name == "cli" or dest.suffix == ".sh" else 0o600)
            try:
                stage.rename(folder)
            except OSError:
                if not folder.is_dir():
                    raise
    for rel, expected in files.items():
        file = folder / rel
        check(file.is_file() and file.resolve() == file and hashlib.sha256(file.read_bytes()).hexdigest() == expected,
              "运行副本与发行包不符 " + rel)
    return folder / "cli"


class CommandFailure(ValueError):
    def __init__(self, data):
        super().__init__(data["错误"])
        self.report = data


def command(argv, stdin=None, *, worker=False):
    check(argv and all(isinstance(x, str) and "\0" not in x for x in argv), "请逐项给出命令与参数")
    env = {**os.environ, "OPENBLAS_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    # Share counts across runtime versions, never across workspaces.
    log = HOME / ".activity"
    env["MORPHEION_AGENTKIT_LOG_DIR"] = str(log)
    if env.get("MORPHEION_AGENTKIT_LOG") != "0" and argv[0] != "audit" and "--log" not in argv:
        create(HOME)
    check(not log.is_symlink(), "日志目录异常")
    local_cli = runtime() if worker else CLI
    check(local_cli.is_file(), "缺少插件运行文件，请重新安装造型台组合包")
    entry = local_cli.with_name("runtime_paths.py")
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", str(entry), *argv],
                       input=stdin or "", encoding="utf-8", capture_output=True, env=env)
    try:
        if argv[:2]==["generate","character"] and p.returncode in (0,2):
            data = json.RawReport(wire.loads(p.stdout))
        elif (argv[0] == "report" and p.returncode == 0
                and any(a == "--level" and b == "raw" for a, b in zip(argv, argv[1:]))):
            data = json.RawReport(wire.loads(p.stdout))
        else:
            data = json.loads(p.stdout)
    except ValueError as exc:
        if p.returncode == 0 and "--source" in argv and p.stdout.strip():
            return 0, p.stdout, p.stdout
        detail = (p.stderr or p.stdout or "无输出").strip()[-500:]
        raise CommandFailure(dict(错误=f"造型台未返回有效 JSON，进程码 {p.returncode}。{detail}",
                                  error_code="CLI_INVALID_RECEIPT", process_exit_code=p.returncode)) from exc
    if data is None:
        raise CommandFailure(dict(错误="造型台返回了空值", error_code="CLI_INVALID_RECEIPT",
                                  process_exit_code=p.returncode))
    if p.returncode not in (0, 2):
        if isinstance(data, dict) and "错误" in data:
            raise CommandFailure({"error_code": "CLI_FAILED", **data})
        raise CommandFailure(dict(错误="造型台命令失败 " + str(data)[:700], error_code="CLI_FAILED",
                                  process_exit_code=p.returncode))
    return p.returncode, data, p.stdout


CHARACTER_TERMS = frozenset("原画 原画拟合 自动拟合 角色 角色生成 角色建模 全身 全身反求 全身拟合 独立眼口拓扑 眼口拓扑 眼睑 眼球 口腔 "
                            "微笑 张嘴 眨眼 形态键 表情 表情键 嘴角 牙齿 站姿 角色素体 正侧面 身体轮廓 头身接缝 颈圈 "
                            "character shape keys blink mouth_open smile glb --body-front --body-side --draft".split())
SURFACE_TERMS = frozenset("曲面 光顺 曲面折痕 曲率 折痕 曲率图 斑马纹 curvature zebra crease heatmap smoothness inspect_surface.scan".split())
HEAD_TERMS = frozenset("头坯 底坯 脸型 头模 颅面 参数化头坯 参数化 脸型预设 head parametric "
                       "标尺 下颌联动 颏底 截面反求 头坯反求 头部拟合 尺寸拟合 轮廓对照 --jaw-follow --fit-view --fit --fit-tolerance --fit-steps "
                       "耳型 耳朵 耳根 耳廓 精灵耳 横展耳 飞机耳 自定义轮廓 ear ears elf airplane horizontal "
                       "五官 分组 开关 眼睛 鼻子 嘴巴 --list-ears --ear-preset --ear-outline --features".split())


def search(args):
    word = args.get("query", "").strip()
    options = ("category", "tool", "group", "input", "offset", "limit")
    if args.get("capabilities") or any(k in args for k in options):
        check(not word and not args.get("help"), "能力目录筛选与 query/help 分开使用")
        argv = ["help", "--capabilities"]
        for k in options:
            if k in args:
                argv.extend(["--" + k, str(args[k])])
    elif args.get("help") and word and all(term in CHARACTER_TERMS for term in word.casefold().split()):
        argv = ["help","generate character"]
    elif args.get("help") and word and all(term in SURFACE_TERMS for term in word.casefold().split()):
        argv = ["help", "--index", word] if len(word.split()) > 1 else ["help", "surface-scan"]
    elif args.get("help") and word and word.casefold() != "head" and all(
        term in HEAD_TERMS for term in word.casefold().split()
    ):
        argv = ["help", "generate head"]
    elif args.get("help"):
        check(word == "版本" or re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]*(?: +(?:--)?[a-zA-Z][a-zA-Z0-9_-]*)*", word),
              "请给命令或已登记的专项名称，例如 inspect --delivery。关键词查询请去掉 help。")
        # One inert help argument. The CLI owns the registry and its NumPy environment.
        argv = ["help", word]
    else:
        argv = ["help", "--index", *([word] if word else [])]
    if args.get("verbose"):
        argv.append("--verbose")
    result = command(argv)[1]
    if isinstance(result, dict) and result.get("topic") == "blender":
        result["search_examples"] = [{"query": "status", "help": True}, {"query": "plugins", "help": True},
                                     {"capabilities": True, "input": "blend"}]
    if isinstance(result, dict) and result.get("topic") == "version":
        result["build_id"] = build_identity()
    return result


def local(raw):
    check(isinstance(raw, str) and raw.strip(), "路径为空")
    path = (ROOT / raw).resolve()
    check(path.is_relative_to(ROOT) and path != ROOT, "请选择工作区内的路径")
    return path


def proof(raw):
    path = local(raw)
    check(path.is_file(), f"证据文件不存在 {raw}")
    with path.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    return {"文件": str(path.relative_to(ROOT)), "sha256": digest}


def changed(record):
    try:
        return proof(record["文件"]) != record
    except (OSError, ValueError):
        return True


def workspace(task):
    check(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", task), "任务 ID 限英文、数字和连字符、下划线")
    folder = HOME / task
    for path in (HOME.parent, HOME, folder):
        check(not path.is_symlink(), "任务目录不可为符号链接")
    return folder


def create(folder):
    for path in (HOME.parent, HOME, folder):
        path.mkdir(exist_ok=True, mode=0o700)
        check(not path.is_symlink(), "任务目录发生变化")
    try:
        with (HOME / ".gitignore").open("x") as stream:
            stream.write("*\n")
    except FileExistsError:
        pass


@contextlib.contextmanager
def edit(folder, *, new=False):
    create(folder)
    path = folder / "task.json"
    with exclusive(folder, directory=True, wait=True):
        check(not path.is_symlink(), "清单路径异常")
        if path.exists():
            doc = json.loads(path.read_text("utf-8"))
            check(doc["版本"] == 1 and doc["任务"] == folder.name, "任务清单不匹配")
        else:
            check(new, "任务不存在，请先调用 morpheion_agentkit_plan")
            doc = {"版本": 1, "任务": folder.name, "项目": [], "基线": None}
        yield doc
        doc["更新"] = time.time_ns()
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            stage = Path(tmp) / "state"
            stage.write_text(dump(doc), encoding="utf-8")
            stage.replace(path)


def fresh(doc):
    check(not doc["基线"] or not changed(doc["基线"]), "基线已变或不可读，请复核来源并另开任务")


def measurement_state(item, cache, stale=False):
    """Refresh report, inputs and optional human evidence once per distinct file."""
    attempt = item.get("实测", {})
    records = list(item.get("证据", []))
    modified = []
    if item.get("planned_spec"):
        records.append(item["planned_spec"])
    if attempt:
        records += [attempt["报告"], *attempt.get("input_files", []), *attempt.get("artifact_files", [])]
        if "output_file" in attempt:
            records.append(attempt["output_file"])
    for record in records:
        key = (record["文件"], record["sha256"])
        if key not in cache:
            cache[key] = changed(record)
        if cache[key] and key[0] not in modified:
            modified.append(key[0])
    incompatible = (bool(attempt) and (item.get("category") in DELIVERY_CATEGORIES
                    or item.get("category") == VISUAL) and attempt.get("build_id") != build_identity())
    revoked = bool(attempt.get("superseded"))
    stale = stale or bool(modified) or incompatible or revoked
    patch = {"状态": "需复核" if stale else item["状态"]}
    if modified:
        patch["changed_files"] = modified[:6]
    if "category" in item:
        gaps = list(attempt.get("missing_evidence", []))
        if not attempt:
            gaps = ["linked_measurement", *item.get("required_evidence", [])]
        elif attempt.get("退出码") != 0:
            gaps.append("successful_execution")
        if incompatible:
            gaps.append("current_tool_build")
        if revoked:
            gaps.append("superseded_by_failed_check")
        if modified or (stale and not (incompatible or revoked)):
            gaps.append("unchanged_inputs_and_report")
        if item.get("review_reset"):
            gaps.append("new_measurement")
        if item.get("region") and not item.get("target"):
            patch["unverified_region"] = item["region"]
        if needs_target(item):
            gaps.insert(0, "structured_target_required")
            if patch["状态"] == "已复测":
                patch["状态"] = "需复核"
        if item["category"] == VISUAL and attempt:
            patch["review_images"] = [p["文件"] for p in attempt.get("artifact_files", [])[1:]]
            patch["visual_review_required"] = patch["状态"] != "已复测"
        if not stale and "criteria_met" in attempt:
            patch["criteria_met"] = attempt["criteria_met"]
        if item.get("scope", {}).get("约束"):
            patch["unverified_constraints"] = item["scope"]["约束"]
        if gaps:
            patch.update(missing_evidence=list(dict.fromkeys(gaps))[:12], next_action=next_step(item))
            if "multiple_directions" in gaps:
                patch["next_action"] = "用 --reference 对照至少两个方向，如 --angles [[0,0],[-90,0]]"
        patch["eligible"] = not gaps
    return patch


def item_view(item, cache, stale=False):
    """Recovery view. The task file keeps full hashes and all auxiliary attempts."""
    if "category" in item:
        row = {k: item[k] for k in ("id", "问题", "入口", "category", "region", "target", "scope", "说明") if k in item}
        if attempt := item.get("实测"):
            row.update(完整结果=attempt["报告"]["文件"], report_sha256=attempt["报告"]["sha256"],
                       退出码=attempt["退出码"], input_files=attempt.get("input_files", []))
            if "output_file" in attempt:
                row["输出"] = attempt["output_file"]["文件"]
    else:
        row = item.copy()
    row.update(measurement_state(item, cache, stale))
    return row


def plan(args, folder):
    query = args.get("query", "").strip()
    check(len(query) <= 2000 and not query.startswith(("-", "{")), "请使用短问题，诊断报告用 morpheion_agentkit_diagnose")
    flat = {k: args[k] for k in ("checks", "goal", "symptoms", "约束", "poses", "inputs", "region", "tool", "object_type", "stage")
            if k in args}
    planned_spec = None
    structured = "intent" in args or bool(flat) or "from_spec" in args
    if structured:
        check(not ("intent" in args and flat), "请在 intent 内或顶层指定完整检查目标，不可混用")
        intent = args.get("intent", flat)
        check(type(intent) is dict, "intent 必须是对象")
        if "from_spec" in args:
            check(args.keys() <= {"from_spec", "task", "baseline", "preview"},
                  "from_spec 请单独使用，可附 task、baseline 或 preview")
            planned_spec = proof(args["from_spec"])
            data = command(["plan", "--from-spec", str(local(args["from_spec"]))])[1]
            check(data["planned_spec_sha256"] == planned_spec["sha256"] and not changed(planned_spec),
                  "规划期间验收规格发生变化")
        else:
            data = command(["plan", "--intent", dump(intent)])[1]
        if args.get("preview"):
            return data
        check(planned_spec or intent.get("checks"), "建项请在 checks 逐项提供 category。仅按工具或症状查询可用 preview")
        scope = {k: intent[k] for k in ("goal", "symptoms", "约束", "poses", "inputs", "object_type", "stage") if intent.get(k)}
        steps = []
        for entry in data.get("entries", []):
            steps.append({"category": entry["category"], "scope": scope, "入口": entry["命令模板"],
                          "复查": task_evidence.NEXT.get(entry["category"], entry["命令模板"]),
                          "required_evidence": entry["required_evidence"],
                          "target": entry.get("target"), "region": entry.get("region") or intent.get("region")})
        check(steps, "结构化规划未返回检查项，请核对 checks")
    else:
        check(query, "需要 query、checks 或 intent")
        data = command(["plan", query])[1]
        if args.get("preview"):
            return data
        steps = data.get("待查", []).copy()
        for n in data.get("未识别子句", []):
            steps.append({"入口": "待澄清", "复查": "确认范围或用 morpheion_agentkit_search 查询", "子句": [n]})
        if not steps:
            steps.append({"入口": data.get("编辑入口", "待澄清"),
                          "复查": data.get("复查", data.get("缺少", "核对实际输入"))})
    with edit(folder, new=True) as doc:
        if "baseline" in args:
            baseline = proof(args["baseline"])
            check(not doc["项目"] or baseline == doc["基线"], "已建清单不可更换基线，请另开任务")
            doc["基线"] = baseline
        fresh(doc)
        found, cache = [], {}
        for step in steps:
            problem = query or step["scope"].get("goal") or step["category"]
            for clause in step.get("子句") or [None]:
                item = next(
                    (
                        r
                        for r in doc["项目"]
                        if r["问题"] == problem and r["入口"] == step["入口"] and r["子句"] == clause
                        and r.get("category") == step.get("category") and r.get("region") == step.get("region")
                        and r.get("scope") == step.get("scope") and r.get("target") == step.get("target")
                        and r.get("planned_spec") == planned_spec
                    ),
                    None,
                )
                if item is None:
                    item = {
                        "id": f"F{len(doc['项目']) + 1}",
                        "问题": problem,
                        "子句": clause,
                        "入口": step["入口"],
                        "复查": step["复查"],
                        "状态": "待查",
                    }
                    if structured:
                        item.update(category=step["category"], required_evidence=step["required_evidence"],
                                    region=step["region"], scope=scope)
                        if step.get("target"):
                            item["target"] = step["target"]
                        if planned_spec:
                            item["planned_spec"] = planned_spec
                    doc["项目"].append(item)
                summary = {k: item[k] for k in ("id", "子句", "入口", "category", "region", "target") if k in item}
                summary.update(measurement_state(item, cache))
                if summary not in found:
                    found.append(summary)
        out = {"任务": folder.name, "本次": found, "累计": len(doc["项目"]),
               "model_plan" if structured else "规划": data}
        if planned_spec:
            check(not changed(planned_spec), "登记期间验收规格发生变化")
            ids = [row["id"] for row in found]
            size = data["batch_size"]
            batches = [ids[i:i + size] for i in range(0, len(ids), size)]
            out.update(planned_spec_sha256=planned_spec["sha256"], check_count=len(ids),
                       batch_size=size, batch_count=len(batches), item_batches=batches,
                       next_action="用原规格 inspect --delivery 加 bind_spec:true 一次关联全部项。已有同任务回执用 reuse_report 加 bind_spec:true。")
        return out


def status(folder, args):
    path = folder / "task.json"
    check(not path.is_symlink(), "清单路径异常")
    out = {"任务": folder.name, "已建清单": path.is_file(), "验收": 0}
    if path.exists():
        doc = json.loads(path.read_text("utf-8"))
        check(doc["版本"] == 1 and doc["任务"] == folder.name, "任务清单不匹配")
        page = args.get("page", 1)
        check(1 <= page <= max(1, (len(doc["项目"]) + 5) // 6), "页码超出范围")
        stale = bool(doc["基线"] and changed(doc["基线"]))
        rows, cache = [], {}
        for item in doc["项目"]:
            row = item_view(item, cache, stale)
            row["问题"] = row["问题"][:160]
            rows.append(row)
        out.update(
            基线=doc["基线"],
            基线已变=stale,
            总项数=len(rows),
            页码=page,
            未结=[r["id"] for r in rows if r["状态"] not in ("已复测", "不适用")],
            项目=rows[(page - 1) * 6 : page * 6],
            清单=str(path.relative_to(ROOT)),
            说明="已复测为记录者的判断，证据摘要用于检查变化。未代替观感、连续动作或人工验收。",
        )
        if doc.get("receipts"):
            out["recent_reports"] = [r["报告"]["文件"] for r in doc["receipts"][-3:]]
    if args.get("recent") and HOME.exists():
        known = []
        for folder in HOME.iterdir():
            if folder.is_symlink() or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", folder.name):
                continue
            saved = folder / "task.json"
            if not saved.is_symlink() and saved.is_file():
                known.append((saved.stat().st_mtime_ns, folder.name))
        out["最近任务"] = [name for _, name in sorted(known, reverse=True)[:10]]
    if args.get("logs"):
        out["本机活动"] = command(["status", "--log", "--days", "2"], worker=True)[1]
    return out


def find_item(doc, code):
    item = next((row for row in doc["项目"] if row["id"] == code), None)
    check(item is not None, "没有该待查项，请核对 task 和 item")
    return item


def review(folder, args):
    state, note = args["state"], args["note"].strip()
    check(0 < len(note) <= 500, "请用 500 字以内说明复核依据或未覆盖项")
    check(state in ("待查", "已复测", "未通过", "未覆盖", "不适用"), "复核状态无效")
    with edit(folder) as doc:
        fresh(doc)
        item = find_item(doc, args["item"])
        refs = args.get("evidence", [])
        limit = 10 if item.get("category") == VISUAL else 6
        check(type(refs) is list and len(refs) <= limit, f"单项最多 {limit} 份文件")
        evidence, gaps = [], []
        for path in refs:
            try:
                evidence.append(proof(path))
            except (ValueError, OSError):
                if state != "已复测" or "category" not in item:
                    raise
                gaps.append("readable_evidence_file")
        cache = {}
        if state == "已复测":
            if (item.get("category") in DELIVERY_CATEGORIES and not item.get("实测")
                    and not item.get("review_reset")):
                # An unlinked adapter execution can be cited directly. No file imports.
                for receipt in reversed(doc.get("receipts", [])):
                    if any(ref in (receipt["报告"], receipt.get("output_file")) for ref in evidence):
                        reuse(doc, [item], receipt["报告"]["文件"])
                        break
            attempt = item.get("实测")
            current = measurement_state(item, cache)
            if "category" in item:
                gaps.extend(current.get("missing_evidence", []))
                if not attempt or not any(p in (attempt["报告"], attempt.get("output_file")) for p in evidence):
                    gaps.append("linked_report_path")
                if item["category"] == VISUAL and attempt and current["eligible"]:
                    images = attempt.get("artifact_files", [])[1:]
                    if not images or any(p not in evidence for p in images):
                        gaps.append("review_images")
                if gaps:
                    next_action = current.get("next_action", "引用 status 中该项的 full_result，并核对附加证据")
                    if "review_images" in gaps:
                        next_action = "逐张查看 status 中的 review_images，与回执一起引用并在 note 写明观察。"
                    raise CommandFailure({"错误": "本项实测证据不足，请先补测并引用对应回执",
                                          "error_code": "INCOMPLETE_EVIDENCE", "missing_evidence": list(dict.fromkeys(gaps)),
                                          "next_action": next_action})
            check(evidence, "已复测需提供证据文件")
            check(current["状态"] != "需复核", "原有实测或证据已改变，请先重新测量")
            check(
                attempt
                and attempt["退出码"] == 0
                and not attempt.get("待处理")
                and not changed(attempt["报告"]),
                "需要此项成功且未过期的实测报告。试片和诊断不能清除拦截。",
            )
            check(item["入口"] != "待澄清", "先澄清未知问题")
            if attempt["报告"] not in evidence:
                evidence.append(attempt["报告"])
        if "category" in item and state != "已复测":
            item["review_reset"] = True
            item["reset_ns"] = time.time_ns()
        item.update(状态=state, 说明=note, 证据=evidence)
        return {"任务": folder.name, "项目": item_view(item, cache), "验收": 0}


def save_result(folder, raw):
    create(folder)
    path = folder / f"report-{time.time_ns()}.json"
    with path.open("x", encoding="utf-8", newline="") as f:
        f.write(raw)
    return str(path.relative_to(ROOT))


def bind_checks(items, argv, data, record, sources):
    """A single execution may have independent evidence gaps for each linked check."""
    if sources:
        check(not any(map(changed, sources)), "实测期间输入已变，未绑定结果")
    observations = data
    artifacts = []
    if sources and argv[0] == "sections":
        result = proof(str(Path(argv[2]) / "sections.json"))
        observations = json.loads(local(result["文件"]).read_bytes())
        artifacts.append(result)
    if sources and argv[:2] == ["detail", "--surface"] and "--output" in argv:
        folder = Path(argv[argv.index("--output") + 1])
        trial = proof(str(folder / "trial.npz"))
        check(trial["sha256"] == data.get("试形摘要"), "试形文件与工具回执不一致")
        artifacts.extend([trial, proof(str(folder / "result.json"))])
    coverage = task_evidence.assess(argv, observations, sources)
    if argv[:2] == ["views", "--quick"] and any(i["category"] == VISUAL for i in items):
        missing, artifacts = visual_evidence.assess(argv, data, sources, proof)
        coverage[VISUAL] = missing
    record["input_files"] = sources
    record["build_id"] = build_identity()
    if artifacts:
        record["artifact_files"] = artifacts
    cache = {(p["文件"], p["sha256"]): False for p in sources}
    bindings = []
    for row in items:
        category = row["category"]
        if category in coverage:
            gaps = list(coverage[category])
            if category == "deformation":
                poses = observations.get("设置", {}).get("姿势", [])
                gaps.extend("poses." + p for p in row["scope"].get("poses", []) if p not in poses)
            details = {}
            if argv[:2] == ["inspect", "--delivery"]:
                if "target" in row:
                    gaps = task_evidence.target_gaps(category, json.external(row["target"]),
                                                      observations, sources, coverage=coverage)
                elif needs_target(row):
                    gaps.append("structured_target_required")
                if row.get("planned_spec") and row["planned_spec"] != sources[1]:
                    gaps.append("planned_spec_mismatch")
                # Record which individual criteria held even if a different
                # part of this same check blocked the combined receipt.
                details["criteria_met"] = not gaps
                if record["退出码"] or data.get("通过") is not True or data.get("issues") != []:
                    gaps.append("combined_check_failed")
            if "实测诊断" in data and data["实测诊断"].get("阶段") != "复查":
                gaps.append("resolve_diagnostic")
            failed = record["退出码"] and not details.get("criteria_met")
            row.update(实测=dict(record, missing_evidence=gaps, **details),
                       状态="未通过" if failed else "待查", 证据=[])
            row.pop("说明", None)
            row.pop("review_reset", None)
        else:
            kind = record["类别"]
            row["关联" if kind == "执行" else kind] = record
        bindings.append(dict(id=row["id"], category=category, linked=category in coverage,
                             **measurement_state(row, cache)))
    return bindings


@cache
def build_identity():
    return hashlib.sha256((RUNTIME / "manifest.json").read_bytes() + Path(__file__).read_bytes()).hexdigest()


def receipt_record(out, argv, raw):
    report = proof(out["完整结果"])
    check(report["sha256"] == hashlib.sha256(raw.encode("utf-8")).hexdigest(),
          "保存的回执与本次命令输出不一致")
    record = {"退出码": out["退出码"], "命令": argv[0], "类别": out["类别"], "报告": report}
    if "输出" in out:
        record["output_file"] = proof(out["输出"])
        check(record["output_file"]["sha256"] == report["sha256"], "输出与实测回执不一致")
    return record


def remember(doc, record, argv, sources, data):
    """Register only complete, passing adapter-owned cold reads from this task."""
    check(not any(map(changed, sources)), "实测期间输入已变，不能保留实测回执")
    saved = doc.setdefault("receipts", [])
    # A failed recheck supersedes an earlier pass for the same pair of files.
    record["issued_ns"] = time.time_ns()
    if (record["退出码"] or data.get("通过") is not True or data.get("issues") != []
            or data.get("cold_open") is not True):
        saved[:] = [r for r in saved if r["input_files"] != sources]
        for item in doc["项目"]:
            old = item.get("实测", {})
            if item.get("category") in DELIVERY_CATEGORIES and old.get("input_files") == sources:
                old["superseded"] = True
        return
    public = json.external(data)
    check([public.get("model_sha256"), public.get("spec_sha256")] == [f["sha256"] for f in sources],
          "回执与实测输入不一致")
    saved.append(dict(record, measured_argv=argv, input_files=sources, build_id=build_identity(),
                      task_baseline=doc["基线"]))


def spec_items(doc, source):
    rows = [i for i in doc["项目"] if i.get("planned_spec") == source and i.get("category") in DELIVERY_CATEGORIES]
    if not rows:
        raise CommandFailure({"错误": "本任务未登记该路径和摘要的完整规格，请先用 from_spec 规划。",
                              "error_code": "SPEC_PLAN_REQUIRED"})
    return rows


def binding_summary(bindings):
    count = len(bindings)
    eligible = sum(bool(b.get("eligible") and b.get("linked")) for b in bindings)
    return dict(requested_count=count, linked_count=sum(bool(b.get("linked")) for b in bindings),
                eligible_count=eligible, incomplete_count=count - eligible, all_eligible=eligible == count,
                incomplete_ids=[b["id"] for b in bindings if not b.get("linked") or not b.get("eligible")][:8])


def reuse(doc, items, path):
    """Reassess one known receipt, never execute user-supplied report content."""
    fresh(doc)
    ref = proof(path)
    receipt = next((r for r in reversed(doc.get("receipts", []))
                    if ref in (r["报告"], r.get("output_file"))), None)
    if not receipt:
        raise CommandFailure({"错误": "该文件不是本任务登记的成功冷开回执，或内容已变。请重新测量。",
                              "error_code": "UNREGISTERED_RECEIPT"})
    argv = receipt["measured_argv"]
    sources = receipt["input_files"]
    report = receipt["报告"]
    check(receipt["build_id"] == build_identity() and receipt["task_baseline"] == doc["基线"]
          and argv[:2] == ["inspect", "--delivery"] and len(sources) == 2
          and task_evidence.inputs(argv, proof) == sources
          and not changed(report) and ("output_file" not in receipt or not changed(receipt["output_file"])),
          "工具、基线、输入、另存结果或回执已变，请重新测量")
    if items is None:
        items = spec_items(doc, sources[1])
    check(all(i.get("category") in DELIVERY_CATEGORIES for i in items),
          "仅可复用独立冷开的尺寸、拓扑、零件关系或交付回执")
    raw = local(report["文件"]).read_bytes()
    check(hashlib.sha256(raw).hexdigest() == report["sha256"], "读取期间回执改变")
    data = json.loads(raw)
    check(not receipt["退出码"] and data.get("通过") is True and data.get("issues") == [],
          "仅可复用通过的完整检查")
    for item in items:
        check(receipt["issued_ns"] > item.get("reset_ns", 0) and
              (not item.get("review_reset") or "reset_ns" in item), "此项已重置，需使用重置后的新测量")
        check(not item.get("实测") or item["实测"].get("issued_ns", 0) <= receipt["issued_ns"],
              "不能用旧回执替换较新的实测")
    # Validate all requested targets on this receipt before updating any task item.
    trials = [i.copy() for i in items]
    bindings = bind_checks(trials, argv, data, receipt.copy(), sources)
    cache = {}
    for row, trial, binding in zip(items, trials, bindings):
        if binding["eligible"]:
            if row.get("实测", {}).get("报告") != report:
                row.clear()
                row.update(trial)
            else:
                binding.update(measurement_state(row, cache))
        else:
            binding["linked"] = False
    counts = binding_summary(bindings)
    return {"任务": doc["任务"], "完整结果": report["文件"], "退出码": 0, "验收": 0,
            "reused": bool(counts["linked_count"]), "binding_summary": counts, "bindings": bindings}


def requested_items(args):
    check(not ("item" in args and "items" in args), "item 与 items 二选一")
    ids = args.get("items", [args["item"]] if "item" in args else [])
    if "item" in args or "items" in args:
        check(type(ids) is list and 1 <= len(ids) <= 32 and all(isinstance(i, str) for i in ids)
              and len(set(ids)) == len(ids), "请指定不同的待查项")
    return ids


def _head_request(args):
    from head_workflow import request_argv

    public = json.external(args)
    outer = {k: public.pop(k) for k in ("task", "item", "items", "output", "summary") if k in public}
    argv = request_argv(public)
    if "export" in public:
        path = local(public["export"])
        check(not path.is_relative_to(HOME), "请将模型导出到工作区，不能写入工具缓存")
    if "fit_view" in public:
        path = local(public["fit_view"])
        check(not path.is_relative_to(HOME), "请将拟合页写到工作区，不能写入工具缓存")
    if "summary" not in outer:
        outer["summary"] = not public.get("verbose", False)
    return dict(json.loads(wire.dumps(outer)), argv=argv)


def execute(folder, args, diagnose=False):
    if not diagnose and any(k in args for k in ("action", "标识", "adjust", "params", "type", "export", "fit", "fit_view")):
        args = _head_request(args)
    ids = requested_items(args)
    whole = args.get("bind_spec", False)
    check(type(whole) is bool and not (whole and (ids or diagnose)), "bind_spec 不可与 item、items 或诊断混用")
    if not diagnose and "reuse_report" in args:
        check((ids or whole) and args.keys() <= {"task", "item", "items", "bind_spec", "reuse_report"},
              "reuse_report 需要 item、items 或 bind_spec，不能同时指定命令、输入或另存路径")
        with edit(folder) as doc:
            return reuse(doc, None if whole else [find_item(doc, i) for i in ids], args["reuse_report"])
    if diagnose:
        files = args.get("reports", [])
        text = args.get("measurements")
        check(bool(files) != bool(text), "仅诊断已有报告，reports 与 measurements 选一项。网格扫描用 execute 的 surface-scan")
        argv = ["report-diagnose"]
        for path in files:
            argv.extend(["--report", str(local(path))])
        if text:
            check(text.lstrip().startswith("{"), "measurements 应为 JSON 对象文本")
            argv.extend(["--input", text])
        if args.get("sample"):
            argv.extend(["--sample", args["sample"]])
        if args.get("verbose"):
            argv.append("--verbose")
    else:
        argv = args["argv"]
        check(argv and re.fullmatch("[a-z][a-z0-9-]*", argv[0]), "argv 必须以造型台命令开头")
        check("stdin" not in args or "-" in argv, "标准输入需要 - 占位")
    example = (
        "--example" in argv
        or argv[0] in ("test", "verify", "example")
        or argv[:2] in (["hip", "example"], ["dataset", "example"])
    )
    auxiliary = (
        argv[0] in ("start", "stop", "refresh", "plugins", "help", "init", "status", "plan", "audit", "report")
        or any(flag in argv for flag in ("--help", "--report", "--status", "--stop"))
        or ("--quick" in argv and argv[0] not in ("generate", "sculpt"))
        or (argv[:2] in (["inspect", "--delivery"], ["generate", "head"]) and "--list" in argv)
        or argv in (["generate", "head", "--list-ears"], ["sculpt", "--list-ears"])
        or argv[:3] == ["detail", "--surface", "--check"]
    )
    kind = "诊断" if diagnose or argv[0] == "report-diagnose" else "工具试片" if example else "辅助" if auxiliary else "执行"
    linked = bool(ids) or whole
    measured = [v for v in argv if v not in ("--next", "--verbose", "--pretty")]
    delivery = (kind == "执行" and measured[:2] == ["inspect", "--delivery"] and len(measured) == 5
                and measured[3] == "--spec")
    check(not whole or delivery, "bind_spec 仅用于 inspect --delivery MODEL.blend --spec FILE 或 reuse_report")
    context = edit(folder, new=not linked) if linked or delivery else contextlib.nullcontext()
    with context as doc:
        if doc is not None:
            fresh(doc)
        typed = False
        if whole:
            sources = task_evidence.inputs(measured, proof)
            items = spec_items(doc, sources[1])
            ids = [row["id"] for row in items]
        if linked:
            if not whole:
                items = [find_item(doc, i) for i in ids]
            typed = "category" in items[0]
            check("items" not in args or all("category" in i for i in items), "批量关联仅支持结构化检查项")
            mixed = len({i.get("region") for i in items}) > 1
            if mixed and not (delivery and all(i.get("category") in DELIVERY_CATEGORIES and not needs_target(i)
                                               for i in items)):
                raise CommandFailure({"错误": "跨区域合并请为各项指定 target，或用 from_spec 按验收规格建项。",
                                      "error_code": "MIXED_MEASUREMENT_REGIONS"})
        if typed and any(i["category"] == VISUAL for i in items) and measured[:2] == ["views", "--quick"]:
            sources = visual_evidence.inputs(measured, proof)
        elif not whole:
            sources = task_evidence.inputs(measured, proof) if delivery or (typed and kind == "执行") else []
        if "output" in args:
            check(not (ROOT / args["output"]).is_symlink(), "输出不可为链接")
        output = local(args["output"]) if "output" in args else None
        if output:
            check(
                not output.is_relative_to(HOME)
                and not output.exists()
                and not output.is_symlink()
                and output.parent.is_dir(),
                "输出必须是现有目录中的新文件",
            )
        if output and "--export" in argv and argv.index("--export") + 1 < len(argv):
            check(output != (ROOT / argv[argv.index("--export")+1]).resolve(), "模型与回执请指定不同的输出文件")
        code, data, raw = command(argv, args.get("stdin"), worker=not diagnose)
        out = {"退出码": code, "类别": kind, "拦截": code == 2, "结果": data, "验收": 0}
        if argv[0] in ("generate", "sculpt", "brush", "preview", "layers") and type(data) is dict:
            model = data.get("标识") or data.get("雕刻码")
            if not code and re.fullmatch(r"D[0-9a-f]{20}", str(model)):
                out["标识"] = model
            for key in ("雕刻码", "上一步", "resume_sculpt_id"):
                if (not code or key == "resume_sculpt_id") and re.fullmatch(r"D[0-9a-f]{20}", str(data.get(key))):
                    out[key] = data[key]
        if (isinstance(data, dict) and data.get("preview_sheet")
                and ((argv[0] in ("loft", "views", "sculpt", "generate") and "--quick" in argv) or argv[0] in ("surface-scan", "diagnose"))):
            out.update(preview_sheet=data["preview_sheet"], sheet_columns=data["sheet_columns"],
                       sheet_usage=data["sheet_usage"])
        if output:
            with output.open("x", encoding="utf-8", newline="") as f:
                f.write(raw)
            out["输出"] = str(output.relative_to(ROOT))
        portrait = (argv[0] == "sculpt" or argv[:2] == ["generate", "head"]) and isinstance(data, dict)
        compact = args.get("摘要") or len(raw) > LIMIT or len(dump(out)) > LIMIT
        if linked or compact or delivery:
            out["完整结果"] = save_result(folder, raw)
        if doc is not None:
            fresh(doc)
            record = receipt_record(out, argv, raw)
            if delivery:
                remember(doc, record, measured, sources, data)
                if not code:
                    out.update(任务=folder.name, reuse_report=out["完整结果"])
        if linked:
            item = items[0]
            out.update(任务=folder.name, 项目=ids if whole or "items" in args else item["id"])
            if typed:
                out["bindings"] = bind_checks(items, measured, data, record, sources)
                if delivery:
                    out["binding_summary"] = binding_summary(out["bindings"])
            elif kind == "执行":
                prefix = item["入口"].split()
                # A command family alone does not identify the measurement.
                modes = [word for word in prefix[1:] if word.startswith("--") and word != "--write"]
                if prefix[0] in ("figure", "dataset", "stock") and len(prefix) > 1:
                    modes.append(prefix[1])
                same_mode = argv[0] != "inspect" or ("--delivery" in argv) == ("--delivery" in modes)
                if same_mode and argv[0] == prefix[0] and all(word in argv[1:] for word in modes):
                    stats = data.get("排序统计", {}) if isinstance(data, dict) else {}
                    diagnosis = data.get("实测诊断") if isinstance(data, dict) else None
                    if "--rank" in argv and (
                        "--validate" not in argv
                        or not stats.get("回装通过")
                        or stats["回装通过"] != stats.get("部位")
                    ):
                        record["待处理"] = "需逐中心确认回装，原样保留另记理由"
                    if diagnosis and diagnosis.get("阶段") != "复查":
                        record["待处理"] = diagnosis.get("阶段", "补测")
                    if record.get("待处理"):
                        out["待处理"] = record["待处理"]
                    item.update(实测=record, 状态="未通过" if code else "待查", 证据=[])
                    item.pop("说明", None)
                else:
                    out["提示"] = "命令与待查入口不同，记录为关联检查，不能替代本项复测"
                    item["关联"] = record
            else:
                item[kind] = record
        if compact or (linked and len(dump(out)) > LIMIT):
            if (argv[:2] == ["inspect", "--delivery"] and isinstance(data, dict)
                    and data.get("inventory") and isinstance(data.get("mesh_inventory"), list)):
                out["结果"] = inventory_summary(data)
                out["report_argv"] = ["report", out["完整结果"], "--level", "raw", "--pointer",
                                      "/mesh_inventory/0" if data["mesh_inventory"] else "/mesh_inventory"]
            elif portrait and any(k in data for k in ("标识", "雕刻码", "resume_sculpt_id", "head_guidance", "head_fit", "保留原稿")):
                out["结果"] = head_summary(data)
                out["report_argv"] = ["report", out["完整结果"], "--level", "detail"]
            else:
                out["结果"] = {**continuation(data), **overview(data)}
                out["report_argv"] = ["report", out["完整结果"], "--level", "detail"]
            if type(data) is dict and "实测诊断" in data:
                out["首选工具"] = data["实测诊断"].get("首选工具")
        return out


def head_summary(data):
    """Keep actionable evidence in a fixed budget and store full detail separately."""
    kept = {"已截断": True}
    for key in ("标识", "雕刻码", "上一步", "resume_sculpt_id", "保留原件", "保留原稿", "output_failure",
                "错误", "error_code", "edit_committed", "completed_outputs", "verified", "project", "sha256",
                "样件", "形检", "组数", "未过", "超差或缺测", "提示", "head_guidance", "generation_retry_argv",
                "generation_retry_scope", "style_hint", "retry_argv", "recovery", "replay_failure",
                "smooth_status", "smooth_effect", "requested_passes", "applied_passes", "requested_strength",
                "applied_strength", "smooth_passes", "排除", "face_region", "邻区新增", "原峰度", "全窗峰度",
                "回装", "开口边", "自交", "自交对", "回装未过", "回装提示", "has_face_layers", "crown_profile",
                "feature_groups", "ears_enabled", "disabled_features", "head_proportions", "inspection_style",
                "chin_transition", "配方文件", "ear_surface", "smooth_attempts", "replayed_strokes"):
        if key in data and len(dump({**kept, key:data[key]})) < 3400:
            kept[key] = data[key]
    if isinstance(data.get("函数生成"), dict) and "配方文件" in data["函数生成"]:
        kept["函数生成"] = {"配方文件":data["函数生成"]["配方文件"]}
    if data.get("试算") and isinstance(data["试算"], list) and isinstance(data["试算"][-1], dict):
        last = data["试算"][-1]
        for key in ("未过", "超差或缺测", "提示"):
            if key in last and len(dump(last[key])) < 550:
                kept[key] = last[key]
    if isinstance(data.get("head_fit"),dict):
        fit = data["head_fit"]
        kept["head_fit"] = {k:fit[k] for k in ("view_file","outside_tolerance","surface_failures","accepted",
                            "generator_calls","error_mm","measured_mm","changed_parameters","fixed_targets","scope",
                            "evaluated_error_mm","evaluated_misses","surface_checked","redistribution","容差mm")
                            if k in fit}
    if isinstance(data.get("head_blank"), dict):
        blank = data["head_blank"]
        kept["head_blank"] = {k:blank[k] for k in ("failed", "missing_lines", "crown_arch") if k in blank}
    return kept


def inventory_summary(data):
    """Fit a typical multi-object inventory in one response. Keep full precision on disk."""
    kept = {k: data[k] for k in ("inventory", "mesh_count", "inventory_truncated", "model_sha256", "unit_system")
            if k in data}
    names, rows = data["mesh_candidates"], data["mesh_inventory"]
    kept.update(mesh_candidates=[], mesh_inventory=[], summary_decimals_mm=4, 已截断=True,
                inventory_hint="完整精度见 full_result。用 report_argv 并替换末尾索引，首行为 0。")
    used = len(dump(kept))
    for name in names:
        used += len(dump(name)) + 1
        if used > 1400:
            break
        kept["mesh_candidates"].append(name)
    used = len(dump(kept))
    for row in rows:
        brief = row.copy()
        if row.get("dimensions_mm") is not None:
            brief.update(dimensions_mm=[round(v, 4) for v in row["dimensions_mm"]],
                         bounds_mm=[[round(v, 4) for v in end] for end in row["bounds_mm"]])
        used += len(dump(brief)) + 1
        if used > 4850:
            break
        kept["mesh_inventory"].append(brief)
    kept["inventory_rows_shown"] = len(kept["mesh_inventory"])
    return kept


def continuation(data):
    """Retain machine-readable handles in their original positions, even on the second size cut."""
    if not isinstance(data,dict):
        return {}
    kept = {}
    if "character_dir" in data:
        for key in ("character_dir","result_file","project","viewer_file","glb_file","draft","full_body","head_blank_file",
                    "character_recipe","preview_sheet","figure_sheet",
                    "measurements","verified","review_required","warnings","geometry_issues","expression_keys","generator_calls"):
            if key in data and len(dump({**kept,key:data[key]}))<=1700:
                kept[key] = data[key]
    if data.get("inventory") and isinstance(data.get("mesh_inventory"), list):
        return inventory_summary(data)
    if isinstance(data.get("head_fit"),dict):
        fit = data["head_fit"]
        kept["head_fit"] = {k:fit[k] for k in ("view_file","outside_tolerance","surface_failures","accepted",
                             "generator_calls","error_mm","evaluated_error_mm","evaluated_misses") if k in fit}
    if "surface_metrics" in data:
        for key in ("版本", "覆盖", "surface_metrics", "roi_box_mm", "view_axis", "候选数", "两档一致点数"):
            if key in data and len(dump(data[key])) < 360:
                kept[key] = data[key]
        for group, keys in (("surface_maps", ("scan_file", "images")),
                            ("source_mesh", ("object_name", "model_sha256")),
                            ("surface_comparison", ("reference_version", "after_minus_before", "identical_triangle_indices"))):
            section = data.get(group)
            if type(section) is dict:
                reduced = {k: section[k] for k in keys if k in section}
                if len(dump(reduced)) <= 800 and len(dump(kept)) + len(dump(reduced)) < 1680:
                    kept[group] = reduced
    for key in ("标识", "雕刻码", "上一步", "resume_sculpt_id", "保留原件", "形检", "smooth_status", "smooth_effect", "requested_passes", "applied_passes", "requested_strength", "head_guidance", "generation_retry_argv", "disabled_features", "feature_groups", "ears_enabled", "replay_failure", "error_code", "recovery", "style_hint", "retry_argv", "inspection_style", "style_readings", "replayed_strokes", "样件编号", "配方文件", "样件",
                "工程", "project", "输出", "verified", "sha256", "复查码", "复测码", "未过", "提示", "原因", "排除",
                "face_region", "smooth_passes", "center_mm", "guarded_vertices", "chin_transition", "curvature_comparison", "轮廓差mm", "邻区新增", "全窗峰度", "原峰度", "移量mm", "applied_strength", "vertex_index"):
        if key in data and len(dump(data[key])) <= 800 and len(dump({**kept, key: data[key]})) <= 1700:
            kept[key] = data[key]
    generated = data.get("函数生成")
    if type(generated) is dict and isinstance(generated.get("配方文件"), str) and len(generated["配方文件"]) <= 800:
        kept["函数生成"] = {"配方文件": generated["配方文件"]}
    return kept


def overview(data):
    # Select actual fields only, after all evidence has been checked and saved.
    view = summarize(json.external(data))
    return {"摘要": json.loads(wire.dumps(view)), "已截断": True}


def bounded(result, folder, preview=False):
    raw = dump(result)
    if len(raw) <= LIMIT:
        return result
    # Keep the original measurement address distinct from a large task envelope.
    keep = ("任务", "累计", "退出码", "类别", "拦截", "验收", "完整结果", "输出", "首选工具",
            "已建清单", "基线已变", "总项数", "页码", "count", "next_offset", "reused", "recent_reports", "reuse_report",
            "binding_summary", "planned_spec_sha256", "check_count", "batch_size", "batch_count", "next_action",
            "preview_sheet", "sheet_columns", "sheet_usage", "标识", "雕刻码", "上一步", "resume_sculpt_id")
    out = {k: result[k] for k in keep if k in result}
    out["已截断"] = True
    if preview:
        out["提示"] = "请减少预览项目。预览未保存。"
    else:
        path = save_result(folder, raw)
        out["envelope_file" if "完整结果" in out else "完整结果"] = path
        out["report_argv"] = ["report", path, "--level", "detail"]
    handles = continuation(result.get("结果"))
    if handles:
        if handles.get("inventory"):
            while handles["mesh_inventory"] and len(dump({**out, "结果": handles})) > LIMIT - 64:
                handles["mesh_inventory"].pop()
            handles["inventory_rows_shown"] = len(handles["mesh_inventory"])
            out["report_argv"] = result["report_argv"]
        out["结果"] = {**handles, "已截断": True}
    # Keep IDs and blockers before descriptions, including for multi-batch plans.
    if "search_ranking" in result:
        out["search_ranking"] = result["search_ranking"][:12]
        out["匹配"] = bool(out["search_ranking"])
        if "example_argv" in result:
            out["example_argv"] = result["example_argv"]
        out["工具"] = {}
        for name in out["search_ranking"]:
            row = result.get("工具", {}).get(name)
            if row and len(dump(out)) + len(dump(row)) < LIMIT - 100:
                out["工具"][name] = row
    if "未结" in result and len(dump(result["未结"])) < 1200:
        out["未结"] = result["未结"]
    if "item_batches" in result:
        batches = result["item_batches"]
        if len(dump(batches)) <= 1800:
            out["item_batches"] = batches
        else:
            out["first_batch"] = batches[0]
    for field in ("本次", "项目", "bindings", "entries"):
        rows = result.get(field)
        if not isinstance(rows, list):
            continue
        if not rows or not isinstance(rows[0], dict):
            if len(dump(rows)) < 400:
                out[field] = rows
            continue
        keys = ("id", "状态", "category", "eligible", "linked", "tool", "missing_evidence",
                "next_action", "完整结果", "入口", "region", "required_inputs", "target", "review_images")
        for fields in (keys, keys[:7], keys[:6], ("id", "状态", "tool")):
            reduced = [{k: r[k] for k in fields if k in r} for r in rows]
            if any(not row for row in reduced):
                continue
            if len(dump({**out, field: reduced})) <= LIMIT:
                out[field] = reduced
                break
    if not any(k in out for k in ("本次", "项目", "entries", "bindings")):
        brief = overview(result)
        if len(dump({**out, **brief})) <= LIMIT:
            out.update(brief)
    return out


def main(action, default_task, args):
    folder = workspace(args.get("task", default_task))
    os.environ["MORPHEION_AGENTKIT_SESSION"] = default_task
    preview_only = action != "execute" and args.get("preview") is True
    if preview_only:
        os.environ["MORPHEION_AGENTKIT_LOG"] = "0"
    if action == "search":
        result = search(args)
    elif action == "plan":
        result = plan(args, folder)
    elif action == "status":
        result = status(folder, args)
    elif action == "review":
        result = review(folder, args)
    elif action == "surface-scan":
        check(type(args.get("argv")) is list and args["argv"] and not args.get("reuse_report"), "surface-scan 需要 argv 指定输入")
        result = execute(folder, {**args, "argv": ["surface-scan", *args["argv"]]})
    elif action in ("execute", "diagnose", "report-diagnose"):
        result = execute(folder, args, action != "execute")
    else:
        raise ValueError("未识别的操作")
    return bounded(result, folder, preview_only)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(dump(main(sys.argv[1], sys.argv[2], json.loads(sys.stdin.read(48001) if sys.argv[3] == "-" else sys.argv[3]))))
    except CommandFailure as exc:
        print(dump({**exc.report, "退出码": 1, "拦截": True, "验收": 0}))
        sys.exit(1)
    except (ValueError, OSError, TypeError, KeyError, IndexError, AttributeError, RuntimeError) as exc:
        print(dump(dict(错误=str(exc)[:800] or type(exc).__name__, error_code="BRIDGE_FAILED",
                        退出码=1, 拦截=True, 验收=0)))
        sys.exit(1)
