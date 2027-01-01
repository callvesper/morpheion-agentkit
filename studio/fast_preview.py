"""Short, geometry-only inspection loop for current loft studies and explicit .blend files."""
import hashlib
import json
from pathlib import Path
import shutil
from time import perf_counter
from uuid import uuid4

import numpy as np

from figure_io import number, output
from morpheion_core.core import check
from storage import CACHE, digest, sha

DEFAULT_ANGLES = [[0, 0], [-40, 0], [-90, 0]]
DEFAULT_SIZE = [640, 800]
GUIDE = "views --quick model.blend [--output NEW_DIR] [--angles '[[0,0],[-40,0],[-90,0]]'] [--size 640 800] [--gray] [--reference before.blend]"


def settings(angles, size, gray):
    angles = DEFAULT_ANGLES if angles is None else angles
    size = DEFAULT_SIZE if size is None else size
    check(type(gray) is bool and type(angles) is list and 1 <= len(angles) <= 8
          and all(type(a) is list and len(a) == 2 and all(number(v) and abs(v) <= 360 for v in a)
                  for a in angles), "--quick 需要 1–8 组 [偏航,仰角]，不支持画面旋转")
    check(type(size) is list and len(size) == 2 and all(type(v) is int and 64 <= v <= 2048 for v in size)
          and len(angles) * size[0] * size[1] <= 12 * 1024**2,
          "--size 宽 高，每边 64–2048，每稿总像素不超过 12 Mi")
    return dict(angles=angles, size=size, gray=gray)


def destination(raw=None):
    if raw is not None:
        dest = Path(raw).absolute()
        check(dest.parent.is_dir() and not dest.exists() and not dest.is_symlink(), "--output 请指定现有父目录下的新目录")
        return dest
    root = CACHE / "previews"
    check(not CACHE.is_symlink() and not root.is_symlink(), "预览缓存不可为链接")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root / uuid4().hex


def receipt(dest, info, report_sha):
    result = dict(renderer=info["renderer"], preview_only=True, output_dir=str(dest),
                images=[str(dest / f["file"]) for f in info["frames"]],
                preview_report=str(dest / "result.json"), preview_report_sha256=report_sha,
                clipped=info["clipped"],
                preview_seconds=info["preview_seconds"], limitations=info["limitations"], 验收=0)
    if "sheet" in info:
        result.update(preview_sheet=str(dest / info["sheet"]["file"]),
                      sheet_columns=info["sheet"]["columns"],
                      sheet_usage="按 images 顺序逐行排列。先看总览，再按需查看原图。逐张复核仍用原图。")
    return result


