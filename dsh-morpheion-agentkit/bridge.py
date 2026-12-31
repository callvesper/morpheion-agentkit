"""Isolated argv adapter for the local CLI. Only invoked by the preset's DSH bash tool."""

import contextlib
import runpy
import hashlib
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
exclusive = runpy.run_path(str(CLI.parent / "file_lock.py"))["exclusive"]
HOME = ROOT / ".work/morpheion-agentkit-dsh"
LIMIT = 5900


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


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
    if not worker:
        env["MORPHEION_AGENTKIT_LOG"] = "0"
    else:
        env.pop("MORPHEION_AGENTKIT_LOG_DIR", None)
    local_cli = runtime() if worker else CLI
    check(local_cli.is_file(), "缺少插件运行文件，请重新安装造型台组合包")
    entry = local_cli.with_name("runtime_paths.py")
    p = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", str(entry), *argv],
                       input=stdin or "", encoding="utf-8", capture_output=True, env=env)
    try:
        data = json.loads(p.stdout)
    except ValueError:
        data = p.stdout or p.stderr[-600:]
    if p.returncode == 1 and isinstance(data, dict) and data.get("error_code") and "错误" in data:
        raise CommandFailure(data)
    check(p.returncode in (0, 2), "造型台命令失败 " + str(data)[:700])
    return p.returncode, data, p.stdout


def search(args):
    word = args.get("query", "").strip()
    if args.get("help"):
        check(re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]*", word), "请给单个命令名")
        argv = ["help", word]
    else:
        argv = ["help", "--index", *([word] if word else [])]
    if args.get("verbose"):
        argv.append("--verbose")
    return command(argv)[1]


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


def plan(args, folder):
    query = args["query"].strip()
    check(
        query and len(query) <= 2000 and not query.startswith(("-", "{")),
        "请提供简短的建模问题，诊断报告用 morpheion_agentkit_diagnose",
    )
    data = command(["plan", query])[1]
    if args.get("preview"):
        return data
    steps = data.get("待查", []).copy()
    for n in data.get("未识别子句", []):
        steps.append({"入口": "待澄清", "复查": "确认范围或用 morpheion_agentkit_search 查询", "子句": [n]})
    if not steps:
        steps.append(
            {
                "入口": data.get("编辑入口", "待澄清"),
                "复查": data.get("复查", data.get("缺少", "核对实际输入")),
            }
        )
    with edit(folder, new=True) as doc:
        if "baseline" in args:
            baseline = proof(args["baseline"])
            check(not doc["项目"] or baseline == doc["基线"], "已建清单不可更换基线，请另开任务")
            doc["基线"] = baseline
        fresh(doc)
        found = []
        for step in steps:
            for clause in step.get("子句") or [None]:
                item = next(
                    (
                        r
                        for r in doc["项目"]
                        if r["问题"] == query and r["入口"] == step["入口"] and r["子句"] == clause
                    ),
                    None,
                )
                if item is None:
                    item = {
                        "id": f"F{len(doc['项目']) + 1}",
                        "问题": query,
                        "子句": clause,
                        "入口": step["入口"],
                        "复查": step["复查"],
                        "状态": "待查",
                    }
                    doc["项目"].append(item)
                summary = {k: item[k] for k in ("id", "子句", "入口", "状态")}
                if any(changed(rec) for rec in item.get("证据", [])):
                    summary["状态"] = "需复核"
                found.append(summary)
        return {"任务": folder.name, "本次": found, "累计": len(doc["项目"]), "规划": data}


