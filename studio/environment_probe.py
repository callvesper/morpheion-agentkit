"""Best-effort capabilities. Results are hints, never permission to run code or render."""

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import sys
import tempfile
import time

from storage import CACHE, ROOT

CACHE_SECONDS = 900
JSON_ROUTES = ("help loft", "example knob", "views --quick model.blend")


def _stamp(path):
    try:
        s = Path(path).stat()
        return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns)
    except (OSError, TypeError):
        return None


def _programs():
    return {key: shutil.which(name, path="/usr/bin:/bin")
            for key, name in (("gpp", "g++"), ("bwrap", "bwrap"), ("prlimit", "prlimit"))}


def userns_preflight():
    """Inspect the actual sysctl mount without attempting a write or changing namespace policy."""
    if sys.platform != "linux":
        return "unsupported"
    try:
        mount = os.statvfs("/proc/sys/user/max_user_namespaces")
        return "read_only" if mount.f_flag & os.ST_RDONLY else "unconfirmed"
    except (OSError, AttributeError):
        return "unknown"


def _key():
    # Hash local identities, never publish paths, process IDs, or environment values.
    names = [ROOT / "environment_probe.py", ROOT / "cpp_runner.py", ROOT / "devices.py",
             *list(_programs().values()), shutil.which("g++"), os.getenv("BLENDER"),
             "/dev/nvidiactl"]
    token = [sys.platform, sys.byteorder, platform.machine(), userns_preflight(), [_stamp(path) for path in names],
             os.getenv("CUDA_VISIBLE_DEVICES"), os.getenv("NVIDIA_VISIBLE_DEVICES")]
    if sys.platform == "linux":
        try:
            token.append([line for line in Path("/proc/self/status").read_bytes().splitlines()
                          if line.startswith((b"CapEff:", b"Seccomp:", b"NoNewPrivs:", b"Seccomp_filters:"))])
        except OSError:
            pass
        # A parent can disable nested user namespaces without a visible
        # change to UID/GID maps, seccomp flags or the child's own sysctl.
        try:
            user_namespace = os.stat("/proc/self/ns/user")
            token.extend([user_namespace.st_dev, user_namespace.st_ino])
        except OSError:
            pass
    return hashlib.sha256(repr(token).encode()).hexdigest()[:24]


def _cache(kind, value=None):
    """Read/write disposable per-installation hints. Read-only workspaces still work."""
    try:
        root = CACHE / "environment"
        if CACHE.is_symlink() or root.is_symlink():
            return None
        if value is not None:
            root.mkdir(parents=True, mode=0o700, exist_ok=True)
        info = root.lstat()
        if not stat.S_ISDIR(info.st_mode) or (os.name == "posix" and
                (info.st_uid != os.getuid() or info.st_mode & 0o077)):
            return None
        target = root / (kind + "-" + _key() + ".json")
        if value is None:
            info = target.lstat()
            if (stat.S_ISREG(info.st_mode) and info.st_size <= 8192
                    and 0 <= time.time() - info.st_mtime <= CACHE_SECONDS):
                data = json.loads(target.read_bytes())
                if type(data) is dict:
                    return data
        else:
            with tempfile.TemporaryDirectory(dir=root) as stage:
                path = Path(stage) / "hint"
                path.write_text(json.dumps(value, allow_nan=False), encoding="utf8")
                path.replace(target)
    except (OSError, ValueError, TypeError, RecursionError):
        pass
    return None


def cpp_failure(exc, stage="compile"):
    """Map known diagnostics to stable issue IDs, excluding compiler output and file paths."""
    msg = str(exc).lower()
    for name, issue in (("g++", "GPP_MISSING"), ("bwrap", "BWRAP_MISSING"), ("prlimit", "PRLIMIT_MISSING")):
        if "需要 " + name in msg and "缺失" in msg:
            return issue
    if "libseccomp" in msg:
        return "SECCOMP_MISSING"
    if "bwrap:" in msg or "bubblewrap" in msg:
        if "--disable-userns" in msg and any(w in msg for w in ("unknown option", "unrecognized", "unsupported")):
            return "BWRAP_DISABLE_USERNS_UNSUPPORTED"
        if "max_user_namespaces" in msg and ("cannot open" in msg or "sysctl" in msg):
            return ("BWRAP_DISABLE_USERNS_READ_ONLY" if "read-only file system" in msg
                    else "BWRAP_DISABLE_USERNS_DENIED")
        if "/proc" in msg and "mount" in msg:
            return "BWRAP_PROC_DENIED"
        return "BWRAP_UNAVAILABLE"
    if "小端 linux" in msg:
        return "CPP_UNSUPPORTED_PLATFORM"
    if any(t in msg for t in ("cannot find -l", "cannot find crt", "cannot find /usr/lib",
                              "cannot open shared object file", "fatal error: cstdio:")):
        return "CPP_LIBRARIES_MISSING"
    return "CPP_COMPILE_FAILED" if stage == "compile" else "CPP_RUN_FAILED"


