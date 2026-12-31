"""Read untouched solid-view screenshots; the sidebar and window edges are out of the sample."""

from hashlib import sha256
from morpheion_core import json_io as json
from pathlib import Path
import shutil
import subprocess
import numpy as np

from morpheion_core.core import check
from storage import sha

# Both the capture and the later audit use the same pixels in the private 1600x1000 display.
ROI = (60, 80, 1020, 870)
REPEATS = 3
MAX_READS = 16


def pixels(filename):
    reader = shutil.which("magick") or shutil.which("convert")
    check(reader, "读取灰模截图需要 ImageMagick")
    raw = subprocess.check_output([reader, str(filename.resolve()), "-depth", "8", "rgb:-"])
    check(len(raw) == 1600 * 1000 * 3, "隔离视口尺寸不符")
    x0, y0, x1, y1 = ROI
    return np.frombuffer(raw, np.uint8).reshape(1000, 1600, 3)[y0:y1, x0:x1].copy()


def settled(history, sample):
    return REPEATS <= len(history) <= MAX_READS and history[-REPEATS:] == [sample] * REPEATS


def capture(shot, folder, title, aa, light):
    """Let Blender draw between reads. A fixed timer can capture only part of the AA passes."""
    filename = folder / (title + ".png")
    status = filename.with_suffix(".json")
    history = []
    for _ in range(MAX_READS):
        shot(title)
        sample = sha256(pixels(filename)).hexdigest()
        history.append(sample)
        if settled(history, sample):
            data = json.loads(status.read_bytes())
            check(
                data["pixel_provenance"] == "FITTED" and data["sha256"] == sha(filename),
                "灰模截图有变化",
            )
            data.update(灰模取样=dict(区域=ROI, 抗锯齿=aa, 照明=light, 逐次摘要=history))
            status.write_text(json.dumps(data, ensure_ascii=False))
            return
        yield 0.35
    raise ValueError("灰模视口未稳定，停止比较 " + title)


def verify_sample(meta, image):
    proof = meta.get("灰模取样", {})
    history = proof.get("逐次摘要", [])
    check(
        proof.get("区域") == list(ROI)
        and proof.get("抗锯齿") == "8"
        and proof.get("照明") == "paint.sl"
        and type(history) is list
        and all(type(h) is str and len(h) == 64 for h in history)
        and settled(history, sha256(image).hexdigest()),
        "灰模取样缺少同一区域连续三次一致的读数，需重新截图",
    )
    return len(history)


def compare(left, right):
    photos = []
    counts = []
    first = None
    for name in (left, right):
        filename = Path(name)
        meta = json.loads(filename.with_suffix(".json").read_bytes())
        check(
            meta["pixel_provenance"] == "FITTED" and meta["sha256"] == sha(filename), "灰模截图有变化"
        )
        data = (meta["相机"], meta["复查校验"], meta.get("档位"))
        check(first is None or first == data, "相机、姿势或复查数据不一致")
        first = data
        image = pixels(filename)
        counts.append(verify_sample(meta, image))
        photos.append(image.astype(np.int16))
    diff = np.abs(photos[0] - photos[1]).max(axis=2)
    return dict(
        范围="同机位 Solid 灰模，左上为原点，x [60,1020)，y [80,870)，8 位 RGB，含轮廓与遮挡",
        各网取样次数=counts,
        连续一致次数=REPEATS,
        像素数=diff.size,
        单通道最大差=int(diff.max()),
        平均最大通道差=round(float(diff.mean()), 6),
        差值大于8的像素数=int(np.count_nonzero(diff > 8)),
    )
