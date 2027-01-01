"""Small stdio MCP adapter. Import no modelling code until a tool is invoked."""
import json
import math
import re
import os
from pathlib import Path
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parent
TOOLS = {tool["name"]: tool for tool in json.loads((ROOT / "tools.json").read_bytes())}
SESSION = "codex-" + uuid.uuid4().hex[:20]
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def validate(value, spec, path):
    """Check the schema subset generated from the DSH registrations, including nested fields."""
    kind = spec["type"]
    expected = {"object": dict, "array": list, "integer": int, "boolean": bool, "string": str}
    if kind == "number":
        if type(value) not in (int, float) or not spec["minimum"] <= value <= spec["maximum"] or not math.isfinite(value):
            raise ValueError("数值无效 " + path)
        return
    if type(value) is not expected.get(kind):
        raise ValueError("参数类型错误 " + path)
    if kind == "object":
        missing = set(spec["required"]) - value.keys()
        if missing:
            raise ValueError("缺少必填参数 " + path + "." + ", ".join(sorted(missing)))
        for key, child in value.items():
            rule = spec["properties"].get(key) or next((rule for pattern, rule in
                spec.get("patternProperties", {}).items() if re.fullmatch(pattern, key)), None)
            if not rule:
                raise ValueError("未知参数 " + path + "." + key)
            validate(child, rule, path + "." + key)
    elif kind == "array":
        if not spec.get("minItems", 0) <= len(value) <= spec.get("maxItems", len(value)):
            raise ValueError("列表长度无效 " + path)
        for i, child in enumerate(value):
            validate(child, spec["items"], f"{path}[{i}]")
        if spec.get("uniqueItems") and len(set(value)) != len(value):
            raise ValueError("列表不能有重复项 " + path)
    elif kind == "integer":
        limit = 2**53 - 1
        if not spec.get("minimum", -limit) <= value <= spec.get("maximum", limit):
            raise ValueError("整数越界 " + path)
    elif kind == "string":
        if "\0" in value or ("maxLength" in spec and (
                not spec.get("minLength", 0) <= len(value) <= spec["maxLength"]
                or not value.isprintable() or value != value.strip())):
            raise ValueError("字符串无效 " + path)
    if "enum" in spec and value not in spec["enum"]:
        raise ValueError("参数值无效 " + path)


def validate_mode(action, args, schema):
    if action == "execute" and args.get("bind_spec") and ("item" in args or "items" in args):
        raise ValueError("bind_spec 与 item、items 互斥")
    if action == "execute" and "items" in args and "item" in args:
        raise ValueError("item 与 items 二选一")
    if action == "execute" and ("argv" in args) == ("reuse_report" in args):
        raise ValueError("提供 argv 或 reuse_report 其中一项")
    if action != "plan" or "from_spec" in args:
        return
    fields = schema["properties"]["intent"]["properties"]
    structured = not args.keys().isdisjoint(fields)
    if "intent" in args and structured:
        raise ValueError("intent 与顶层意图字段二选一")
    if "intent" not in args and not structured:
        if not args.get("query", "").strip():
            raise ValueError("需要 query、checks 或 intent")
        return
    plan = args.get("intent", args)
    checks = plan.get("checks", [])
    if not checks and not (args.get("preview") and any(plan.get(k) for k in ("goal", "tool", "symptoms", "object_type"))):
        raise ValueError("结构化建项需要 checks，单独查询目标、工具或症状请使用 preview")
    if "tool" in plan and (len(checks) > 1 or any("tool" in row for row in checks)):
        raise ValueError("多项检查请逐项指定工具，不要重复指定 tool")


def invoke(name, args):
    if name not in TOOLS:
        raise ValueError("工具或参数无效")
    schema = TOOLS[name]["inputSchema"]
    validate(args, schema, name)
    validate_mode(name.removeprefix("morpheion_agentkit_"), args, schema)
    args = args.copy()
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


def unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("重复的参数")
    return value


if __name__ == "__main__":
    VERSION = json.loads((ROOT / ".codex-plugin/plugin.json").read_bytes())["version"]
    for line in sys.stdin:
        try:
            reply = respond(json.loads(line, object_pairs_hook=unique))
        except (ValueError, TypeError, AttributeError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=False), flush=True)
