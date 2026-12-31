"""Export or replay a specific contact proof in a read-only, factory-started Blender session."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_agentkit.core import check
from paint_study import module
from plugin_test import installed
from storage import atomic, sha


def main():
    op, model, table, out, t, options = sys.argv[sys.argv.index("--") + 1 :]
    check(
        bpy.app.background and Path(model).samefile(bpy.data.filepath) and not Path(out).exists(),
        "需要已加载的指定工程和新输出",
    )
    raw = json.loads(Path(table).read_bytes())
    if op != "--受力":
        check(
            type(raw) is dict and type(raw.get("对象")) is dict and 2 <= len(raw["对象"]) <= 128,
            "清单需要 2–128 个对象",
        )
    c = bpy.context
    with installed() as kit:
        scene = module(kit, "contact_scene")
        if op == "--受力":
            result = module(kit, "balance_scene").read(c, raw, **json.loads(options))
        elif op == "--扫描":
            check(set(raw) == {"配方", "对象"}, "清单只包含对象和配方")
            objects = {k: c.view_layer.objects.get(name) for k, name in raw["对象"].items()}
            result = scene.native(c, objects, raw["配方"]).inspect()
        else:
            check(
                op == "--复现" and ("来源" not in raw or raw["来源"] == sha(Path(model))),
                "工程散列与报告不同",
            )
            result = scene.replay(c, raw, None if t == "-" else float(t), **json.loads(options))
    atomic(Path(out), result)


if __name__ == "__main__":
    main()
