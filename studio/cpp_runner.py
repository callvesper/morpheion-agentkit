"""Build an explicitly supplied C++ source outside Blender. Only bounded binary geometry leaves the worker."""

import ctypes as ct
import errno
import hashlib
from morpheion_core import json_io as json
import math
import os
from pathlib import Path
import platform
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from time import monotonic

from morpheion_core.core import check
from morpheion_core.routes import number

HERE = Path(__file__).resolve().parent
SDK = HERE / "cpp"
FLAGS = [
    "-std=c++17",
    "-O1",
    "-static",
    "-pipe",
    "-s",
    "-ffp-contract=off",
    "-Wall",
    "-Wextra",
    "-Werror=return-type",
]
MAX_SOURCE = 256 * 1024
MAX_STREAM = 12 * 1024 * 1024


def bundled_source(code):
    """Resolve the fixed cranial adapter before hashing, including raw SDK calls.

    No user include path is resolved. Only the built-in portrait source is
    provided to the isolated compiler and its contents enter the replay key.
    """
    marker = b'#include "head.cpp"'
    if code.rstrip().rsplit(b"\n", 1)[-1] == marker:
        source = HERE / "samples" / "head.cpp"
        check(source.is_file() and not source.is_symlink(), "缺少内置头坯源码")
        code = code.rstrip().removesuffix(marker) + source.read_bytes()
        check(len(code) <= MAX_SOURCE, "展开后的头坯源码超过 256 KiB")
    return code


def load_source(arg):
    if arg == "-":
        code = sys.stdin.read(MAX_SOURCE + 1).encode()
    else:
        path = Path(arg)
        check(
            path.suffix.lower() in (".cc", ".cpp", ".cxx") and path.is_file() and not path.is_symlink(),
            "请明确指定普通 .cpp/.cc/.cxx 文件，或 - 读取一段 C++ 源码",
        )
        with path.open("rb") as f:
            code = f.read(MAX_SOURCE + 1)
    check(0 < len(code) <= MAX_SOURCE and b"\0" not in code, "需要 1–256 KiB 以内的非空 UTF-8 源码")
    return bundled_source(code.decode("utf-8-sig").encode())


def required(name):
    result = shutil.which(name, path="/usr/bin:/bin")
    check(result, f"函数生成需要 {name}。当前环境缺失，未执行源码")
    return str(Path(result).resolve())


def worker_filter(fd):
    """Install before the first instruction of the static program, including global constructors."""
    sec = ct.CDLL("libseccomp.so.2")
    sec.seccomp_init.restype = ct.c_void_p
    sec.seccomp_init.argtypes = [ct.c_uint32]
    sec.seccomp_rule_add.argtypes = [ct.c_void_p, ct.c_uint32, ct.c_int, ct.c_uint]
    sec.seccomp_syscall_resolve_name.argtypes = [ct.c_char_p]
    sec.seccomp_export_bpf.argtypes = [ct.c_void_p, ct.c_int]
    sec.seccomp_release.argtypes = [ct.c_void_p]
    ctx = sec.seccomp_init(0x00050000 | errno.EPERM)
    check(ctx, "无法初始化函数运行限制")
    try:
        # No file opens, threads, network or process creation. stdout/stderr are size-limited files.
        names = (
            "execve read write writev close fstat newfstatat lseek exit exit_group brk mmap mprotect "
            "munmap madvise mremap arch_prctl set_tid_address set_robust_list rseq prlimit64 getrandom "
            "futex getpid gettid clock_gettime rt_sigprocmask rt_sigaction rt_sigreturn readlink wait4 waitid"
        )
        for name in names.split():
            nr = sec.seccomp_syscall_resolve_name(name.encode())
            if nr >= 0:
                check(sec.seccomp_rule_add(ctx, 0x7FFF0000, nr, 0) == 0, "无法设置系统调用限制")
        check(sec.seccomp_export_bpf(ctx, fd) == 0, "无法启用函数运行限制")
        os.lseek(fd, 0, 0)
    finally:
        sec.seccomp_release(ctx)