def overview_sheet(sets, folder):
    """Tile the existing raster buffers. Keep paired directions together and never re-render."""
    from quickview import png

    count = len(sets[0])
    h, w, _ = sets[0][0].shape
    gap = 4
    def extent(cols):
        rows = (count + cols - 1) // cols
        return (max(cols * w * len(sets), rows * h), cols * rows, cols)
    _, _, cols = min(extent(i) for i in range(1, count + 1))
    rows = (count + cols - 1) // cols
    factor = 1
    while True:
        tw, th = (w + factor - 1) // factor, (h + factor - 1) // factor
        width = cols * len(sets) * tw + (cols - 1) * gap
        height = rows * th + (rows - 1) * gap
        if max(width, height) <= 1536 and width * height <= 1536 * 1024:
            break
        factor += 1
    canvas = np.full((height, width, 3), 24, dtype=np.uint8)
    for i in range(count):
        y = (i // cols) * (th + gap)
        x = (i % cols) * (tw * len(sets) + gap)
        for frames in sets:
            tile = frames[i]
            if factor > 1:
                tile = np.pad(tile, ((0, th*factor-h), (0, tw*factor-w), (0,0)), mode="edge")
                tile = tile.reshape(th, factor, tw, factor, 3).mean((1,3), dtype=np.float32).round()
            canvas[y:y+th, x:x+tw] = tile
            x += tw
    path = folder / "overview.png"
    png(path, canvas)
    return dict(file=path.name, sha256=sha(path), columns=cols, rows=rows, size=[width,height],
                order="row_major", downsample=factor, preview_only=True, pixel_provenance="FITTED")


def publish(current, prior, opts, dest=None):
    """Both sides use the first mesh's framing. No paths are accepted from a worker request."""
    from fast_raster import render
    from quickview import png

    start = perf_counter()
    checked = settings(**opts)
    width, height = checked["size"]
    # Loft rotates the object about Z while the rasterizer moves the camera.
    angles = [[-yaw, pitch] for yaw, pitch in checked["angles"]]
    inputs = [current] if prior is None else [prior, current]
    camera, sets, observations = None, [], []
    for meshes, _ in inputs:
        frames, camera, stats = render(meshes, angles, width, height, gray=opts["gray"], camera=camera)
        sets.append(frames)
        observations.append(stats)
    clipped = any(v["clipped"] or not v["foreground_pixels"] for stats in observations for v in stats)
    dest = dest or destination()
    report = dict(renderer="cpu_raster", preview_only=True, acceptance=0, pixel_provenance="FITTED",
                  limitations="仅查轮廓、遮挡和几何转折。纯色近似，不复现贴图、透明、投影和真实灯光。",
                  layout="reference_left_current_right" if prior else "current",
                  settings=checked, camera=camera, sources=[m for _, m in inputs],
                  clipped=clipped, frames=[])
    with output(dest) as folder:
        for idx, angle in enumerate(opts["angles"]):
            pixels = np.hstack([frames[idx] for frames in sets]) if prior else sets[0][idx]
            path = folder / f"view-{idx+1:02d}.png"
            png(path, pixels)
            report["frames"].append(dict(file=path.name, sha256=sha(path), angles=angle,
                                         measurements=[stats[idx] for stats in observations]))
        if len(report["frames"]) > 1:
            report["sheet"] = overview_sheet(sets, folder)
        report["preview_seconds"] = round(perf_counter() - start, 4)
        raw = (json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
        (folder / "result.json").write_bytes(raw)
    return receipt(dest, report, hashlib.sha256(raw).hexdigest())


def export_preview(result, dest):
    """Copy only this worker's known preview files. The worker never sees a user destination."""
    path = Path(result["output_dir"])
    check(path.parent == CACHE / "previews" and not path.is_symlink(), "预览目录异常")
    with output(dest) as folder:
        sidecar = path / "result.json"
        check(sidecar.is_file() and not sidecar.is_symlink(), "缺少预览记录")
        raw = sidecar.read_bytes()
        check(hashlib.sha256(raw).hexdigest() == result["preview_report_sha256"], "预览记录有变动")
        info = json.loads(raw)
        for idx, row in enumerate(info["frames"]):
            file = path / f"view-{idx+1:02d}.png"
            check(row["file"] == file.name and file.is_file() and not file.is_symlink()
                  and sha(file) == row["sha256"], "预览文件有变动")
            shutil.copyfile(file, folder / file.name)
        if "sheet" in info:
            sheet = path / "overview.png"
            check(info["sheet"]["file"] == sheet.name and sheet.is_file() and not sheet.is_symlink()
                  and sha(sheet) == info["sheet"]["sha256"], "快览总览图有变动")
            shutil.copyfile(sheet, folder / sheet.name)
        (folder / sidecar.name).write_bytes(raw)
    result.update(receipt(dest, info, result["preview_report_sha256"]))


def loft_mesh(group, recipe):
    from fast_capture import collect
    meshes, meta = collect(group.scene, objects=group.objects)
    return meshes, dict(meta, recipe_sha256=digest(recipe))


def command(args):
    from fast_capture import capture
    from station import read_recipe

    check(len(args) >= 2 and args[0] == "--快览", GUIDE)
    inputs = args[2:]
    flags = {}
    counts = {"--灰模": 0, "--视角": 1, "--定尺寸": 2, "--对照": 1, "--输出": 1}
    while inputs:
        flag = inputs.pop(0)
        check(flag in counts and flag not in flags and len(inputs) >= counts[flag], GUIDE)
        n = counts[flag]
        flags[flag] = inputs[:n]
        del inputs[:n]
    angles = read_recipe(flags["--视角"][0]) if "--视角" in flags else None
    size = list(map(int, flags["--定尺寸"])) if "--定尺寸" in flags else None
    opts = settings(angles, size, "--灰模" in flags)
    dest = destination(flags["--输出"][0] if "--输出" in flags else None)
    started = perf_counter()
    from environment_probe import attach_environment
    current = capture(Path(args[1]))
    environment = attach_environment({}, current[1].pop("runtime_devices"))
    prior = capture(Path(flags["--对照"][0])) if "--对照" in flags else None
    if prior:
        prior[1].pop("runtime_devices", None)
    reply = publish(current, prior, opts, dest)
    reply.update(**environment, object_count=current[1]["object_count"], model_sha256=current[1]["model_sha256"],
                 cold_processes=2 if prior else 1, total_seconds=round(perf_counter() - started, 4))
    return reply, 2 if reply["clipped"] else 0
