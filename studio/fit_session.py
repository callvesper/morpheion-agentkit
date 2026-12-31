"""Per-output preview process. A pinned runtime digest lives only as long as its Blender process."""

import os
import subprocess
import sys
import time
from pathlib import Path

from figure_io import read, save
from morpheion_agentkit import bridge
from morpheion_agentkit.core import check
from storage import ROOT, digest, sha

IDLE_SECONDS = 120


def log_directory():
    return str(Path(os.environ.get("MORPHEION_AGENTKIT_LOG_DIR") or ROOT / ".work" / "activity").resolve())


def invocation(work, script, *args):
    env = dict(
        os.environ,
        HOME=str(work),
        XDG_CONFIG_HOME=str(work),
        XDG_CACHE_HOME=str(work),
        PYTHONDONTWRITEBYTECODE="1",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MORPHEION_AGENTKIT_LOG_DIR=log_directory(),
    )
    cmd = [
        str(Path(os.environ["BLENDER"]).resolve(strict=True)),
        "-b",
        "--factory-startup",
        "--disable-autoexec",
        "-t",
        "4",
        "--python-exit-code",
        "1",
        "-P",
        str(work / "tools" / script),
        "--",
        *args,
    ]
    return cmd, env


def launch(work, mode):
    cmd, env = invocation(work, "fit_native.py", str(work), mode)
    p = subprocess.run(
        cmd,
        cwd=work,
        check=False,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    check(p.returncode == 0, "Blender 试修失败 " + p.stdout[-1250:])


def identity(dest):
    stat = dest.stat()
    return digest(["fit-1", str(ROOT), str(dest.resolve()), stat.st_dev, stat.st_ino])


def address(key):
    # Separate from both the general empty-scene worker and desktop add-on.
    return bridge.address(ROOT / ".work" / ("fit-" + key), False)


def inspect(endpoint, key):
    try:
        reply = bridge.request(endpoint, "status", timeout=5)
    except (FileNotFoundError, ConnectionRefusedError):
        return None
    check(reply.get("key") == key and reply.get("empty") is True, "试修后台未回位或身份不符")
    return reply


def retire(endpoint, key):
    bridge.request(endpoint, "stop", key=key, timeout=5)
    deadline = time.monotonic() + 5
    while os.path.exists(endpoint):
        check(time.monotonic() < deadline, "试修后台未正常结束")
        time.sleep(0.01)


def single_process():
    return not sys.platform.startswith("linux") or os.getenv("MORPHEION_AGENTKIT_ISOLATED") == "1"


def manage(dest, stop):
    if single_process():
        return {"状态": "独立进程模式，无常驻后台"}
    key = identity(dest)
    endpoint = address(key)
    state = inspect(endpoint, key)
    if not state:
        return {"状态": "未启动"}
    if stop:
        retire(endpoint, key)
    return {
        "状态": "已结束" if stop else "空场景",
        "进程": state["pid"],
        "试修次数": state["calls"],
        "空闲退出秒": IDLE_SECONDS,
    }


def binary_id():
    executable = Path(os.environ["BLENDER"]).resolve(strict=True)
    check(executable.is_file(), "请指定 Blender 可执行文件")
    return [str(executable), *bridge.stamp(executable)]


class Session:
    def __init__(self, dest, version, isolated):
        self.dest = dest.resolve()
        self.isolated = isolated or single_process()
        self.key = identity(dest)
        self.endpoint = None if self.isolated else address(self.key)
        self.pid = self.cold_pid = None
        self.reused = False
        self.binary = binary_id()
        self.log_dir = log_directory()
        self.settings = digest([version, self.binary, self.log_dir, os.environ.get("MORPHEION_AGENTKIT_LOG", "1")])
        self.version = version
        state = inspect(self.endpoint, self.key) if self.endpoint else None
        if state and state["settings"] != self.settings:
            retire(self.endpoint, self.key)
            state = None
        self.pinned = state is not None
        if state:
            check(
                bridge.stamp(Path("/proc") / str(state["pid"]) / "exe") == self.binary[1:],
                "试修后台执行文件已变化",
            )
            self.binary_sha = state["binary_sha"]
        else:
            self.binary_sha = sha(Path(self.binary[0]))
        self.check_binary()

    def check_binary(self):
        check(binary_id() == self.binary, "试修期间 Blender 执行文件发生变化，请重测")

    def start(self, work):
        info = {
            "key": self.key,
            "endpoint": self.endpoint,
            "dest": str(self.dest),
            "binary": self.binary,
            "binary_sha": self.binary_sha,
            "settings": self.settings,
            "version": self.version,
            "idle": IDLE_SECONDS,
        }
        save(work / "session.json", info)
        cmd, env = invocation(work, "fit_worker.py", str(work / "session.json"))
        self.check_binary()
        with (work / "startup.log").open("xb") as log:
            child = subprocess.Popen(
                cmd,
                cwd=work,
                env=env,
                start_new_session=True,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        try:
            deadline = time.monotonic() + 90
            while child.poll() is None:
                state = inspect(self.endpoint, self.key)
                if state:
                    check(
                        state["pid"] == child.pid and state["settings"] == self.settings,
                        "试修后台启动冲突",
                    )
                    return
                check(time.monotonic() < deadline, "试修后台启动超时")
                time.sleep(0.02)
            raise ValueError(
                "试修后台启动失败 " + (work / "startup.log").read_text(errors="replace")[-1000:]
            )
        except BaseException:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=10)
            raise

    def compute(self, work):
        self.check_binary()
        if self.isolated:
            launch(work, "compute")
        else:
            request = {
                "key": self.key,
                "settings": self.settings,
                "folder": str(work),
                "task": sha(work / "task.json"),
            }
            try:
                reply = bridge.request(self.endpoint, "compute", timeout=None, **request)
                self.reused = True
            except (FileNotFoundError, ConnectionRefusedError):
                # Only retry a failure to connect. Never replay a partially executed request.
                self.start(work)
                reply = bridge.request(self.endpoint, "compute", timeout=None, **request)
            check(reply.get("empty") is True and reply["settings"] == self.settings, "试修后台未复原")
        self.pid = read(work / "computed.json")["pid"]
        if not self.isolated:
            check(self.pid == reply["pid"], "试修进程不符")
        self.check_binary()

    def report(self, reads):
        return {
            "帧读取数": reads,
            "复用环境校验": self.pinned,
            "复用进程": self.reused,
            "试修进程": self.pid,
            "冷开进程": self.cold_pid,
            "独立模式": self.isolated,
        }
