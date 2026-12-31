"""Convert the verified morpheion-agentkit distribution to a relocatable local Codex marketplace."""
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
DSH = HERE.parent / "dsh-morpheion-agentkit"
sys.path.insert(0, str(DSH))
import pack

DIST = HERE / "dist"
VERSION = json.loads((HERE / "plugin.json").read_bytes())["version"]


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def build(market):
    plugin = market / "plugins/morpheion-agentkit"
    (plugin / ".codex-plugin").mkdir(parents=True)
    (market / ".agents/plugins").mkdir(parents=True)
    shutil.copyfile(HERE / "marketplace.json", market / ".agents/plugins/marketplace.json")
    shutil.copyfile(HERE / "plugin.json", plugin / ".codex-plugin/plugin.json")
    for file in ("server.py", "README.md"):
        shutil.copyfile(HERE / file, plugin / file)
    archive = DSH / "dist" / pack.NAME
    pack.verify(archive)
    with tarfile.open(archive) as tar:
        for item in tar:
            rel = item.name.removeprefix("package/")
            if rel.startswith("runtime/") or rel in ("bridge.py", "LICENSE"):
                path = plugin / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(tar.extractfile(item).read())
                path.chmod(item.mode & 0o755)
    skill = plugin / "skills/morpheion-agentkit-studio"
    skill.parent.mkdir()
    (plugin / "runtime/skills/morpheion-agentkit-modeling").rename(skill)
    (skill / "agents").mkdir()
    (skill / "agents/openai.yaml").write_text('interface:\n  display_name: "morpheion-agentkit 造型台"\n'
        '  short_description: "用插件工具进行本地建模与复查"\npolicy:\n  allow_implicit_invocation: false\n')
    for file in skill.rglob("*.md"):
        text = file.read_text().replace("../studio/", "../runtime/studio/").replace("在 DSH 中", "在 Codex 中")
        if file.name == "SKILL.md":
            text = text.replace("name: morpheion-agentkit-modeling", "name: morpheion-agentkit-studio").replace(
                "# 造型台建模", "# 造型台建模\n\n每个 morpheion_agentkit_ 工具参数都须加 workspace，填当前已确认的可信项目绝对路径。"
                "下方示例省略该字段。优先给出明确 task 以便跨会话复查。使用本插件的六个工具时，"
                "先查状态和工具。启动后台后，收尾用 morpheion_agentkit_execute 传入 argv=[\"stop\"] 结束本项目的 Blender 后台。")
        file.write_text(text)
    # Derive definitions from actual DSH registrations, without a second set of schemas.
    script = """import {apply} from './index.js';
    const tools=[]; apply({tools:{register:({name, description, parameters})=>
        tools.push({name,description,inputSchema:parameters})},logger:{info(){}}});
    console.log(JSON.stringify(tools))"""
    tools = json.loads(subprocess.check_output(["node", "--input-type=module", "-e", script], cwd=DSH))
    for t in tools:
        spec = t["inputSchema"]
        spec["properties"]["workspace"] = {"type": "string", "description": "当前可信项目的绝对目录"}
        spec["required"].append("workspace")
    write(plugin / "tools.json", tools)
    # Resolve the active local source instead of guessing the Codex cache layout.
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    files = {p.relative_to(plugin).as_posix(): digest(p) for p in sorted(plugin.rglob("*")) if p.is_file()}
    write(plugin / "files.json",files)
    catalog = json.loads((HERE / "marketplace.json").read_bytes())
    plugin_id = catalog["plugins"][0]["name"]+"@"+catalog["name"]
    write(plugin / ".mcp.json", {"mcpServers":{"morpheion-agentkit":{"command":"python3",
          "args":["-I","-X","utf8","-B","-c",(HERE / "bootstrap.py").read_text(),plugin_id,digest(plugin/"files.json")],
          "env_vars":["CODEX_HOME","XDG_CONFIG_HOME","BLENDER","MORPHEION_AGENTKIT_PYTHON"],
          "startup_timeout_sec":20,"tool_timeout_sec":180}}})
    for filename in ("register.py","README.md"):
        shutil.copyfile(HERE / filename, market / filename)


def check_paths(path):
    content = path.read_bytes()
    if (os.fsencode(HERE.parent) in content or os.fsencode(Path.home()) + b"/" in content
        or re.search(rb"/(?:home|Users)/[^/\s]+/|/opt/blender-mcp/|plugins/cache/",content)):
        raise ValueError("发行内容含本机路径或固定缓存路径 " + path.name)


if __name__ == "__main__":
    if "--reuse" not in sys.argv:
        pack.pack()
    DIST.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DIST) as td:
        root = Path(td) / "market"
        build(root)
        out = DIST / f"morpheion-agentkit-codex-{VERSION}.zip"
        temp = Path(td) / out.name
        with zipfile.ZipFile(temp, "w") as z:
            for p in sorted(root.rglob("*")):
                if p.is_file():
                    check_paths(p)
                    info = zipfile.ZipInfo(p.relative_to(root).as_posix())
                    info.external_attr = (p.stat().st_mode & 0o100755) << 16
                    z.writestr(info, p.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
        temp.replace(out)
        sha = hashlib.sha256(out.read_bytes()).hexdigest()
        Path(str(out)+".sha256").write_text(sha+"  "+out.name+"\n")
        print(out,sha)
