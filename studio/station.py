import sys
from morpheion_core import json_io as json
from pathlib import Path


def read_recipe(arg):
    if len(arg) == 21 and arg.startswith("D") and all(c in "0123456789abcdef" for c in arg[1:]):
        from model_input import registered

        return registered(arg)[0]
    if arg == "-":
        raw = sys.stdin.read()
    elif arg.lstrip().startswith(("[", "{")):
        raw = arg
    else:
        path = Path(arg)
        if arg.startswith("@") or path.suffix.lower().startswith(".blend") or arg in ("主模", "待验"):
            raise ValueError("此入口只接受独立 JSON 配方")
        if len(path.stem) == 64 and path.suffix == ".json":
            from loft_payload import CACHE, read
            if path.parent.resolve() == (CACHE / "recipes").resolve():
                return read(path.stem)
        if path.stat().st_size > 24 * 1024 * 1024:
            raise ValueError("独立配方超过 24 MiB，请拆件")
        raw = path.read_text()
    return json.loads(raw)
