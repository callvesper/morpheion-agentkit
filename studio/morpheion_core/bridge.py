"""Local per-user transport. Only structured, bounded requests, no arbitrary scripts."""

import errno, hashlib, os, socket, stat, struct, sys, tempfile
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


class WorkerError(ValueError):
    """A failed handshake must never authorize a stop or a replay."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _namespace():
    # nsfs identity is shared by all processes in a namespace, including
    # fresh CLI clients. A host PID or a DSH conversation ID would not be.
    try:
        return tuple((s.st_dev, s.st_ino) for s in
                     (os.stat("/proc/self/ns/pid"), os.stat("/proc/self/ns/user")))
    except OSError as exc:
        raise WorkerError("WORKER_NAMESPACE_UNAVAILABLE", "无法核对进程命名空间，请使用独立模式") from exc


def address(path, ui):
    if not sys.platform.startswith("linux"):
        raise ValueError("常驻接口限 Linux；其他平台可直接使用面板")
    # Include the requested runtime path even if we must use a short socket
    # under /tmp. Never merge two distinct private runtimes on fallback.
    preferred = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir())
    if not preferred.is_absolute():
        raise WorkerError("WORKER_RUNTIME_INVALID", "XDG_RUNTIME_DIR 需要绝对路径")
    scope = (str(path.resolve()), str(preferred), os.getuid(), _namespace())
    digest = hashlib.sha256(os.fsencode(repr(scope))).hexdigest()[:24]
    name = ("ui-" if ui else "bg-") + digest + ".sock"
    for base in dict.fromkeys((preferred, Path("/tmp"))):
        root = base / f"morpheion_agentkit-{os.getuid()}"
        endpoint = root / name
        if len(os.fsencode(endpoint)) >= 108:  # Linux sockaddr_un.sun_path
            continue
        try:
            root.mkdir(exist_ok=True, mode=0o700)
            s = root.lstat()
        except OSError as exc:
            if exc.errno in (errno.EROFS, errno.ENOENT, errno.EACCES, errno.ENAMETOOLONG):
                continue
            raise
        if not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() or s.st_mode & 0o077:
            raise WorkerError("WORKER_RUNTIME_UNSAFE", "会话目录必须为本人私有目录")
        if os.access(root, os.W_OK | os.X_OK):
            return str(endpoint)
    raise WorkerError("WORKER_RUNTIME_UNAVAILABLE", "没有可用的私有运行目录，请设置可写的 XDG_RUNTIME_DIR")


def peer(stream):
    pid, uid, _ = struct.unpack("3i", stream.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise PermissionError("只接受同一用户的会话")
    if pid <= 0:
        raise WorkerError("WORKER_PEER_INVISIBLE", "对端 PID 在当前命名空间不可见")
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


def request(endpoint, op, progress=None, timeout=900, *, expected_pid=None, **kwargs):
    info = os.lstat(endpoint)
    if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
        raise WorkerError("WORKER_ENDPOINT_UNSAFE", "会话路径不是本人的套接字")
    with socket.socket(socket.AF_UNIX) as stream:
        stream.settimeout(timeout)
        stream.connect(endpoint)
        pid = peer(stream)
        if expected_pid is not None and pid != expected_pid:
            raise WorkerError("WORKER_PEER_CHANGED", "连接的后台已变化，未发送操作")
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
                raise WorkerError("WORKER_IDENTITY_MISMATCH", "会话标识不一致，未自动重放操作")
            return data
