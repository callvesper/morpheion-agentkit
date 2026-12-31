"""Private Blender preview worker. No client-provided code, no model held between requests."""

import json
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

import bpy


def serve(info):
    from figure_io import read
    from fit_cli import validate
    from fit_native import run
    from morpheion_agentkit import activity, bridge
    from morpheion_agentkit.core import check
    from storage import ROOT, digest, sha

    endpoint = info["endpoint"]
    base = Path(info["dest"])
    check(bpy.app.background and not bpy.data.filepath, "要求无档启动")
    check(bridge.stamp(Path("/proc/self/exe")) == info["binary"][1:], "试修进程与校验的 Blender 不符")
    files = {str(p.relative_to(ROOT)): sha(p) for p in ROOT.rglob("*.py")}
    check(digest(files) == info["version"], "试修工具快照不符")
    calls = 0

    def reset():
        bpy.ops.wm.read_factory_settings(use_empty=True)
        check(
            not bpy.data.filepath
            and not bpy.data.objects
            and len(bpy.data.scenes) == 1
            and not bpy.data.libraries
            and not bpy.data.meshes,
            "试修后台清空失败",
        )

    def status():
        return {
            "pid": os.getpid(),
            "key": info["key"],
            "settings": info["settings"],
            "calls": calls,
            "binary_sha": info["binary_sha"],
            "empty": not bpy.data.filepath and not bpy.data.objects,
        }

    def compute(msg):
        check(
            set(msg) == {"op", "v", "folder", "task", "key", "settings"}
            and msg["settings"] == info["settings"],
            "试修版本或请求不符",
        )
        work = Path(msg["folder"]).resolve(strict=True)
        check(
            work.parent == base
            and work.is_dir()
            and work.stat().st_uid == os.getuid()
            and not work.stat().st_mode & 0o077,
            "试修目录无效",
        )
        path = work / "task.json"
        check(not path.is_symlink() and sha(path) == msg["task"], "任务摘要不符")
        task = read(path)
        check(
            sha(path) == msg["task"] and Path(task["cache"]).resolve() == base / "frames",
            "任务输入已变化",
        )
        source = Path(task["source"])
        check(
            source.is_absolute() and source.is_file() and source.suffix.lower() == ".blend",
            "需要显式 Blender 工程",
        )
        validate(task["job"])
        run(work, "compute", task)

    reset()
    if os.path.lexists(endpoint):
        try:
            bridge.request(endpoint, "status", timeout=1)
        except (ConnectionRefusedError, FileNotFoundError):
            Path(endpoint).unlink(missing_ok=True)
        else:
            raise ValueError("已有试修后台")
    with socket.socket(socket.AF_UNIX) as server:
        server.bind(endpoint)
        try:
            os.chmod(endpoint, 0o600)
            server.listen(2)
            server.settimeout(info["idle"])
            while base.is_dir():
                try:
                    conn, _ = server.accept()
                except socket.timeout:
                    break
                with conn:
                    try:
                        bridge.peer(conn)
                        conn.settimeout(10)
                        msg = bridge.get(conn)
                        check(msg.get("v") == bridge.VERSION, "试修协议不符")
                        if msg["op"] == "status":
                            bridge.put(conn, status())
                            continue
                        check(msg["key"] == info["key"], "试修目录不符")
                        if msg["op"] == "stop":
                            bridge.put(conn, status())
                            break
                        check(msg["op"] == "compute", "只接受试修")
                        try:
                            compute(msg)
                            calls += 1
                        finally:
                            activity.flush()
                            reset()
                        bridge.put(conn, status())
                    except Exception as exc:
                        try:
                            bridge.put(conn, {"error": str(exc)[-1100:] or type(exc).__name__})
                        except OSError:
                            pass
                        break  # A failed evaluation is never reused.
        finally:
            Path(endpoint).unlink(missing_ok=True)


if __name__ == "__main__":
    # The client's per-call workspace goes away after the first reply.
    config = json.loads(Path(sys.argv[-1]).read_text())
    with tempfile.TemporaryDirectory(prefix="morpheion_agentkit-preview-") as folder:
        os.environ.update(HOME=folder, XDG_CONFIG_HOME=folder, XDG_CACHE_HOME=folder)
        os.chdir(folder)
        snapshot = Path(folder) / "tools"
        shutil.copytree(Path(__file__).resolve().parent, snapshot)
        sys.path.insert(0, str(snapshot))
        serve(config)
