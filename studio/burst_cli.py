"""Drive the installed plug-in in a fresh Blender process and verify a silent movie."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path

import burst_archive as archive
from morpheion_agentkit import burst
from morpheion_agentkit.core import check
from morpheion_agentkit.locks import count
from station import read_recipe
from storage import CACHE, ROOT, atomic, digest, sha

USAGE = "连拍 --示例 [--预检 | --出图] 或 连拍 project.blend table.json --预检 或 连拍 project.blend table.json --输出 目录 [--限张 新增张数 | --回装] 或 连拍 --核对 目录"


def example():
    return {
        "名称": "连续取景",
        "时段": [1, 9, 2],
        "对象": ["暖金", "垂纱", "晶片"],
        "机灯": [[1, "正面", "正面柔光"], [5, "斜面", "夜色逆光"]],
        "观察点": [["球顶", "暖金", 0], ["布边", "垂纱", 0], ["晶片", "晶片", 8]],
        "标记": [[1, "起点"], [4.5, "换镜前"], [5, "透视"], [9, "终点"]],
    }


def guide():
    return dict(
        用法=USAGE,
        示例=example(),
        复验="连拍自测、连拍复验、连拍复验 --出图、连拍复验 --桌面",
        预检="仅冷开和逐时刻求值，不拍图。同一机灯段的帧连续，包含末帧。等分可用 1、2、4 或 8。",
        输出="在新目录实拍。重用原目录会先复测已有帧。--回装 只读现有成片并比对求值。--核对 离线查每帧、完整解码与页面。",
        时间="从工程读取帧率。成片每秒帧数乘等分数。观察点为求值网格的零基点号，跟踪时核对点数、面序及顶点索引。",
        范围="同尺寸的造型台摄影机位。用 ffmpeg 和 ffprobe 生成并检查静音 H.264。逐帧仅复测指定网格。",
    )


def native(model, doc, root, mode, limit=None, quiet=False):
    from plugin_build import verified

    verified()
    src = Path(model).absolute()
    check(src.is_file() and src.suffix.lower() == ".blend" and not src.is_symlink(), "请提供摄影工程")
    check(mode in ("连拍", "回装", "预检") and (mode == "预检") == (root is None), "连拍操作或目录不符")
    if limit is not None:
        check(mode == "连拍", "只在出图时限制张数")
        count(limit, 1, 32768, "新增张数")
    plan = burst.recipe(doc)
    key = sha(src)
    with tempfile.TemporaryDirectory() as temp:
        order = Path(temp) / "manifest.json"
        out = Path(temp) / "result.json"
        atomic(
            order,
            dict(清单=plan, 来源=key, 操作=mode, 目录=str(root.absolute()) if root else None, 限张=limit),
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
            str(src),
            "-P",
            str(ROOT / "burst_file.py"),
            "--",
            str(src),
            str(order),
            str(out),
        ]
        env = dict(
            os.environ,
            HOME=temp,
            XDG_CONFIG_HOME=temp,
            XDG_CACHE_HOME=temp,
            OPENBLAS_NUM_THREADS="1",
            PYTHONDONTWRITEBYTECODE="1",
            TMPDIR=temp,
        )
        lines = deque(maxlen=24)
        with subprocess.Popen(
            cmd,
            cwd=ROOT,
            env=env,
            text=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        ) as proc:
            try:
                for line in proc.stdout:
                    lines.append(line)
                    if line.startswith("CAPTURE ") and not quiet:
                        _, i, t, a = line.split()
                        print(f"{mode} {i} · 第 {t} 帧 · 新增 {a} 张", file=sys.stderr, flush=True)
                check(proc.wait() == 0 and out.is_file(), "连拍未完成 " + "".join(lines)[-1400:])
            except BaseException:
                if proc.poll() is None:
                    proc.terminate()
                raise
        result = json.loads(out.read_bytes())
        check(
            result.pop("校验") == digest(result)
            and result["场景复原"]
            and result["来源"] == sha(src) == key,
            "连拍工程或结果不同",
        )
        return result


def run(model, doc, folder, *, mode="连拍", limit=None, detail=False, quiet=False):
    if mode == "预检":
        return native(model, doc, None, mode, limit, quiet)
    if mode == "连拍":
        check(shutil.which("ffmpeg") and shutil.which("ffprobe"), "请安装 ffmpeg 与 ffprobe")
    root = archive.plain(Path(folder).absolute()).resolve()
    if mode != "核对":
        burst.recipe(doc)
        check(
            Path(model).is_file()
            and Path(model).suffix.lower() == ".blend"
            and not Path(model).is_symlink(),
            "请提供摄影工程",
        )
        if limit is not None:
            count(limit, 1, 32768, "新增张数")
    with archive.lock(root, create=mode == "连拍"):
        if mode == "核对":
            report = {}
        else:
            report = native(model, doc, root, mode, limit, quiet)
            if report["已查"] < report["总数"]:
                check(mode == "连拍" and limit is not None and report["新增"] == limit, "连拍不完整")
                return dict(report, 完成=False, 待拍=report["总数"] - report["已查"], 目录=str(root))
        proof, meta = archive.sequence(root)
        if report:
            check(
                all(report[k] == proof[k] for k in ("形体时序", "工作单", "来源", "观察", "尺寸", "帧率"))
                and sha(Path(model)) == proof["来源"],
                "形体时序、图像或来源不同",
            )
        import burst_movie

        clip = burst_movie.movie(root, meta, proof, create=mode == "连拍")
        return dict(
            report,
            完成=True,
            目录=str(root),
            成片=str(root / archive.MOVIE / burst_movie.NAME),
            回看=str(root / archive.MOVIE / burst_movie.PAGE),
            片长秒=clip["片长秒"],
            视频=clip["sha256"],
            **{"记录": clip} if detail else {"实拍": proof},
        )


def fixture():
    import photo_cli

    info, _ = photo_cli.command(["--示例", "--工程"])
    return Path(info["工程"])


def command(args, verbose=False, quiet=False):
    if args == ["--示例"]:
        return example(), 0
    if args in (["--示例", "--预检"], ["--示例", "--出图"]):
        src = fixture()
        path = CACHE / "shots" / digest([sha(src), example()])[:20]
        return run(
            src, example(), path, mode="连拍" if "--出图" in args else "预检", detail=verbose, quiet=quiet
        ), 0
    if len(args) == 2 and args[0] == "--核对":
        return run(None, None, args[1], mode="核对", detail=verbose, quiet=quiet), 0
    check(len(args) >= 3 and args[0] not in ("--示例", "--核对"), USAGE)
    src, table, *tail = args
    if tail == ["--预检"]:
        return run(src, read_recipe(table), None, mode="预检", quiet=quiet), 0
    check(len(tail) >= 2 and tail[0] == "--输出", USAGE)
    dst = tail[1]
    tail = tail[2:]
    limit = None
    if len(tail) == 2 and tail[0] == "--限张":
        check(tail[1].isdecimal(), "请给出正整数张数")
        limit = int(tail[1])
        tail = []
    check(not tail or tail == ["--回装"], USAGE)
    return run(
        src,
        read_recipe(table),
        dst,
        mode="回装" if tail else "连拍",
        limit=limit,
        detail=verbose,
        quiet=quiet,
    ), 0


def desktop():
    from adaptive_desktop import run

    return run(
        review=(
            "连拍",
            dict(试片=dict(晶石=dict(样式="珠玉"), 铜座=dict(样式="金属"))),
            ("准备", "三点", "写表"),
        )
    )


def verify(draw=False, quiet=True):
    from copy import deepcopy

    import pick_cli

    src = fixture()
    doc = example()
    run0 = run(src, doc, None, mode="预检", quiet=quiet)
    same = run(src, doc, None, mode="预检", quiet=quiet)
    check(
        same == run0
        and run0["帧率"] == [48, 1]
        and run0["已查"] == run0["总数"] == 17
        and run0["场景复原"],
        "独立试片重开不一致",
    )
    readings = run0["观察"]
    check(
        readings[0]["每帧峰移mm"] > 1.0
        and readings[0]["首尾差mm"] < 1e-6
        and all(q["每帧峰移mm"] == 0 for q in readings[1:]),
        "观察点运动与静区不同",
    )
    bad = deepcopy(doc)
    bad["观察点"][0][2] = 99999999
    try:
        run(src, bad, None, mode="预检", quiet=True)
    except ValueError as e:
        check("观察点超出" in str(e), "错误点号未定位 " + str(e))
    else:
        raise ValueError("不应接受越界点")
    result = dict(复查=run0, 越界拦截=True, 复用一致=True, 工程=str(src))
    if not draw:
        return result
    home = CACHE / "burst-check"
    home.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(dir=home))
    partial = run(src, doc, folder, limit=7, quiet=quiet)
    check(not partial["完成"] and partial["新增"] == 7 and partial["待拍"] == 10, "中停未生效")
    avoid = folder / archive.FRAMES / "000007" / archive.SHOT
    old = sha(avoid)
    stale = deepcopy(doc)
    stale["机灯"][1][1] = "正面"
    try:
        run(src, stale, folder, limit=1, quiet=True)
    except ValueError as e:
        check("工作单、来源" in str(e), "错误的复用条件 " + str(e))
    else:
        raise ValueError("换镜后不应复用")
    record = run(src, doc, folder, detail=True, quiet=quiet)
    readonly = run(None, None, folder, mode="核对", detail=True, quiet=quiet)
    replay = run(src, doc, folder, mode="回装", detail=True, quiet=quiet)
    clip = record["记录"]
    check(
        sha(avoid) == old
        and record["完成"]
        and record["新增"] == 10
        and record["复用"] == 7
        and replay["复用"] == 17
        and replay["新增"] == 0
        and replay["形体时序"] == run0["形体时序"]
        and clip == readonly["记录"] == replay["记录"]
        and clip["解码帧数"] == 17
        and clip["音轨"] == 0
        and clip["实拍"]["不同画面抽样"] >= 12,
        "实拍留档、静音、续拍或重放不同",
    )
    q = dict(
        对象=doc["对象"],
        机位="正面",
        灯光="正面柔光",
        时刻=4.5,
        像素=[[210, 290], [540, 290], [870, 290], [0, 0]],
    )
    found = pick_cli.native(src, q, folder / archive.FRAMES / "000008" / archive.SHOT)
    stars = [r["逐层"][0]["对象"] if r["逐层"] else "" for r in found["逐点"]]
    check(
        found["原场复原"] and found["时刻"] == [4, 0.5] and stars == [*doc["对象"], ""],
        "实拍取面的前件不同 " + str(stars),
    )
    return dict(result, 续拍=record, 换镜拦截=True, 原帧保留=True, 取面前排=stars, 回装=True)
