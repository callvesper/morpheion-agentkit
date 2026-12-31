"""Isolated shape trials with immutable script inputs and restartable region/pose evidence."""

import hashlib
import os
import shutil
import tempfile
import time
import zipfile
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

from figure_io import keys, label, number, output, parse, read, save
from fit_gauges import select as choose
from fit_session import Session, launch, manage
from morpheion_agentkit.bridge import stamp as file_stamp
from morpheion_agentkit.core import check
from morpheion_agentkit.proxy_fit import settings as proxy_settings
from storage import ROOT, digest, sha


def validate(job):
    keys(job, "装配 装配摘要 网格 场景 区域 依赖")
    check(
        type(job.get("依赖", [])) is list and all(type(x) is str and x for x in job.get("依赖", [])),
        "依赖需为文件路径列表",
    )
    label(job["网格"])
    areas = job["区域"]
    check(type(areas) is list and areas, "区域不能为空")
    names = set()
    for area in areas:
        keys(area, "名称 结构 目标 保护 邻环 阈值 控制 锚点 粗化 误差预算mm 限移mm 强度 帧 最小改善mm")
        proxy_settings(area.get("粗化", "auto"), area.get("误差预算mm"))
        check("误差预算mm" not in area or area["误差预算mm"] is not None, "误差预算mm 不能为空")
        name = label(area["名称"])
        check(name not in names, "重复区域")
        names.add(name)
        label(area["结构"])
        for k in ("目标", "锚点", "限移mm", "强度", "帧"):
            check(k in area, "缺少 " + k)
        for k in ("限移mm", "最小改善mm"):
            v = area.get(k, 0.001)
            check(number(v) and v > 0, "限移和最小改善需为有限正数")
        values = area["强度"]
        check(
            type(values) is list
            and 1 <= len(values) <= 32
            and all(number(v) and 0 < v <= 2 for v in values)
            and len(set(values)) == len(values),
            "给出不同强度 (0,2]",
        )
        steps = area["帧"]
        check(type(steps) is list and steps, "缺少姿势")
        seen = set()
        for step in steps:
            keys(step, "时刻 姿态 测站 反例")
            check(number(step["时刻"]) and type(step.get("姿态", [])) is list, "时刻或姿态无效")
            key = (step["时刻"], digest(step.get("姿态", [])))
            check(key not in seen, "重复姿势")
            seen.add(key)
            check(step.get("测站") and step.get("反例"), "每姿必须先给结构测站和独立反例")


def cached(cache, token, expected=None):
    path = cache / (token + ".json")
    check(not path.is_symlink(), "帧记录不能是链接")
    try:
        data = parse(path)
        keys(data, "row sha256")
        row = data["row"]
        if (
            row["指纹"] == token
            and digest(row) == data["sha256"]
            and (expected is None or expected == data["sha256"])
        ):
            return row
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def fingerprints(stamp, area):
    family = {k: v for k, v in area.items() if k != "帧"}
    return [digest([stamp, family, step]) for step in area["帧"]]


def summarize(area, ids, rows, fresh):
    result = choose(rows, area["强度"], area.get("最小改善mm", 0.001))
    result.update(
        名称=area["名称"],
        结构=area["结构"],
        计算=fresh,
        复用=len(ids) - fresh,
        代理=rows[0]["代理"],
        帧指纹=ids,
        撤回误差mm=max(r["撤回误差mm"] for r in rows),
    )
    return result


def decision_data(row):
    """Only the measurements needed for strength selection and cold coordinate checks."""
    return {
        "原件": row["原件"],
        "最小响应": row["最小响应"],
        "原摘要": row["原摘要"],
        "试修": [{k: r[k] for k in ("测站", "拦截", "最大位移mm", "坐标摘要")} for r in row["试修"]],
    }


def view_source(row):
    return digest([row["原摘要"], [r["坐标摘要"] for r in row["试修"]]])


