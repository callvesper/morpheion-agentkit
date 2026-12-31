"""Advisory locks for local morpheion-agentkit writers, released by closing the handle."""
from contextlib import contextmanager
import os
from pathlib import Path
import stat
import time

MARKER = ".morpheion_agentkit.lock"


def check_path(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"锁路径不能是链接或重解析点 {path}")


@contextmanager
def exclusive(path, *, directory=False, wait=False):
    path = Path(path)
    check_path(path)
    if os.name == "nt":
        import ctypes
        import msvcrt
        from ctypes import wintypes
        # All writers of a directory use the same persistent marker. Do not
        # delete it on release: queued writers must keep locking the same file.
        if directory:
            path = path / MARKER
            check_path(path)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_BINARY, 0o600)
        try:
            # LockFile reports ERROR_LOCK_VIOLATION directly, including under Wine.
            lock = ctypes.WinDLL("kernel32", use_last_error=True).LockFile
            lock.argtypes = [wintypes.HANDLE] + [wintypes.DWORD] * 4
            lock.restype = wintypes.BOOL
            handle = msvcrt.get_osfhandle(fd)
            while not lock(handle, 0, 0, 1, 0):
                error = ctypes.get_last_error()
                if error != 33:
                    raise ctypes.WinError(error)
                if not wait:
                    raise BlockingIOError("目录正在使用")
                time.sleep(.05)
            yield
        finally:
            os.close(fd)
    else:
        import fcntl
        mode = os.O_DIRECTORY | os.O_RDONLY if directory else os.O_RDWR | os.O_CREAT
        fd = os.open(path, mode | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
            yield
        finally:
            os.close(fd)
