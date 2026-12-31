"""Small stdio MCP adapter. Import no modelling code until a tool is invoked."""
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parent
TOOLS = {tool["name"]: tool for tool in json.loads((ROOT / "tools.json").read_bytes())}
SESSION = "codex-" + uuid.uuid4().hex[:20]
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def invoke(name, args):
    if name not in TOOLS or not isinstance(args, dict):
        raise ValueError("工具或参数无效")
    schema = TOOLS[name]["inputSchema"]
    if not set(schema["required"]).issubset(args):
        raise ValueError("缺少必填参数 " + ", ".join(sorted(set(schema["required"]) - args.keys())))
    for key, value in args.items():
        spec = schema["properties"].get(key)
        if not spec or type(value) is not {"integer": int, "boolean": bool, "string": str, "array": list}[spec["type"]]:
            raise ValueError("参数类型错误 " + key)
        if isinstance(value, list) and not all(isinstance(v, str) for v in value):
            raise ValueError("列表只接受字符串")
        if "enum" in spec and value not in spec["enum"]:
            raise ValueError("参数值无效 " + key)
    work = Path(args.pop("workspace"))
    if not work.is_absolute() or not work.is_dir() or work.resolve() in (Path(work.resolve().anchor), Path.home().resolve()):
        raise ValueError("请给出当前可信项目的绝对目录，不能使用根目录或主目录")
    payload = json.dumps(args, ensure_ascii=False)
    if len(payload.encode()) > 48000:
        raise ValueError("参数过长，请改用显式文件")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH", "BASH_ENV")}
    result = subprocess.run([sys.executable, "-I", "-X", "utf8", "-B", str(ROOT / "bridge.py"),
                             name.removeprefix("morpheion_agentkit_"), SESSION, "-"],
                            cwd=work.resolve(), env=env, capture_output=True, encoding="utf-8",
                            input=payload, timeout=150)
    if result.returncode:
        raise ValueError((result.stdout or result.stderr or "执行失败")[-1500:])
    json.loads(result.stdout)
    return result.stdout.strip()


def respond(req):
    method = req.get("method")
    if "id" not in req:
        return
    result = {"jsonrpc": "2.0", "id": req["id"]}
    params = req.get("params") or {}
    if method == "initialize":
        version = params.get("protocolVersion")
        result["result"] = {"protocolVersion": version if version in PROTOCOLS else PROTOCOLS[0],
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "morpheion-agentkit", "version": VERSION}}
    elif method == "resources/list":
        result["result"] = {"resources": []}
    elif method == "resources/templates/list":
        result["result"] = {"resourceTemplates": []}
    elif method == "ping":
        result["result"] = {}
    elif method == "tools/list":
        result["result"] = {"tools": list(TOOLS.values())}
    elif method == "tools/call":
        try:
            text = invoke(params.get("name"), params.get("arguments", {}))
            failed = False
        except (ValueError, OSError, TypeError, subprocess.TimeoutExpired) as exc:
            text, failed = str(exc), True
        result["result"] = {"content": [{"type": "text", "text": text}], "isError": failed}
    else:
        result["error"] = {"code": -32601, "message": "Method not found"}
    return result


if __name__ == "__main__":
    VERSION = json.loads((ROOT / ".codex-plugin/plugin.json").read_bytes())["version"]
    for line in sys.stdin:
        try:
            reply = respond(json.loads(line))
        except (ValueError, TypeError, AttributeError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=False), flush=True)
