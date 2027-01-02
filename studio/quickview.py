"""Fixed-camera geometry review for explicit PMX members and evaluated triangle snapshots."""

import ctypes as ct
import os
import platform
import shutil
import stat
import struct
import subprocess
import tempfile
import zlib
from functools import lru_cache
from pathlib import Path
from time import perf_counter

import numpy as np

from dataset_measure import points
from dataset_mesh import load
from figure_io import keys, label, number, output, read, save
from morpheion_core.core import check
from storage import view_page, CACHE, ROOT, canonical, digest, sha

SOURCE = ROOT / "cpp/quickview.cpp"
FLAGS = ["-O3", "-std=c++17", "-fPIC", "-shared"]
MODES = {"clay": "左侧光", "reverse": "右侧光", "normal": "法线", "depth": "深度", "delta": "与首稿差值"}


@lru_cache(maxsize=1)
def kernel():
    check(platform.system() == "Linux", "dataset render 快渲当前需要 Linux，仍可使用 dataset inspect")
    compiler = shutil.which("g++")
    check(compiler, "快渲首次运行需要 g++")
    compiler = Path(compiler).resolve()
    key = digest([sha(SOURCE), platform.machine(), str(compiler), compiler.stat().st_mtime_ns, FLAGS])
    root = CACHE / "quickview"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    s = root.lstat()
    check(
        stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077,
        "快渲缓存须为本人私有目录",
    )
    lib = root / (key + ".so")
    mark = root / (key + ".sha256")
    if not (
        lib.is_file()
        and not lib.is_symlink()
        and mark.is_file()
        and not mark.is_symlink()
        and sha(lib) == mark.read_text()
    ):
        with tempfile.TemporaryDirectory(dir=root) as d:
            binary = Path(d) / "view.so"
            proc = subprocess.run(
                [compiler, *FLAGS, SOURCE, "-o", binary], capture_output=True, text=True, timeout=60
            )
            check(proc.returncode == 0, "快渲编译失败 " + proc.stderr[-900:])
            note = Path(d) / "sha"
            note.write_text(sha(binary))
            os.replace(binary, lib)
            os.replace(note, mark)
    fn = ct.CDLL(str(lib)).raster_ids
    fn.argtypes = [
        ct.c_int,
        ct.c_int,
        ct.c_void_p,
        ct.c_void_p,
        ct.c_int,
        ct.c_int,
        ct.c_double,
        ct.c_bool,
        ct.c_void_p,
        ct.c_void_p,
    ]
    fn.restype = ct.c_int
    return fn


def basis(view):
    yaw, pitch = np.radians(view)
    s, c = np.sin(yaw), np.cos(yaw)
    u, v = np.sin(pitch), np.cos(pitch)
    return np.array([[c, -s * u, s * v], [s, c * u, -c * v], [0, v, u]])


def raster(coords, faces, width, height, step, smooth, *, with_ids=False):
    p = np.ascontiguousarray(coords, dtype=np.float64)
    check(
        p.ndim == 2
        and p.shape[1] == 3
        and 0 < len(p) < 2**29
        and np.isfinite(p).all()
        and np.max(np.abs(p)) < 1e30
        and 1e-15 < step < 1e15,
        "快渲坐标或尺度无效",
    )
    check(
        faces.ndim == 2
        and faces.shape[1] == 3
        and 0 < len(faces) < 2**29
        and faces.dtype.kind in "iu"
        and 0 <= faces.min() <= faces.max() < len(p),
        "快渲面索引越界",
    )
    f = np.ascontiguousarray(faces, dtype=np.int32)
    check(0 < width <= 4096 and 0 < height <= 4096, "快渲尺寸无效")
    buf = np.zeros((height, width, 4), np.float32)
    buf[:, :, 0] = -np.inf
    ids = np.full((height,width),-1,np.int32) if with_ids else None
    ret = kernel()(
        len(p), len(f), p.ctypes.data, f.ctypes.data, width, height, step, smooth, buf.ctypes.data,
        ids.ctypes.data if with_ids else None
    )
    check(ret == 0, "光栅化失败 " + str(ret))
    return (buf,ids) if with_ids else buf


def png(path, pixels):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    h, w, _ = pixels.shape
    raw = np.empty((h, 1 + w * 3), np.uint8)
    raw[:, 0] = 0
    raw[:, 1:] = pixels.reshape(h, -1)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw.tobytes(), 2))
        + chunk(b"IEND", b"")
    )