def status(folder, args):
    path = folder / "task.json"
    check(not path.is_symlink(), "清单路径异常")
    out = {"任务": folder.name, "已建清单": path.is_file(), "验收": 0}
    if path.exists():
        doc = json.loads(path.read_text("utf-8"))
        page = args.get("page", 1)
        check(1 <= page <= max(1, (len(doc["项目"]) + 5) // 6), "页码超出范围")
        stale = bool(doc["基线"] and changed(doc["基线"]))
        rows = []
        for item in doc["项目"]:
            row = item.copy()
            if stale or any(changed(rec) for rec in item.get("证据", [])):
                row["状态"] = "需复核"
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
        check(len(refs) <= 6, "单项最多六份文件")
        evidence = [proof(p) for p in refs]
        if state == "已复测":
            check(evidence, "已复测需提供证据文件")
            attempt = item.get("实测")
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
        item.update(状态=state, 说明=note, 证据=evidence)
        return {"任务": folder.name, "项目": item, "验收": 0}


def save_result(folder, raw):
    create(folder)
    path = folder / f"report-{time.time_ns()}.json"
    with path.open("x", encoding="utf-8") as f:
        f.write(raw)
    return str(path.relative_to(ROOT))


def execute(folder, args, diagnose=False):
    if diagnose:
        files = args.get("reports", [])
        text = args.get("measurements")
        check(bool(files) != bool(text), "reports 与 measurements 应提供且只提供一项")
        argv = ["plan"]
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
        argv[0] in ("start", "stop", "refresh", "plugins", "help", "init", "status", "plan")
        or "--help" in argv
    )
    kind = "诊断" if diagnose else "工具试片" if example else "辅助" if auxiliary else "执行"
    linked = "item" in args
    context = edit(folder) if linked else contextlib.nullcontext()
    with context as doc:
        if linked:
            fresh(doc)
            item = find_item(doc, args["item"])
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
        code, data, raw = command(argv, args.get("stdin"), worker=not diagnose)
        out = {"退出码": code, "类别": kind, "拦截": code == 2, "结果": data, "验收": 0}
        if output:
            with output.open("x", encoding="utf-8") as f:
                f.write(raw)
            out["输出"] = str(output.relative_to(ROOT))
        if linked or len(raw) > LIMIT:
            out["完整结果"] = save_result(folder, raw)
        if linked:
            fresh(doc)
            out.update(任务=folder.name, 项目=item["id"])
            record = {"退出码": code, "命令": argv[0], "类别": kind, "报告": proof(out["完整结果"])}
            if kind == "执行":
                prefix = item["入口"].split()
                # A command family alone does not identify the measurement.
                modes = [word for word in prefix[1:] if word.startswith("--") and word != "--write"]
                if prefix[0] in ("figure", "dataset", "stock") and len(prefix) > 1:
                    modes.append(prefix[1])
                if argv[0] == prefix[0] and all(word in argv[1:] for word in modes):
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
        if len(raw) > LIMIT:
            out["结果"] = {"摘要": raw[:1600], "长度": len(raw), "已截断": True}
            if type(data) is dict and "实测诊断" in data:
                out["首选工具"] = data["实测诊断"].get("首选工具")
        return out


def main(action, default_task, args):
    folder = workspace(args.get("task", default_task))
    if action == "search":
        result = search(args)
    elif action == "plan":
        result = plan(args, folder)
    elif action == "status":
        result = status(folder, args)
    elif action == "review":
        result = review(folder, args)
    elif action in ("execute", "diagnose"):
        result = execute(folder, args, action == "diagnose")
    else:
        raise ValueError("未识别的操作")
    raw = dump(result)
    if len(raw) > LIMIT:
        if args.get("preview"):
            return {"只读预览": raw[:3000], "已截断": True, "提示": "请分开查阅"}
        return {"摘要": raw[:2600], "已截断": True, "完整结果": save_result(folder, raw)}
    return result


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(dump(main(sys.argv[1], sys.argv[2], json.loads(sys.stdin.read(48001) if sys.argv[3] == "-" else sys.argv[3]))))
    except CommandFailure as exc:
        print(dump(exc.report))
        sys.exit(1)
    except (ValueError, OSError, TypeError, KeyError, IndexError) as exc:
        print(dump({"错误": str(exc)[:800]}))
        sys.exit(1)
