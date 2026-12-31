"""Process one explicitly supplied Blender file or its temporary output copy."""

import json
import sys
from pathlib import Path

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))

from morpheion_agentkit.core import check
from paint_study import module
from plugin_test import installed
from storage import atomic


def main():
    family, phase, src, table, dst, temp = sys.argv[sys.argv.index("--") + 1 :]
    check(
        bpy.app.background
        and Path(src).samefile(bpy.data.filepath)
        and family in ("flex", "flex_track")
        and phase in ("试算", "装入", "核对")
        and (family == "flex" or phase == "试算")
        and not bpy.data.libraries
        and not any(o.is_editmode for o in bpy.data.meshes),
        "需要本地、非编辑态的指定工程",
    )
    c = bpy.context
    raw = json.loads(Path(table).read_bytes())
    with installed() as kit:
        scene = module(kit, "flex_scene")
        panel = module(kit, "flex_panel")
        obj, spec = panel.inputs(c, raw)
        old = c.view_layer.objects.active
        selected = obj.select_get()
        try:
            c.view_layer.objects.active = obj
            obj.select_set(True)
            check(c.active_object == obj and obj.select_get(), "指定对象不可选")
            if phase == "核对":
                rec = json.loads(Path(dst).read_bytes())
                live = scene.verify(c)
                check(
                    live["批次"] == rec["批次"] and live["逐帧摘要"] == rec["逐帧摘要"],
                    "回装后的关节弧轨迹不同",
                )
                back = scene.revoke(c)
                check(
                    rec["形态数"] == back["撤去形态数"] and rec["原轨迹"] == back["原轨迹"],
                    "单撤没有复原原件",
                )
                return
            check(not Path(dst).exists(), "请选择新记录")
            if family == "flex_track":
                result = scene.track(c, spec, detail=True)
            else:
                result = scene.evaluate(c, spec, install=phase == "装入", detail=True)
        finally:
            obj.select_set(selected)
            c.view_layer.objects.active = old
        if phase == "装入":
            check(
                temp != "-"
                and not Path(temp).exists()
                and not Path(temp).is_symlink()
                and "FINISHED"
                in bpy.ops.wm.save_as_mainfile(
                    filepath=temp, copy=True, compress=True, relative_remap=True
                ),
                "无法写入新副本",
            )
        atomic(Path(dst), dict(result, 对象=obj.name))


if __name__ == "__main__":
    main()
