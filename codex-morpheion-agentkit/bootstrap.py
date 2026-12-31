"""Inlined in the MCP manifest. Resolve the marketplace through the active Codex CLI."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
import runpy

plugin_id, digest = sys.argv[1:]
catalog = json.loads(subprocess.check_output(
    [shutil.which("codex") or "codex", "plugin", "list", "--json", "--marketplace", plugin_id.split("@")[1]],
    stdin=subprocess.DEVNULL, timeout=12))
matches = [p["source"]["path"] for p in catalog["installed"]
           if p["pluginId"] == plugin_id and p["enabled"] and p["source"]["source"] == "local"]
if len(matches) != 1:
    sys.exit("未找到已启用的本地插件 " + plugin_id)
root = Path(matches[0])
if not root.is_absolute():
    sys.exit("插件来源需要绝对目录")
manifest = (root / "files.json").read_bytes()
if hashlib.sha256(manifest).hexdigest() != digest:
    sys.exit("插件来源已更新，请重新安装 " + plugin_id)
for name, expected in json.loads(manifest).items():
    if hashlib.sha256((root / name).read_bytes()).hexdigest() != expected:
        sys.exit("插件文件与发行包不符 " + name)
runpy.run_path(str(root / "server.py"), run_name="__main__")