class Frames:
    """One verified copy per token, scoped to the directory lock of this invocation."""

    def __init__(self, job, cache, stamp, rebuild, visual=False):
        self.cache = cache
        self.view_dir = cache.parent / "views"
        if visual:
            self.view_dir.mkdir(exist_ok=True)
            check(self.view_dir.is_dir() and not self.view_dir.is_symlink(), "拒绝链接视图目录")
        self.groups = [fingerprints(stamp, area) for area in job["区域"]]
        self.rows = {}
        self.files = {}
        self.pending = set()
        self.views = {}
        self.need_views = set()
        self.reads = 0
        for group in self.groups:
            for token in group:
                if rebuild or not self.load(token):
                    self.pending.add(token)
                if visual and (token in self.pending or not self.load(token, view=True)):
                    self.need_views.add(token)

    def load(self, token, expected=None, *, view=False):
        folder = self.view_dir if view else self.cache
        path = folder / (token + ".json")
        try:
            before = file_stamp(path)
        except FileNotFoundError:
            check(not path.is_symlink(), "帧记录不能是链接")
            return False
        if not view:
            self.reads += 1
        row = cached(folder, token, expected)
        if row is None:
            return False
        check(before == file_stamp(path) and not path.is_symlink(), "读取时帧记录发生变化")
        if view:
            source = self.rows[token]
            if (
                row.get("来源") != view_source(source)
                or type(row.get("视图")) is not list
                or len(row["视图"]) != len(source["试修"])
            ):
                return False
            self.views[token] = row["视图"]
        else:
            self.rows[token] = row
        self.files[path] = before
        return True

    def check_files(self):
        for path, stamp in self.files.items():
            check(
                not path.parent.is_symlink() and not path.is_symlink() and file_stamp(path) == stamp,
                "试修期间帧记录发生变化",
            )

    def collect(self, job, computed):
        results = []
        for area, ids, meta in zip(job["区域"], self.groups, computed, strict=True):
            missing = [k for k in ids if k in self.pending]
            issued = meta.get("issued", {})
            check(set(issued) == set(missing), "试修写入帧不符")
            for k in missing:
                check(issued[k] and self.load(k, issued[k]), "新帧记录无效")
            views = meta.get("views", {})
            check(set(views) == self.need_views.intersection(ids), "试修写入视图不符")
            for k, h in views.items():
                check(h and self.load(k, h, view=True), "新视图记录无效")
            result = summarize(area, ids, [self.rows[k] for k in ids], len(missing))
            if "文件" in meta:
                check(result["选用"] == meta["选用"] and ids == meta["帧指纹"], "导出选择不符")
                result.update({k: meta[k] for k in ("键名", "文件", "文件摘要")})
            results.append(result)
        return results

    def compact(self):
        return {k: decision_data(row) for k, row in self.rows.items()}


def snapshot(work):
    # Never execute a user-editable output or a previous cache. Launch only this copy.
    src = work / "tools"
    src.mkdir()
    files = {}
    for pat in (
        "fit_*.py",
        "file_lock.py",
        "figure_capture.py",
        "figure_io.py",
        "local_capture.py",
        "local_compare.py",
        "figure_stats.py",
        "storage.py",
        "morpheion_agentkit/*.py",
    ):
        for path in sorted(ROOT.glob(pat)):
            if path.name.endswith("_test.py"):
                continue
            rel = path.relative_to(ROOT)
            data = path.read_bytes()
            files[str(rel)] = hashlib.sha256(data).hexdigest()
            dest = src / rel
            dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(data)
    check(all(sha(ROOT / k) == v for k, v in files.items()), "快照期间工具已更新，请重新执行")
    return digest(files)


@contextmanager
def directory_lock(dest):
    from file_lock import exclusive
    with exclusive(dest, directory=True):
        yield


@contextmanager
def locked(dest, resume):
    check(not dest.is_symlink(), "拒绝链接目录")
    if not resume:
        dest.mkdir()
    check(dest.is_dir(), "续测目录不存在")
    with directory_lock(dest):
        cache = dest / "frames"
        if not resume:
            cache.mkdir()
            save(dest / "format.json", {"format": "formkit-fit-1"})
        check(
            cache.is_dir()
            and not cache.is_symlink()
            and read(dest / "format.json") == {"format": "formkit-fit-1"},
            "仅允许续测原试修目录",
        )
        # An interrupted CLI may have left a Blender process finishing its last frame.
        with directory_lock(cache):
            pass
        yield cache.resolve()