def render_mode(mode, buf, base, span, limit):
    mask = np.isfinite(buf[:, :, 0])
    h, w = mask.shape
    image = np.empty((h, w, 3), np.uint8)
    image[:] = [239, 243, 245]
    if mode == "delta":
        old = np.isfinite(base[:, :, 0])
        both = old & mask
        diff = (buf[:, :, 0][both] - base[:, :, 0][both]) / limit
        colors = np.where((diff > 0)[:, None], [221, 83, 38], [31, 128, 174])
        image[both] = 225 + (colors - 225) * np.clip(np.abs(diff), 0, 1)[:, None]
        image[mask & ~old] = [148, 68, 158]
        image[~mask & old] = [17, 139, 109]
    elif mode == "depth":
        val = np.clip(0.5 + buf[:, :, 0][mask] / span, 0, 1)
        image[mask] = (32 + 210 * val)[:, None]
    else:
        n = buf[:, :, 1:][mask]
        if mode == "normal":
            image[mask] = np.clip((n + 1) * 127.5, 0, 255)
        else:
            sign = -1 if mode == "clay" else 1
            x, y, z = n.T
            diffuse = np.clip(0.69 * sign * x + 0.53 * y + 0.49 * z, 0, 1)
            shine = np.clip(0.40 * sign * x + 0.31 * y + 0.86 * z, 0, 1) ** 26
            intensity = 0.23 + 0.13 * (y + 1) + 0.46 * diffuse + 0.065 * z + 0.12 * shine
            image[mask] = np.clip(intensity[:, None] * np.array([233, 237, 243], np.float32), 0, 255)
    return image


def compare(buf, base):
    hit = np.isfinite(buf[:, :, 0])
    valid = np.isfinite(base[:, :, 0])
    both = hit & valid
    union = int((hit | valid).sum())
    info = {
        "前景像素": int(hit.sum()),
        "共同像素": int(both.sum()),
        "轮廓交并比": float(both.sum() / union) if union else None,
        "新增像素": int((hit & ~valid).sum()),
        "减少像素": int((valid & ~hit).sum()),
        "深差绝对值P95": None,
        "深差绝对值峰值": None,
        "法线夹角P95度": None,
    }
    if hit.any():
        mass = hit.sum(axis=1)
        info["投影面积重心高度"] = float(
            1 - (mass @ (np.arange(len(mass)) + 0.5)) / (mass.sum() * len(mass))
        )
    if both.any():
        delta = np.abs(buf[:, :, 0][both] - base[:, :, 0][both])
        n = buf[:, :, 1:][both].astype(float)
        b = base[:, :, 1:][both].astype(float)
        angles = np.degrees(np.arctan2(np.linalg.norm(np.cross(n, b), axis=1), np.sum(n * b, axis=1)))
        info.update(
            深差绝对值P95=float(np.percentile(delta, 95)),
            深差绝对值峰值=float(delta.max()),
            法线夹角P95度=float(np.percentile(angles, 95)),
        )
    return info


def subject(spec, folder, stations):
    keys(spec, "名称 文件 成员 文件摘要 模型摘要 材质 标点")
    name = label(spec["名称"])
    info, model = load(folder / spec["文件"], spec.get("成员"))
    check(model is not None, "ZIP 必须明确指定模型成员")
    for k in ("文件摘要", "模型摘要"):
        check(spec.get(k, info[k]) == info[k], "模型或原包变化")
    v, f, parts, bones = model
    ids = spec.get("材质", list(range(len(parts))))
    check(
        type(ids) is list
        and ids
        and all(type(i) is int and 0 <= i < len(parts) for i in ids)
        and len(ids) == len(set(ids)),
        "材质编号异常",
    )
    f = np.concatenate([f[parts[i][1] : parts[i][2]] for i in ids])
    check(len(f) > 0, "没有选中三角面")
    marks = points(spec.get("标点", {}), v, bones)
    check(set(marks) == set(stations), "标点与站序不一致")
    info.update(
        名称=name, 材质=ids, 渲染面数=len(f), 画面=[], 标点={k: m.tolist() for k, m in marks.items()}
    )
    if stations:
        z = np.array([marks[k][2] for k in stations])
        check((np.diff(z) < 0).all(), "站序须从上到下，标高不可重合")
        info["段占比"] = (-np.diff(z) / (z[0] - z[-1])).tolist()
    # Drop unused vertices so excluded parts never affect framing/visibility tests.
    used, tri = np.unique(f, return_inverse=True)
    return v[used], np.ascontiguousarray(tri.reshape(-1, 3), np.int32), info


