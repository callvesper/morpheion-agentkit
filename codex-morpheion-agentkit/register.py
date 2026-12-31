"""Register an extracted marketplace in place without activating the plugin."""
import json
import os
from pathlib import Path
import subprocess
import shutil
import sys
from urllib.parse import urlencode, quote

HERE = Path(__file__).resolve().parent
share = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local/share")
launcher = share / "applications/morpheion-agentkit-codex.desktop"
prompt = "[@morpheion-agentkit](plugin://morpheion-agentkit@morpheion-agentkit-local) 请先确认当前项目目录，再用造型台处理任务。"
url = "codex://new?" + urlencode({"prompt":prompt}, quote_via=quote)
entry = """[Desktop Entry]
Type=Application
Name=morpheion-agentkit 造型台
Comment=在 Codex 新建带有造型台插件的会话
Icon=applications-graphics
Terminal=false
Categories=Graphics;3DGraphics;
Exec=xdg-open "%s"
""" % url.replace("%","%%")


if os.name == "nt":
    launcher = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/morpheion-agentkit Codex.url"
    entry = "[InternetShortcut]\nURL=" + url + "\n"
elif sys.platform == "darwin":
    launcher = share / "morpheion-agentkit Codex.webloc"
    entry = '<plist version="1.0"><dict><key>URL</key><string>' + url + '</string></dict></plist>\n'


def main():
    catalog = HERE / ".agents/plugins/marketplace.json"
    if not catalog.is_file():
        raise SystemExit("请在解压后的发行目录运行 register.py")
    data = json.loads(catalog.read_bytes())
    name = data["name"]
    codex = shutil.which("codex")
    if not codex:
        raise SystemExit("请将 Codex CLI 加入 PATH")
    # Select the host interpreter name without storing a machine-specific prefix.
    config = HERE / data["plugins"][0]["source"]["path"] / ".mcp.json"
    manifest = json.loads(config.read_bytes())
    server = manifest["mcpServers"]["morpheion-agentkit"]
    command = "python" if os.name == "nt" else "python3"
    if server["command"] not in ("python", "python3"):
        raise ValueError("MCP 启动配置不匹配")
    if launcher.exists() and launcher.read_text(encoding="utf-8")!=entry:
        raise ValueError("发现同名快捷方式，请先核对 " + str(launcher))
    sources = json.loads(subprocess.check_output([codex,"plugin","marketplace","list","--json"]))["marketplaces"]
    existing = next((s for s in sources if s.get("name")==name), None)
    if existing and existing.get("root") != str(HERE):
        raise ValueError(f"同名来源已登记在 {existing['root']}，请参照 README 迁移")
    if server["command"] != command:
        server["command"] = command
        config.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    if not existing:
        subprocess.run([codex,"plugin","marketplace","add",str(HERE)],check=True)
    launcher.parent.mkdir(parents=True,exist_ok=True)
    if not launcher.exists():
        with launcher.open("x", encoding="utf-8") as fp:
            fp.write(entry)
    print("已登记", HERE, "快捷方式", launcher)


if __name__=="__main__":
    main()