def run(src, dest, resume, project, rebuild=False, isolated=False, visual=False):
    mark = sha(src)
    job = read(src)
    validate(job)
    model = (src.parent / job["装配"]).resolve()
    check(model.suffix.lower() == ".blend" and model.is_file(), "需要显式 Blender 工程")
    source = sha(model)
    check(job.get("装配摘要", source) == source, "装配摘要不符")
    deps = {str((src.parent / path).resolve()): sha(src.parent / path) for path in job.get("依赖", [])}
    with locked(dest, resume) as cache, tempfile.TemporaryDirectory(dir=dest) as tmp:
        work = Path(tmp).resolve()
        version = snapshot(work)
        session = Session(cache.parent, version, isolated)
        stamp = digest(
            [version, session.binary_sha, source, str(model), deps, job["网格"], job.get("场景")]
        )
        frames = Frames(job, cache, stamp, rebuild or not resume, visual)
        computed = [{} for _ in frames.groups]
        if frames.pending or frames.need_views or project:
            task = {
                "source": str(model),
                "model_hash": source,
                "stamp": stamp,
                "job": job,
                "cache": str(cache),
                "project": project,
                "prior": frames.compact()
                if project or frames.need_views
                else dict.fromkeys(frames.rows),
                "views": sorted(frames.need_views),
            }
            save(work / "task.json", task)
            session.compute(work)
            computed = read(work / "summary.json")
        results = frames.collect(job, computed)
        for i, r in enumerate(results):
            check(("文件" in r) == (project and r["选用"] is not None), "副本数量不符")
            if "文件" in r:
                check(r["文件"] == f"area-{i}.blend", "副本路径不符")
        if project and any("文件" in r for r in results):
            # Cold reads always happen in a fresh process. Only compact signatures cross over.
            frames.check_files()
            save(work / "verify.json", frames.compact())
            session.check_binary()
            launch(work, "cold")
            proof = read(work / "cold.json")
            check(proof["已复核"] and proof["pid"] != session.pid, "冷开未独立完成")
            session.cold_pid = proof["pid"]
        session.check_binary()
        check(all(sha(Path(k)) == v for k, v in deps.items()), "依赖发生变化")
        check(sha(src) == mark and sha(model) == source, "运行时输入已变")
        blocks = Counter()
        stats = Counter(fresh=0, reused=0, accepted=0, rejected=0, improvement_mm=0.0)
        for r in results:
            if "文件" in r:
                check(sha(work / r["文件"]) == r["文件摘要"], "复开期间副本发生变化")
                r["冷开复原"] = True
            stats.update(
                fresh=r["计算"],
                reused=r["复用"],
                accepted=int(r["选用"] is not None),
                rejected=sum(bool(x["拦截"]) for x in r["方案"]),
                improvement_mm=r["改善mm"],
            )
            blocks.update(r["原因"])
        stats["blocks"] = dict(blocks)
        archive = dest / (version + ".zip")
        if not archive.exists():
            with zipfile.ZipFile(work / "snapshot.zip", "x", zipfile.ZIP_DEFLATED) as z:
                for p in sorted((work / "tools").rglob("*.py")):
                    z.write(p, p.relative_to(work / "tools"))
            (work / "snapshot.zip").rename(archive)
        run_dir = dest / ("run-" + str(time.time_ns()))
        result = {
            "运行": {
                **session.report(frames.reads),
                "报告": "三向对照" if visual else "数值",
                "生成视图帧": len(frames.need_views),
                "复用视图帧": len(frames.views) - len(frames.need_views),
            },
            "统计": dict(stats),
            "区域": results,
            "工具摘要": version,
            "装配摘要": source,
            "配方摘要": mark,
            "输入指纹": stamp,
            "目录": str(run_dir),
            "范围": "各区独立试修。未合并，局部只拦截新增严格交段面对，未验装配接触，需核对同机位观感。",
        }
        with output(run_dir) as stage:
            for r in results:
                if "文件" in r:
                    (work / r["文件"]).rename(stage / r["文件"])
            save(stage / "result.json", result)
            save(stage / "job.json", job)
            if visual:
                from fit_review import write

                write(
                    stage, result, [[frames.rows[k] for k in ids] for ids in frames.groups], frames.views
                )
            frames.check_files()
            session.check_binary()
        return result, 2 if any(r["状态"] == "拦截" for r in results) else 0


def command(args):
    if len(args) == 2 and args[0] in ("--后台状态", "--停试修"):
        with locked(Path(args[1]), True) as cache:
            return manage(cache.parent, args[0] == "--停试修"), 0
    if len(args) == 2 and args[0] == "--示例":
        dest = Path(args[1])
        with output(dest) as d, tempfile.TemporaryDirectory() as td:
            work = Path(td)
            snapshot(work)
            launch(work, "sample")
            for name in ["pad.blend", "job.json"]:
                shutil.copyfile(work / name, d / name)
        return {"配方": str(dest / "job.json"), "说明": "按配方同姿比较、保护和回读，原件不写入。"}, 0
    check(
        len(args) >= 2
        and len(args[2:]) == len(set(args[2:]))
        and set(args[2:]) <= {"--续测", "--工程", "--重算", "--独立进程", "--数值", "--观感"}
        and not {"--数值", "--观感"}.issubset(args[2:]),
        "preview --fit job.json output-dir [--resume] [--numeric | --visual] [--rebuild] [--project] [--isolated]",
    )
    return run(
        Path(args[0]),
        Path(args[1]),
        "--续测" in args[2:],
        "--工程" in args[2:],
        "--重算" in args[2:],
        "--独立进程" in args[2:],
        "--观感" in args[2:],
    )
