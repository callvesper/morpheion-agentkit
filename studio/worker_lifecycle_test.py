"""Transport checks plus real Linux Blender lifecycle tests in a private installation."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from morpheion_core import bridge, json_io
from storage import ROOT


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux peer credentials")
class Transport(unittest.TestCase):
    def test_wrong_peer_never_receives_stop(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp, socket.socket(socket.AF_UNIX) as server:
            endpoint = tmp + "/worker"
            server.bind(endpoint)
            server.listen()
            server.settimeout(2)
            with self.assertRaises(bridge.WorkerError) as caught:
                bridge.request(endpoint, "stop", expected_pid=os.getpid() + 1)
            self.assertEqual(caught.exception.code, "WORKER_PEER_CHANGED")
            with server.accept()[0] as client:
                self.assertEqual(client.recv(1), b"")

    def test_invisible_peer(self):
        import struct
        from unittest.mock import Mock

        stream = Mock()
        stream.getsockopt.return_value = struct.pack("3i", 0, os.getuid(), os.getgid())
        with self.assertRaises(bridge.WorkerError) as caught:
            bridge.peer(stream)
        self.assertEqual(caught.exception.code, "WORKER_PEER_INVISIBLE")

    def test_path_selection(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp, patch.dict(os.environ, XDG_RUNTIME_DIR=tmp):
            root = Path(tmp)
            first = bridge.address(root, False)
            self.assertEqual(first, bridge.address(root, False))
            with patch.object(bridge, "_namespace", return_value=((1, 91), (1, 92))):
                self.assertNotEqual(first, bridge.address(root, False))
            self.assertNotEqual(first, bridge.address(root / "fit", False))
            Path(first).parent.chmod(0o755)
            with self.assertRaises(bridge.WorkerError):
                bridge.address(root, False)
            os.environ["XDG_RUNTIME_DIR"] = tmp + "/" + "a" * 120
            fallback = bridge.address(root, False)
            self.assertLess(len(os.fsencode(fallback)), 108)
            os.environ["XDG_RUNTIME_DIR"] += "b"
            self.assertNotEqual(fallback, bridge.address(root, False))


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux persistent worker")
class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "studio"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(
            ".*", "__pycache__", "release", "*.blend*", "*.zip"))
        self.env = dict(os.environ, XDG_RUNTIME_DIR=tmp.name, MORPHEION_AGENTKIT_LOG="0",
                        MORPHEION_AGENTKIT_ISOLATED="0", MORPHEION_AGENTKIT_IDLE_SECONDS="120",
                        HOME=tmp.name, XDG_CONFIG_HOME=tmp.name)
        self.addCleanup(self.cli, "stop")

    def cli(self, *args, env=None, code=0):
        p = subprocess.run([sys.executable, "-I", "-B", "runtime_paths.py", *args], cwd=self.root,
                           env=env or self.env, capture_output=True, timeout=120)
        self.assertEqual(p.returncode, code, (p.stdout[-750:], p.stderr[-400:]))
        return json_io.loads(p.stdout)

    def loft(self):
        return self.cli("loft", "samples/knob.json", "--validate")

    def test_on_demand_parallel_reuse_restart(self):
        self.cli("help")
        self.cli("plan", "loft")
        self.assertIsNone(self.cli("status")["后台"])
        self.assertFalse(list(self.root.glob(".work/bg-*.log")))
        with ThreadPoolExecutor(2) as pool:
            a, b = [f.result() for f in [pool.submit(self.loft), pool.submit(self.loft)]]
        self.assertEqual(a["进程"], b["进程"])
        self.assertEqual(a["启动次数"] + b["启动次数"], 1)
        self.assertEqual(self.cli("status")["后台"]["累计请求"], 2)
        self.assertEqual(self.cli("refresh")["进程"], a["进程"])
        self.assertEqual(self.cli("stop")["进程"], a["进程"])
        self.assertIsNone(self.cli("status")["后台"])
        self.assertEqual(self.loft()["启动次数"], 1)

    def test_idle_then_stale_socket(self):
        self.env["MORPHEION_AGENTKIT_IDLE_SECONDS"] = "1"
        self.loft()
        with patch.dict(os.environ, self.env):
            endpoint = bridge.address(self.root, False)
        deadline = time.monotonic() + 6
        while os.path.exists(endpoint) and time.monotonic() < deadline:
            time.sleep(0.1)
        self.assertIsNone(self.cli("status")["后台"])
        with socket.socket(socket.AF_UNIX) as stale:
            stale.bind(endpoint)
        self.assertEqual(self.loft()["启动次数"], 1)

    def test_foreign_file_survives(self):
        with patch.dict(os.environ, self.env):
            path = Path(bridge.address(self.root, False))
        path.write_bytes(b"not a socket")
        try:
            result = self.cli("stop", code=1)
            self.assertEqual(result["error_code"], "WORKER_ENDPOINT_UNSAFE")
            self.assertFalse(result["auto_replayed"])
            self.assertEqual(path.read_bytes(), b"not a socket")
        finally:
            path.unlink()

    @unittest.skipUnless(shutil.which("bwrap"), "bubblewrap required")
    def test_two_pid_namespaces_share_install(self):
        parent = self.loft()
        base = self.env["XDG_RUNTIME_DIR"]
        cmd = ["bwrap", "--die-with-parent", "--unshare-pid", "--ro-bind", "/", "/",
               "--dev", "/dev", "--proc", "/proc", "--bind", base, base,
               "--chdir", str(self.root), "--", "/bin/bash", "-ec"]
        script = """
            trap './cli stop >/dev/null' EXIT
            ./cli status
            ./cli loft samples/knob.json --validate
            ./cli loft samples/knob.json --validate
            ./cli stop
            ./cli status
        """
        p = subprocess.run(cmd + [script], env=self.env, capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, (p.stderr[-500:], p.stdout[-500:]))
        before, a, b, stop, after = [json_io.loads(row) for row in p.stdout.splitlines()]
        self.assertIsNone(before["后台"])
        self.assertEqual([a["启动次数"], b["启动次数"]], [1, 0])
        self.assertEqual(a["进程"], b["进程"])
        self.assertEqual(stop["进程"], b["进程"])
        self.assertIsNone(after["后台"])
        self.assertEqual(self.cli("status")["后台"]["累计请求"], 1)
        reused = self.loft()
        self.assertEqual((reused["进程"], reused["启动次数"]), (parent["进程"], 0))

    @unittest.skipUnless(shutil.which("bwrap"), "bubblewrap required")
    def test_read_only_runtime_falls_back(self):
        # The sandbox sees the installation but cannot write the chosen XDG dir.
        base = self.env["XDG_RUNTIME_DIR"]
        env = dict(self.env, XDG_RUNTIME_DIR="/usr")
        p = subprocess.run(["bwrap", "--die-with-parent", "--unshare-pid",
                            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                            "--tmpfs", "/tmp", "--bind", base, base, "--chdir", str(self.root),
                            "--", "/bin/bash", "-ec",
                            "trap './cli stop >/dev/null' EXIT; ./cli loft samples/knob.json --validate; ./cli status"],
                           env=env, capture_output=True, timeout=120)
        self.assertEqual(p.returncode, 0, (p.stderr[-500:], p.stdout[-500:]))
        first, status = [json_io.loads(row) for row in p.stdout.splitlines()]
        self.assertEqual(first["进程"], status["后台"]["进程"])
        self.assertIsNone(self.cli("status")["后台"])

    def test_isolated_compound_operation(self):
        env = dict(self.env, MORPHEION_AGENTKIT_ISOLATED="1")
        for name in ("adaptive", "series"):
            with self.subTest(name=name):
                result = self.cli(name, "--example", "--validate", env=env)
                self.assertTrue(result["回位"])
                self.assertEqual(result["已开档"], 0)
                self.assertFalse(Path("/proc", str(result["进程"])).exists())
        self.assertIsNone(self.cli("status")["后台"])


if __name__ == "__main__":
    unittest.main()
