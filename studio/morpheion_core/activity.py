"""Local, best-effort operation counts. Never serialize arguments, paths or exceptions."""

import atexit
import functools
import hashlib
from . import json_io as json
import os
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = threading.Lock()
BATCH = {}
START = time.monotonic()


SESSION_ENV = "MORPHEION_AGENTKIT_SESSION"


def session_id(value=None):
    """Opaque group, never a session name or workspace path on disk."""
    if value is None:
        value = os.environ.get(SESSION_ENV) or f"parent:{os.getppid()}:{time.strftime('%Y-%m-%d')}"
    return "s_" + hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:20]


def directory():
    override = os.environ.get("MORPHEION_AGENTKIT_LOG_DIR")
    return Path(override) if override else ROOT / ".work" / "activity"


def emit(event, **values):
    if os.environ.get("MORPHEION_AGENTKIT_LOG") == "0":
        return
    try:
        if not ROOT.is_dir() and not os.environ.get("MORPHEION_AGENTKIT_LOG_DIR"):
            return
        root = directory()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink():
            return
        now = time.time()
        record = dict(version=1, time=now, event=event, pid=os.getpid(), **values)
        line = (json.dumps(record, allow_nan=False, separators=(",", ":")) + "\n").encode()
        file = root / time.strftime("%Y-%m-%d.jsonl", time.localtime(now))
        if file.is_symlink() or (file.exists() and not file.is_file()):
            return
        fd = os.open(file, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except (ValueError, OSError, TypeError, OverflowError):
        # A read-only distribution must still work.
        pass


def flush():
    global START
    with LOCK:
        batch = BATCH.copy()
        BATCH.clear()
        START = time.monotonic()
    for name, (count, errors, ns, blocked) in batch.items():
        emit("api", op=name, count=count, errors=errors, ms=round(ns / 1e6, 3), blocked=blocked)


def measured(fn):
    """Count even direct Python calls. Aggregate hot loops instead of recording vertices."""
    name = fn.__module__.split(".")[-1] + "." + fn.__qualname__

    @functools.wraps(fn)
    def call(*a, **kw):
        if os.environ.get("MORPHEION_AGENTKIT_LOG") == "0":
            return fn(*a, **kw)
        start = time.perf_counter_ns()
        failed = 1
        blocked = False
        try:
            result = fn(*a, **kw)
            failed = 0
            if isinstance(result, dict):
                blocked = (
                    result.get("通过") is False
                    or isinstance(result.get("拦截"), list)
                    and bool(result["拦截"])
                )
            return result
        finally:
            elapsed = time.perf_counter_ns() - start
            with LOCK:
                row = BATCH.setdefault(name, [0, 0, 0, 0])
                row[0] += 1
                row[1] += failed
                row[2] += elapsed
                row[3] += int(blocked)
            if time.monotonic() - START >= 30:
                flush()

    return call


atexit.register(flush)
