"""Developer inventory of shipped code. No Blender session or character data."""

import ast
import hashlib
from morpheion_core import json_io as json
from collections import defaultdict
from release import inputs
import re

from command_catalog import COMMANDS, GROUPS, MODULES, checks


def scan():
    files = inputs()
    functions, imports, copies = {}, {}, defaultdict(list)
    for name, data in files.items():
        if name.endswith((".hpp", ".cpp")):
            code = data.decode()
            imports[name] = re.findall(r'^#include [<"]([^>"]+)', code, re.M)
            # Index named C++ definitions, not lambdas or forward declarations.
            functions[name] = [
                [m.group(1), code.count("\n", 0, m.start()) + 1]
                for m in re.finditer(
                    r"^[ \t]*(?:template\s*<[^>]+>\s*)?(?:inline\s+)?(?:[\w:&<>]+\s+)?"
                    r"((?!if\b|while\b|for\b|switch\b|catch\b)(?:\w+::)*\w+(?:[+*/-])?)"
                    r"\([^;{}]*(?:\{\}[^;{}]*)?\)\s*(?:const\s*)?(?::[^;{}]*)?\{",
                    code,
                    re.M,
                )
            ]
        if not (name.endswith(".py") or name.endswith("/cli")):
            continue
        tree = ast.parse(data, filename=name)
        deps, defs = set(), []
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                deps.update(k.name for k in n.names)
            if isinstance(n, ast.ImportFrom):
                base = "." * n.level
                deps.update([base + n.module] if n.module else [base + k.name for k in n.names])
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs.append([n.name, n.lineno])
                if n.end_lineno - n.lineno >= 5:
                    payload = ast.dump(n.args) + ast.dump(ast.Module(body=n.body, type_ignores=[]))
                    copies[hashlib.sha256(payload.encode()).digest()].append([name, n.name, n.lineno])
        functions[name] = sorted(defs, key=lambda d: d[1])
        imports[name] = sorted(deps)
    return dict(
        groups={k: list(v) for k, v in GROUPS.items()},
        checks=checks(),
        lazy={k: MODULES[v] + "_cli" for k, v in COMMANDS.items() if v in MODULES},
        functions=functions,
        imports=imports,
        duplicates=[rows for rows in copies.values() if len(rows) > 1],
    )


if __name__ == "__main__":
    print(json.dumps(scan(), ensure_ascii=False, indent=1))