def cpp_probe(*, refresh=False):
    """Compile a fixed tiny static program and actually run it under the normal seccomp rules."""
    if not refresh:
        cached = _cache("cpp")
        if cached and set(cached) == {"ready", "tools", "compiled", "ran", "issues", "routes", "cache_hit", "disable_userns"}:
            return dict(cached, cache_hit=True)
    policy = dict(required=True, sysctl_mount=userns_preflight(), checked=False)
    tools, issues = {}, []
    compiled = ran = False
    try:
        tools = {k: bool(v) for k, v in _programs().items()}
        if sys.platform != "linux" or sys.byteorder != "little":
            issues.append("CPP_UNSUPPORTED_PLATFORM")
        else:
            issues.extend(k.upper() + "_MISSING" for k, present in tools.items() if not present)
        if not issues:
            import cpp_runner as run
            with tempfile.TemporaryDirectory(dir=run.local_cache()) as tmp:
                folder = Path(tmp)
                (folder / "probe.cpp").write_bytes(b'#include <cstdio>\nint main(){std::puts("ready");}\n')
                run.invoke(folder, [run.required("g++"), *run.FLAGS, "-o", "generator", "probe.cpp"], True)
                compiled = True
                result, _ = run.invoke(folder, ["/gen"])
                ran = result == b"ready\n"
                if not ran:
                    issues.append("CPP_RUN_FAILED")
    except Exception as exc:
        issues.append(cpp_failure(exc, "run" if compiled else "compile"))
    policy["checked"] = compiled or any(code.startswith("BWRAP_DISABLE_USERNS_") for code in issues)
    data = dict(ready=ran, disable_userns=policy, tools=tools, compiled=compiled, ran=ran, issues=issues,
                routes=[] if ran else list(JSON_ROUTES), cache_hit=False)
    _cache("cpp", data)
    return data


def device_probe():
    """Inside Blender only. Query online devices without selecting or rendering."""
    result = dict(cpu=[], cuda=[], hybrid=False, cycles_cpu=False, vram_checked=False, issues=[])
    if "bpy" not in sys.modules:
        result["issues"].append("BLENDER_NOT_PROBED")
        return result
    try:
        import bpy
        result["blender_version"] = bpy.app.version_string
        pref = bpy.context.preferences.addons["cycles"].preferences
    except Exception:
        result["issues"].append("CYCLES_UNAVAILABLE")
        return result
    for backend in ("CPU", "CUDA"):
        try:
            current = pref.get_devices_for_type(backend)
            names = [d.name for d in current if d.type == backend]
            result[backend.lower()] = names
            if not names:
                result["issues"].append(backend + "_UNAVAILABLE")
            if backend == "CUDA":
                result["hybrid"] = bool(names and any(d.type == "CPU" for d in current))
        except Exception:
            result["issues"].append(backend + "_PROBE_FAILED")
    result["cycles_cpu"] = bool(result["cpu"])
    return result


def probe(*, devices=None, refresh=False):
    """Only prerequisites for fast previews. Do not load native code from a cache at startup."""
    try:
        device = devices if devices is not None else device_probe()
        cpp = cpp_probe(refresh=refresh)
        quick = (sys.platform == "linux" and bool(shutil.which("g++"))
                 and (ROOT / "cpp/quickview.cpp").is_file())
        issues = device["issues"] + cpp["issues"]
        if not quick:
            issues.append("QUICK_PREVIEW_PREREQUISITES_MISSING")
        routes = list(cpp["routes"])
        if quick:
            routes.append("loft recipe.json --quick")
        if device["hybrid"]:
            routes.append("loft recipe.json --render")
        elif device["cycles_cpu"]:
            routes.append("loft recipe.json --render --device cpu")
        report = dict(devices=device, cpp=cpp, quick_preview=dict(ready=quick, checked="prerequisites"),
                      issues=issues, routes=routes)
        if not cpp["ready"]:
            reason = ("--disable-userns 无法设置嵌套命名空间限制。"
                      if any(code.startswith("BWRAP_DISABLE_USERNS_") for code in issues) else "")
            report["routing_hint"] = reason + "可用独立截面 JSON 配方放样。普通 loft 配方不能直接用于 sculpt。"
        return report
    except Exception:
        return dict(issues=["ENVIRONMENT_PROBE_FAILED"], routes=[])


def attach_environment(result, devices=None, *, refresh=False):
    """Merge a cold reader's device sample with host checks, outside its disposable HOME."""
    info = probe(devices=result.pop("runtime_devices", devices), refresh=refresh)
    result["runtime_environment"] = info
    _cache("last", info)
    return result


def cached_environment():
    """Status is strictly observational, including before a worker exists."""
    return _cache("last")
