"""Local per-user transport. Only structured, bounded requests, no arbitrary scripts."""

import hashlib, os, socket, stat, struct, sys, tempfile
from . import json_io as json
from pathlib import Path

VERSION = 1
MAX_PACKET = 12 * 1024 * 1024


def stamp(p):
    s = p.stat()
    fields = [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]
    # Windows ctime is creation time. Equal-length edits can keep every field.
    if os.name == "nt":
        with p.open("rb") as stream:
            fields.append(hashlib.file_digest(stream, "sha256").hexdigest())
    return fields


def address(path, ui):
    if not sys.platform.startswith("linux"):
        raise ValueError("常驻接口限 Linux；其他平台可直接使用面板")
    base = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
    root = base / f"morpheion_agentkit-{os.getuid()}"
    root.mkdir(exist_ok=True, mode=0o700)
    s = root.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
        raise ValueError("会话目录必须为本人私有目录")
    digest = hashlib.sha256(os.fsencode(path.resolve())).hexdigest()[:20]
    return str(root / (("ui-" if ui else "bg-") + digest + ".sock"))


def peer(stream):
    pid, uid, _ = struct.unpack("3i", stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise PermissionError("只接受同一用户的会话")
    return pid


def put(stream, data):
    b = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    if not 0 < len(b) <= MAX_PACKET:
        raise ValueError("请求或报告超出 12 MiB")
    stream.sendall(struct.pack("!I", len(b)) + b)


def get(stream):
    def read(n):
        b = bytearray()
        while len(b) < n:
            part = stream.recv(n - len(b))
            if not part:
                raise ConnectionError("会话已断开")
            b.extend(part)
        return b

    n = struct.unpack("!I", read(4))[0]
    if not 0 < n <= MAX_PACKET:
        raise ValueError("无效的数据包")
    return json.loads(read(n))


def request(endpoint, op, progress=None, timeout=900, **kwargs):
    with socket.socket(socket.AF_UNIX) as stream:
        stream.settimeout(timeout)
        stream.connect(endpoint)
        pid = peer(stream)
        put(stream, dict(v=VERSION, op=op, **kwargs))
        while True:
            data = get(stream)
            if "progress" in data:
                if progress:
                    progress(*data["progress"])
                continue
            if data.get("error"):
                raise ValueError(data["error"])
            if data.get("pid") != pid:
                raise ValueError("会话标识不一致")
            return data
