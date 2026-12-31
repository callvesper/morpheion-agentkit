"""Read a single, explicit .blend with auto-execution off, and read the requested mesh directly."""

import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json

from morpheion_core.core import check
from paint_study import module
import morpheion_core as kit
from storage import atomic


def main():
    src, plan, out = map(Path, sys.argv[sys.argv.index("--") + 1 :])
    check(
        bpy.app.background
        and Path(bpy.data.filepath).samefile(src)
        and not bpy.data.libraries
        and not out.exists(),
        "请用本地摄影工程调用取面",
    )
    args = json.loads(plan.read_bytes())
    c = bpy.context
    pc = module(kit, "pick_scene")
    before = (c.scene, c.active_object, list(c.selected_objects))
    data = pc.read(c, args["清单"], args["实拍"])
    check(before == (c.scene, c.active_object, list(c.selected_objects)), "场景或选择发生变化")
    atomic(out, data)


if __name__ == "__main__":
    main()
