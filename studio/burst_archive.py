"""Resumable stills. Each frame is published with its original camera note in one directory."""

from file_lock import exclusive, MARKER
from morpheion_core import json_io as json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path

from morpheion_core import burst
from morpheion_core.core import check
from morpheion_core.routes import number
from gallery import signature
from pick_cli import image_proof
from storage import canonical, digest, sha

ORDER = "order.json"
FRAMES = "frames"
MOVIE = "movie"
SHOT = "capture.png"


def plain(path):
    check(not path.is_symlink() and all(not p.is_symlink() for p in path.parents), "路径中不可有链接")
    return path


def read(path):
    check(plain(path).is_file() and path.stat().st_size <= 16 * 1024**2, "记录不全或过大 " + path.name)
    return json.loads(path.read_bytes())


def write(path, value):
    with path.open("x", encoding="utf8") as file:
        file.write(canonical(value) + "\n")


@contextmanager
def lock(root, create=False):
    check(".." not in root.parts and not root.is_symlink(), "请用直接的本地路径")
    plain(root)
    if create:
        root.mkdir(parents=True, exist_ok=True)
    check(root.is_dir(), "缺少连拍目录")
    try:
        with exclusive(root, directory=True):
            yield
    except BlockingIOError as exc:
        raise ValueError("连拍目录正在使用") from exc


def header(meta):
    check(
        type(meta) is dict
        and set(meta) == {"类型", "来源", "连拍", "摄影", "时间", "条件", "设备", "求值器"}
        and meta["类型"] == "连拍/1",
        "不支持此连拍记录",
    )
    signature(meta["来源"])
    burst.name(meta["求值器"])
    clock = meta["时间"]
    spec = burst.parameters(meta["连拍"], meta["摄影"], clock["范围"], clock["源帧率"], clock["基准"])
    check(
        spec == meta["条件"]
        and type(meta["设备"]) is list
        and len(meta["设备"]) == len(meta["连拍"]["机灯"])
        and all(signature(k) for k in meta["设备"]),
        "机灯、时间或画幅不一致",
    )
    return meta


def open_job(root, expected=None, create=False):
    check(plain(root).is_dir(), "缺少连拍目录")
    names = {p.name for p in root.iterdir()}
    if os.name == "nt":
        names.discard(MARKER)
    check(names <= {ORDER, FRAMES, MOVIE}, "请单独指定新的或原有的连拍目录")
    order = plain(root / ORDER)
    if create and not names:
        meta = header(expected)
        # Never replace an existing order. A failure leaves no partially written job.
        with tempfile.TemporaryDirectory(dir=root.parent) as folder:
            p = Path(folder) / ORDER
            write(p, {"内容": meta, "摘要": digest(meta)})
            os.link(p, order)
    note = read(order)
    meta = header(note["内容"])
    key = digest(meta)
    check(
        key == note["摘要"] and (expected is None or digest(expected) == key),
        "工作单、来源、机灯或摄影环境不同，请用新目录",
    )
    folder = plain(root / FRAMES)
    if create:
        folder.mkdir(exist_ok=True)
    check(folder.is_dir(), "缺少逐帧目录")
    existing = sorted(p.name for p in folder.iterdir())
    count = len(existing)
    n = meta["条件"]["取景数"]
    check(count <= n and existing == [f"{i:06}" for i in range(1, count + 1)], "帧段不连续或有重名项")
    check((create and MOVIE not in names) or count == n, "连拍尚未完结或成片缺帧")
    return meta, key, count


def frame(root, meta, key, row):
    name = f"{row['序号']:06}"
    folder = plain(root / FRAMES / name)
    check(
        folder.is_dir() and set(p.name for p in folder.iterdir()) == {SHOT, "capture.json"},
        "帧目录内容异常 " + name,
    )
    path = folder / SHOT
    rec = image_proof(path, meta["来源"])
    check(rec.pop("整帧校验", None) == digest(rec), "实拍记录被改 " + name)
    job = meta["连拍"]
    k = row["镜次"]
    sample = rec["连拍"]
    i, j = meta["条件"]["机灯序号"][k]
    view = meta["摄影"]["机位"][i]
    check(
        rec["机位"] == view
        and rec["尺寸"] == view["尺寸"]
        and rec["时刻"] == row["时刻"]
        and rec["灯光"] == meta["摄影"]["灯组"][j]["名称"]
        and rec["摄影"] == digest(meta["摄影"])
        and rec["设备"] == meta["设备"][k]
        and rec["引擎"] == "BLENDER_EEVEE_NEXT"
        and number(rec["投影峰差px"], 0, 1, "投影峰差") < 0.12
        and signature(rec["画面"]["抽样摘要"])
        and rec["工作单"] == key,
        "取景条件不同 " + name,
    )
    check(
        set(sample) == set(row) | {"形体", "点位mm"}
        and all(row[k] == sample[k] for k in row)
        and signature(sample["形体"])
        and len(sample["点位mm"]) == len(job["观察点"])
        and all(
            type(p) is list and len(p) == 3 and all(number(x, -1e12, 1e12, "坐标") == x for x in p)
            for p in sample["点位mm"]
        ),
        "求值记录不同 " + name,
    )
    return dict(
        实拍=rec["sha256"],
        记录=sha(path.with_suffix(".json")),
        实测=sample,
        投影峰差px=rec["投影峰差px"],
        出图秒=number(rec["出图秒"], 0, 1.0e6, "出图秒"),
        抽样=rec["画面"]["抽样摘要"],
    )


def sequence(root):
    meta, key, n = open_job(root)
    rows = [frame(root, meta, key, r) for r in burst.schedule(meta["连拍"])]
    items = [r["实测"] for r in rows]
    return dict(
        工作单=key,
        来源=meta["来源"],
        取景数=n,
        尺寸=meta["条件"]["尺寸"],
        帧率=meta["条件"]["帧率"],
        形体时序=digest(items),
        实拍时序=digest(rows),
        投影峰差px=max(r["投影峰差px"] for r in rows),
        不同形体=len({r["形体"] for r in items}),
        不同画面抽样=len({r["抽样"] for r in rows}),
        观察=burst.motion(meta["连拍"], [r["点位mm"] for r in items]),
        出图秒=sum(r["出图秒"] for r in rows),
    ), meta


class Record:
    def __init__(self, root, mode):
        self.root = root
        self.mode = mode
        self.known = 0
        self.added = 0

    def start(self, meta):
        self.meta = header(meta)
        if self.mode != "预检":
            _, self.key, self.known = open_job(self.root, meta, self.mode == "连拍")
        return self.known

    def take(self, sample, shoot):
        i = sample["序号"]
        if self.mode == "预检":
            return
        if i > self.known:
            check(self.mode == "连拍", "回装缺少实拍")
            dest = self.root / FRAMES / f"{i:06}"
            check(not dest.exists() and not dest.is_symlink(), "保留已有帧")
            with tempfile.TemporaryDirectory(dir=self.root.parent) as temp:
                piece = Path(temp) / "单帧"
                piece.mkdir()
                info = shoot(piece / SHOT)
                info.update(工作单=self.key, 连拍=sample)
                info["整帧校验"] = digest(info)
                (piece / "capture.json").write_text(canonical(info) + "\n", encoding="utf8")
                piece.rename(dest)
            self.added += 1
        row = {k: sample[k] for k in ("序号", "时刻", "镜次")}
        found = frame(self.root, self.meta, self.key, row)
        check(found["实测"] == sample, f"第 {i} 张对应的求值形体或观察点变化")