def invoke(folder, command, building=False):
    check(sys.platform == "linux" and sys.byteorder == "little", "需要小端 Linux 环境")
    cpu, mem, limit = (24, 1536, 24 * 1024 * 1024) if building else (5, 384, MAX_STREAM)
    argv = [
        required("prlimit"),
        f"--cpu={cpu}:{cpu + 1}",
        f"--as={mem * 1024 * 1024}",
        "--core=0",
        f"--fsize={limit}:{limit}",
        "--nofile=64",
        "--",
        required("bwrap"),
        "--die-with-parent",
        "--unshare-all",
        "--unshare-user",
        "--disable-userns",
        "--new-session",
        "--cap-drop",
        "ALL",
        "--clearenv",
    ]
    with (
        tempfile.TemporaryFile() as out,
        tempfile.TemporaryFile() as err,
        tempfile.TemporaryFile() as filt,
    ):
        keep = ()
        if building:
            # gcc and ld are resolved inside the toolchain mount. Do not expose procfs.
            for name in ("/usr/bin", "/usr/include", "/usr/lib", "/usr/lib64", "/usr/libexec"):
                if Path(name).is_dir():
                    argv.extend(["--ro-bind", name, name])
            for link in ("bin", "lib", "lib64"):
                argv.extend(["--symlink", "usr/" + link, "/" + link])
            argv.extend(
                [
                    "--setenv",
                    "PATH",
                    "/usr/bin",
                    "--dev",
                    "/dev",
                    "--size",
                    str(32 * 1024 * 1024),
                    "--tmpfs",
                    "/tmp",
                    "--bind",
                    str(folder),
                    "/work",
                    "--chdir",
                    "/work",
                ]
            )
        else:
            worker_filter(filt.fileno())
            keep = (filt.fileno(),)
            argv.extend(
                [
                    "--ro-bind",
                    str(folder / "generator"),
                    "/gen",
                    "--remount-ro",
                    "/",
                    "--seccomp",
                    str(filt.fileno()),
                ]
            )
        stage = "编译" if building else "函数求值"
        try:
            proc = subprocess.run(
                [*argv, "--", *command],
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
                timeout=cpu + 5,
                pass_fds=keep,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError(stage + " 超时，已中止") from exc
        err.seek(0)
        log = err.read(2400).decode("utf8", "replace").strip(" \r\n")
        if proc.returncode and not building and "\t" in log:
            # Driver marks parameter names separately so both vocabularies survive.
            parts = log.split("\t")
            for i in range(1, len(parts), 2):
                key = json.field(parts[i])
                if key and key != parts[i]:
                    parts[i] = f"{key}（{parts[i]}）"
            log = "".join(parts)
        check(
            proc.returncode == 0,
            f"{stage}失败 ({proc.returncode}) " + (log or "检查资源上限、断言或运行限制"),
        )
        out.seek(0)
        data = out.read(limit + 1)
        check(len(data) <= limit, stage + " 输出过大")
        return data, log


def stamp(path):
    s = path.stat()
    return [s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def local_cache():
    root = Path("/tmp") / ("morpheion_agentkit-cpp-" + str(os.getuid()))
    root.mkdir(mode=0o700, exist_ok=True)
    s = root.lstat()
    check(
        stat.S_ISDIR(s.st_mode) and s.st_uid == os.getuid() and not s.st_mode & 0o077,
        "函数编译缓存需要本人私有目录",
    )
    return root


def compile_code(root, code, rebuild):
    compiler = required("g++")
    sources = {name: (SDK / name).read_bytes() for name in ("form.hpp", "driver.cpp")}
    sources["shape.cpp"] = code
    key = hashlib.sha256(
        repr(
            [
                compiler,
                "no-proc-v1",
                stamp(Path(compiler)),
                platform.machine(),
                FLAGS,
                *[hashlib.sha256(x).hexdigest() for x in sources.values()],
            ]
        ).encode()
    ).hexdigest()
    dest = root / key
    binary = dest / "generator"
    record = dest / "build.json"
    if not rebuild and record.is_file() and not record.is_symlink() and not dest.is_symlink():
        try:
            meta = json.loads(record.read_text())
            if (
                meta["id"] == key
                and binary.is_file()
                and not binary.is_symlink()
                and meta["sha256"] == sha(binary)
                and all(stamp(Path(k)) == v for k, v in meta["deps"].items())
            ):
                os.utime(record, None)
                return dest, True, meta["warnings"]
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
    with tempfile.TemporaryDirectory(dir=root) as d:
        folder = Path(d)
        for name, data in sources.items():
            (folder / name).write_bytes(data)
        _, log = invoke(
            folder, [compiler, *FLAGS, "-MD", "-MF", "deps", "-o", "generator", "driver.cpp"], True
        )
        exe = folder / "generator"
        check(
            exe.is_file() and not exe.is_symlink() and exe.stat().st_size <= 16 * 1024 * 1024,
            "编译结果异常或过大",
        )
        deps = (folder / "deps").read_text().replace("\\\n", " ").split()
        files = {p: stamp(Path(p)) for p in deps if p.startswith("/usr/")}
        meta = {"id": key, "sha256": sha(exe), "deps": files, "warnings": log}
        check(not dest.is_symlink(), "编译缓存不能为链接")
        dest.mkdir(mode=0o700, exist_ok=True)
        exe.chmod(0o500)
        exe.replace(binary)
        (folder / "record").write_text(json.dumps(meta))
        (folder / "record").replace(record)
    # Only remove our own disposable compiler products, never a recipe or a model.
    valid = [
        f
        for f in root.glob("*/build.json")
        if len(f.parent.name) == 64
        and all(ch in "0123456789abcdef" for ch in f.parent.name)
        and not f.parent.is_symlink()
    ]
    for f in sorted(valid, key=lambda x: x.stat().st_mtime_ns, reverse=True)[16:]:
        if f.parent != dest:
            (f.parent / "generator").unlink(missing_ok=True)
            f.unlink(missing_ok=True)
            if not any(f.parent.iterdir()):
                f.parent.rmdir()
    return dest, False, log


class Reader:
    def __init__(self, data):
        self.buf = data
        self.pos = 0

    def take(self, n):
        check(0 <= n <= len(self.buf) - self.pos, "函数返回的几何数据不完整")
        self.pos += n
        return self.buf[self.pos - n : self.pos]

    def count(self, maximum):
        n = struct.unpack("<I", self.take(4))[0]
        check(n <= maximum, "函数字段超限")
        return n

    def text(self):
        s = self.take(self.count(128)).decode()
        check(s.isprintable() and s.strip(), "函数名称无效")
        return s

    def value(self):
        v = struct.unpack("<d", self.take(8))[0]
        check(math.isfinite(v), "函数数据含非有限值")
        return v

    def peak(self):
        return [self.value() for _ in range(3)]


def generate(code, params, density=1, tolerance=0.0, rebuild=False):
    check(sys.platform == "linux", "C++ 用户源码需要小端 Linux 安全隔离，未执行。请使用 JSON 放样等工具")
    import fcntl
    from morpheion_core.function_mesh import pack, KINDS

    check(type(params) is dict and len(params) <= 64, "参数需为至多 64 个键值对")
    check(type(density) is int and 1 <= density <= 32, "倍率需为 1–32 的整数")
    tolerance = number(tolerance, 0, 1e4, "误差")
    argv = ["/gen", str(float(tolerance)), str(density)]
    for name, v in sorted(params.items()):
        check(
            isinstance(name, str) and name.strip() and name.isprintable() and len(name.encode()) <= 128,
            "参数名无效",
        )
        argv.extend([name, str(float(number(v, -1e9, 1e9, "参数 " + name)))])
    code = bundled_source(code)
    root = local_cache()
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        start = monotonic()
        dest, cached, log = compile_code(root, code, rebuild)
        mid = monotonic()
        data, err = invoke(dest, argv)
        end = monotonic()
    r = Reader(data)
    check(r.take(4) == b"YF02", "函数输出格式不符，请勿向标准输出打印")
    names = {}
    for _ in range(r.count(64)):
        name = r.text()
        check(name not in names, "函数参数重复")
        a, b, c, d = (r.value() for _ in range(4))
        check(c <= a <= d and c <= b <= d and a == params.get(name, b), "参数回读不一致")
        names[name] = [a, b, c, d]
    check(set(params) <= set(names), "函数有未读参数")
    key = hashlib.sha256(code).hexdigest()
    values = {k: v[0] for k, v in names.items()}
    summary = dict(
        源摘要=key,
        编译标识=dest.name,
        复用编译=cached,
        编译或查验秒=round(mid - start, 4),
        求值秒=round(end - mid, 4),
        参数=values,
        倍率=density,
        误差要求mm=tolerance or None,
    )
    if log or err:
        summary["诊断"] = [s for s in (log, err) if s]
    parts = []
    total = 0
    for _ in range(r.count(12)):
        name, mat = r.text(), r.text()
        kind, capped, wall = KINDS[r.count(len(KINDS) - 1)], bool(r.count(1)), r.value()
        u, v, u0, v0 = (r.count(4096) for _ in range(4))
        metrics = [r.peak() for _ in range(6)]
        n, m = r.count(65536), r.count(131072)
        total += n
        check(total <= 250000, "组合超过 25 万点")
        info = dict(
            类型=kind,
            格数=[u, v],
            起始格数=[u0, v0],
            封口=capped,
            点数=n,
            直建面数=m,
            源摘要=key,
            参数=values,
            测量=metrics,
            采样=[density, tolerance],
        )
        blob = r.take(n * 24 + m * 20)
        check(not tolerance or (kind != "直建" and metrics[0][0] <= tolerance), "函数未满足误差要求")
        parts.append(dict(名称=name, 材质=mat, 厚度=wall, 形体=dict(函数面=pack(info, blob))))
    check(parts and r.pos == len(data), "函数输出多余数据或没有部件")
    return dict(部件=parts), summary, names
