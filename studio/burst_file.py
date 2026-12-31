"""Read an explicit native studio with script auto-execution disabled."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from burst_archive import Record
from morpheion_agentkit.core import check
from paint_study import module
from plugin_test import installed
from storage import atomic, digest, sha


def main():
    src, plan, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    args = json.loads(plan.read_bytes())
    check(
        bpy.app.background
        and Path(bpy.data.filepath).samefile(src)
        and not bpy.data.libraries
        and not out.exists()
        and sha(src) == args["来源"],
        "请提供无外链的指定摄影工程",
    )
    c = bpy.context
    rec = Record(Path(args["目录"]) if args["目录"] else None, args["操作"])

    def take(sample, shoot):
        rec.take(sample, shoot)
        i = sample["序号"]
        if i == 1 or i % 10 == 0 or i == rec.meta["条件"]["取景数"]:
            print("CAPTURE", i, sum(sample["时刻"]), rec.added, flush=True)

    with installed() as kit:
        api = module(kit, "burst_scene")
        result = api.run(c, args["清单"], args["来源"], rec.start, take, limit=args["限张"])
    check(sha(src) == args["来源"], "操作中来源被改")
    result.update(来源=args["来源"], 复用=rec.known, 新增=rec.added)
    result["校验"] = digest(result)
    atomic(out, result)


if __name__ == "__main__":
    main()