def run(src, dest):
    begin = perf_counter()
    mark = sha(src)
    job = read(src)
    keys(job, "样本 机位 宽高 中心 画幅高 单位 差值上限 平滑 站序 留缓冲 通道")
    modes = job.get("通道", list(MODES))
    check(
        type(modes) is list
        and "clay" in modes
        and all(m in MODES for m in modes)
        and len(modes) == len(set(modes)),
        "通道需包含 clay，不能重复",
    )
    views = job.get("机位", [[0, 0], [45, 0], [90, 0], [-45, 0], [180, 0]])
    check(
        type(views) is list
        and 1 <= len(views) <= 16
        and all(
            type(a) is list
            and len(a) == 2
            and all(map(number, a))
            and -180 <= a[0] <= 180
            and -90 <= a[1] <= 90
            for a in views
        ),
        "机位需水平角和仰角",
    )
    check(len({tuple(v) for v in views}) == len(views), "机位重复")
    smooth = job.get("平滑", True)
    w, h = job.get("宽高", [448, 608])
    check(
        all(type(n) is int and 64 <= n <= 2048 for n in [w, h])
        and type(smooth) is bool
        and type(job.get("留缓冲", False)) is bool,
        "宽高应在 64–2048 像素之间，开关用布尔值",
    )
    stations = job.get("站序", [])
    check(
        type(stations) is list
        and len(stations) != 1
        and all(label(k) for k in stations)
        and len(set(stations)) == len(stations),
        "站序至少两点或留空",
    )
    check(type(job["样本"]) is list and 1 <= len(job["样本"]) <= 12, "给出 1 至 12 个显式样本")
    check(("中心" in job) == ("画幅高" in job), "中心与画幅高须一起给出")
    entries = [subject(s, src.parent, stations) for s in job["样本"]]
    check(len({info["名称"] for v, f, info in entries}) == len(entries), "样本重名")
    v0 = entries[0][0]
    center = job.get("中心", ((v0.min(0) + v0.max(0)) / 2).tolist())
    check(type(center) is list and len(center) == 3 and all(map(number, center)), "中心需三个坐标")
    frames = [basis(a) for a in views]
    if "画幅高" in job:
        span = job["画幅高"]
    else:
        span = 0.0
        for matrix in frames:
            a, b, _ = np.max(np.abs((v0 - center) @ matrix), axis=0)
            span = float(max(span, 2.24 * max(b, a * h / w)))
    check(number(span) and span > 1e-10, "无法确定相机尺度")
    limit = job.get("差值上限", span * 0.01)
    check(number(limit) and limit > 0, "差值上限需为正数")
    unit = label(job.get("单位", "输入单位"))
    config = {
        "中心": center,
        "宽高": [w, h],
        "画幅高": span,
        "平滑": smooth,
        "机位": views,
        "单位": unit,
    }
    signature = digest([config, sha(SOURCE), sha(Path(__file__))])
    info = {
        "相机": config,
        "条件": signature,
        "站序": stations,
        "配方摘要": mark,
        "差值上限": limit,
        "样本": [r for v, f, r in entries],
        "通道": {m: MODES[m] for m in modes},
    }
    for r in info["样本"]:
        r["视图"] = {"条件": signature, "图片": {}}
        if stations:
            r["分段变化百分点"] = (100 * (np.array(r["段占比"]) - info["样本"][0]["段占比"])).tolist()
    native = 0.0
    issues = []
    kernel()
    start = perf_counter()
    with output(dest) as stage:
        for j, matrix in enumerate(frames):
            for i, (v, f, r) in enumerate(entries):
                coords = (v - center) @ matrix
                clipped = bool(np.any(np.abs(coords[:, :2]) > [w * 0.5 * span / h, span * 0.5]))
                t = perf_counter()
                buf = raster(coords, f, w, h, span / h, smooth)
                native += perf_counter() - t
                if not i:
                    base = buf
                row = compare(buf, base)
                row.update(
                    裁切=clipped,
                    站位=[
                        float(0.5 - ((np.array(r["标点"][k]) - center) @ matrix)[1] / span)
                        for k in stations
                    ],
                    文件={},
                )
                if clipped or not row["前景像素"] or not row["共同像素"]:
                    issues.append(
                        {"样本": i, "机位": j, "原因": "超出画幅" if clipped else "无共同可见区域"}
                    )
                for mode in modes:
                    name = f"s{i}-v{j}-{mode}.png"
                    png(stage / name, render_mode(mode, buf, base, span, limit))
                    row["文件"][mode] = name
                if job.get("留缓冲"):
                    name = f"s{i}-v{j}.npz"
                    np.savez(
                        stage / name,
                        depth=buf[:, :, 0],
                        normal=buf[:, :, 1:],
                        mask=np.isfinite(buf[:, :, 0]),
                    )
                    row["缓冲"] = name
                r["视图"]["图片"][f"{views[j][0]}° / {views[j][1]}°"] = row["文件"]["clay"]
                r["画面"].append(row)
                del buf
        info["提示"] = issues
        info["耗时秒"] = {
            "读入定标及准备": start - begin,
            "原生光栅": native,
            "出图与统计含光栅": perf_counter() - start,
        }
        save(stage / "result.json", info)
        template = (ROOT / "quickview.html").read_text()
        (stage / "index.html").write_text(
            view_page(template, "__PAYLOAD__", info)
        )
        check(sha(src) == mark, "快渲中配方已变化")
        save(
            stage / "STATIC_ACCEPTANCE_STATUS.json",
            {"pixel_provenance": "FITTED", "文件": {p.name: sha(p) for p in stage.iterdir()}},
        )
    return {
        "报告": str(dest / "index.html"),
        "数据": str(dest / "result.json"),
        "样本数": len(entries),
        "机位数": len(views),
        "提示": issues,
        "原生光栅秒": native,
        "总秒": perf_counter() - begin,
    }, 2 if issues else 0
