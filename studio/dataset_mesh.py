"""Read explicit static PMX geometry or an evaluated triangle snapshot. Never import model code."""

import struct
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import numpy as np

from figure_io import mesh
from morpheion_agentkit.core import check
from storage import sha

MAX_BYTES = 512 * 1024 * 1024


class Reader:
    def __init__(self, raw):
        self.data = raw
        self.pos = 0

    def take(self, n):
        start = self.pos
        self.pos += n
        check(0 <= n and self.pos <= len(self.data), "PMX 长度越界")
        return start

    def read(self, fmt):
        parser = struct.Struct("<" + fmt)
        values = parser.unpack_from(self.data, self.take(parser.size))
        return values[0] if len(values) == 1 else values

    def count(self, limit):
        n = self.read("i")
        check(0 <= n <= limit, "PMX 数量异常")
        return n

    def string(self):
        size = self.count(2**22)
        start = self.take(size)
        return self.data[start : self.pos].decode(self.encoding)


def pmx(raw, *, with_alpha=False, with_rig=False):
    """Optionally append diffuse alpha, then static skin influences and bone parents."""
    r = Reader(raw)
    check(
        r.read("4s") == b"PMX " and round(r.read("f"), 5) in (2, 2.1) and r.read("B") == 8,
        "仅支持 PMX 2.0 / 2.1",
    )
    encoding, uv, vi, ti, mi, bi, hi, ri = r.read("8B")
    check(encoding < 2 and uv <= 4 and {vi, ti, mi, bi, hi, ri} <= {1, 2, 4}, "PMX 头错误")
    r.encoding = ("utf-16-le", "utf-8")[encoding]
    for _ in range(4):
        r.string()
    n = r.count(3_000_000)
    check(n > 0, "没有顶点")
    v = np.empty((n, 3))
    if with_rig:
        code = {1: "b", 2: "h", 4: "i"}[bi]
        ids = np.full((n, 4), -1, np.int32)
        weights = np.zeros((n, 4))
        parents = []
    for i in range(n):
        v[i] = r.read("3f")
        r.take(20 + 16 * uv)
        mode = r.read("B")
        check(mode <= 4, "未知蒙皮编码")
        start = r.take((bi, 2 * bi + 4, 4 * bi + 16, 2 * bi + 40, 4 * bi + 16)[mode] + 4)
        if with_rig:
            # SDEF stores two influences plus correction vectors. QDEF stores four.
            count = (1, 2, 4, 2, 4)[mode]
            ids[i, :count] = struct.unpack_from(f"<{count}{code}", raw, start)
            if count == 1:
                weights[i, 0] = 1
            elif count == 2:
                w = struct.unpack_from("<f", raw, start + 2 * bi)[0]
                weights[i, :2] = w, 1 - w
            else:
                weights[i] = struct.unpack_from("<4f", raw, start + 4 * bi)
    m = r.count(30_000_000)
    check(m > 0 and m % 3 == 0 and np.isfinite(v).all(), "PMX 点面无效")
    f = np.frombuffer(raw, dtype="<u" + str(vi), count=m, offset=r.take(m * vi)).reshape(-1, 3)
    check(f.max() < n, "PMX 面索引越界")
    for _ in range(r.count(100_000)):
        r.string()
    parts = []
    alpha = []
    start = 0
    for i in range(r.count(100_000)):
        name = r.string()
        r.string()
        offset = r.take(65 + 2 * ti + 1)
        if with_alpha:
            opacity = struct.unpack_from("<f", raw, offset + 12)[0]
            check(np.isfinite(opacity), "PMX 材质不透明度无效")
            alpha.append(opacity)
        shared = r.read("B")
        check(shared < 2, "未知 toon 类型")
        r.take(1 if shared else ti)
        r.string()
        size = r.count(m)
        check(size % 3 == 0, "材质三角面不完整")
        stop = start + size // 3
        parts.append((name, start, stop))
        start = stop
    check(start == len(f), "PMX 材质范围不符")
    bones = []
    for i in range(r.count(100_000)):
        name = r.string()
        r.string()
        x, y, z = r.read("3f")
        check(np.isfinite([x, y, z]).all(), "PMX 骨坐标无效")
        bones.append((name, [x, z, y]))
        offset = r.take(bi + 4)
        if with_rig:
            parents.append(struct.unpack_from("<" + code, raw, offset)[0])
        flags = r.read("H")
        r.take(bi if flags & 1 else 12)
        if flags & 0x300:
            r.take(bi + 4)
        if flags & 0x400:
            r.take(12)
        if flags & 0x800:
            r.take(24)
        if flags & 0x2000:
            r.take(4)
        if flags & 0x20:
            r.take(bi + 8)
            for _ in range(r.count(100_000)):
                r.take(bi)
                if r.read("B"):
                    r.take(24)
    # Match the existing measurement convention. No skinning, morphs or textures.
    result = v[:, [0, 2, 1]], f, parts, bones
    if with_alpha:
        result = (*result, alpha)
    if with_rig:
        check(np.isfinite(weights).all(), "PMX 蒙皮权重无效")
        return (*result, (ids, weights, np.asarray(parents, dtype=np.int32)))
    return result


def load(path, member=None):
    kind = path.suffix.lower()
    check(kind in {".pmx", ".npz", ".zip"}, "支持 PMX、含 PMX 的 ZIP 或三角网格 NPZ")
    check(kind == ".zip" or member is None, "仅 ZIP 指定成员")
    mark = sha(path)
    info = {"文件摘要": mark}
    if kind == ".npz":
        with ZipFile(path) as z:
            check(sum(t.file_size for t in z.infolist()) <= MAX_BYTES, "NPZ 数据过大")
            check(all(z.namelist().count(k) == 1 for k in ("v.npy", "f.npy")), "NPZ 需唯一 v/f")
        v, f = mesh({"数据": path.name}, path.parent, {"数据摘要": mark})
        parts, bones = [("全网", 0, len(f))], []
        info["模型摘要"] = mark
    else:
        if kind == ".zip":
            with ZipFile(path) as z:
                names = [p.filename for p in z.infolist() if p.filename.lower().endswith(".pmx")]
                if member is None:
                    check(sha(path) == mark, "原包变化")
                    return dict(info, 成员=names), None
                check(names.count(member) == 1, "必须指定唯一的 PMX 成员")
                check(z.getinfo(member).file_size <= MAX_BYTES, "PMX 过大")
                raw = z.read(member)
                info["成员"] = member
        else:
            check(path.stat().st_size <= MAX_BYTES, "PMX 过大")
            raw = path.read_bytes()
        info["模型摘要"] = sha256(raw).hexdigest()
        v, f, parts, bones = pmx(raw)
    check(sha(path) == mark, "测量期间文件变化")
    info.update(
        点数=len(v),
        面数=len(f),
        格式="NPZ" if kind == ".npz" else "PMX",
        坐标="X 横向，负 Y 向前，Z 向上",
    )
    return info, (v, f, parts, bones)


def inspect(path, member=None):
    info, data = load(Path(path), member)
    if data is not None:
        v, f, parts, bones = data
        info.update(
            材质=[{"编号": i, "名称": name, "面数": b - a} for i, (name, a, b) in enumerate(parts)],
            骨=[{"编号": i, "名称": b, "坐标": p} for i, (b, p) in enumerate(bones)],
            包围盒=[v.min(axis=0).tolist(), v.max(axis=0).tolist()],
        )
    return info
