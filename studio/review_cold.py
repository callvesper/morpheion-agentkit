"""Cold check for the explicit sample documents unpacked by isolated.sh."""

from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from review_accept import specimen_name
from plugin_test import installed, array_selection
from morpheion_core.recall_pose import signatures


def verify():
    c = bpy.context
    opened = Path(bpy.data.filepath)
    name = opened.stem
    folder = opened.parent
    expected = {"可调工程": 642, "细节补点工程": 499, "保护补点工程": 445, "段中工程": 642}
    name = next(k for k in expected if specimen_name(k) == name)
    parts = {o.get("部件"): o for o in c.view_layer.objects if o.type == "MESH" and o.get("控制样件")}
    obj = parts["软垫"]
    assert len(obj.data.vertices) == expected[name] and not bpy.data.libraries
    obj.select_set(True)
    c.view_layer.objects.active = obj
    c.view_layer.update()
    flags = array_selection(obj)
    base = signatures(c, parts)

    with installed() as kit:
        panel = kit.review_panel
        cfg = c.window_manager.morpheion_agentkit_review

        def load(tag):
            cfg.path = str(folder / specimen_name(tag + ".json"))
            assert bpy.ops.view3d.morpheion_agentkit_review(action="LOAD") == {"FINISHED"}
            return panel.valid(c)

        def select(group, points):
            assert bpy.ops.view3d.morpheion_agentkit_review(action=group) == {"FINISHED"}
            assert panel.picker.current(c)["item"]["点号"] == points
            assert bpy.ops.view3d.morpheion_agentkit_review(action="RESTORE") == {"FINISHED"}
            assert array_selection(obj) == flags and signatures(c, parts) == base

        if name in ("可调工程", "段中工程"):
            prefix = "峰值" if name == "可调工程" else "段中"
            for kind in ("法向", "形差", "映射"):
                cfg.path = str(folder / specimen_name(prefix + "-" + kind + ".json"))
                row = json.loads(Path(cfg.path).read_bytes())
                assert bpy.ops.object.morpheion_agentkit_peak_pose() == {"FINISHED"}
                state = panel.valid(c)
                assert state["side"] == "密网" and state["raw"]["项目"] == kind
                assert state["raw"]["档位"] == row["档位"]
                if name == "段中工程" and kind in ("法向", "形差"):
                    assert row["档位"] == "段1·11/16" and obj["控制_顶起"] == 11 / 16
                assert bpy.ops.view3d.morpheion_agentkit_review(action="动作峰点") == {"FINISHED"}
                assert panel.picker.current(c)["item"]["点号"] == [row["密网点"]]
                assert bpy.ops.view3d.morpheion_agentkit_review(action="RESTORE") == {"FINISHED"}
                assert bpy.ops.object.morpheion_agentkit_peak_pose(restore=True) == {"FINISHED"}
                assert (
                    array_selection(obj) == flags
                    and not panel.current(c)
                    and signatures(c, parts) == base
                )

        if name == "可调工程":
            state = load("测站-软垫")
            assert state["side"] == "密网" and len(state["curves"]) == 2
            select("截面测站", [220])
            for label, kind, count in (
                ("细节", "回传超差", 35),
                ("保护", "保护失准", 1),
                ("平缓", "回传峰点", 1),
            ):
                state = load("回传-" + label)
                assert len(state["ids"][kind]) == count
                select(kind, state["ids"][kind].tolist())

        for label, size in (("细节", (35, 22)), ("保护", (1, 2))):
            if name in ("可调工程", label + "补点工程"):
                data = load("补点-" + label)
                assert data["side"] == ("密网原面" if name == "可调工程" else "补点网")
                for group, count in zip(("必留中点", "过渡中点"), size):
                    points = data["ids"][group].tolist()
                    assert len(points) == count
                    select(group, points)
    print("工程冷开复查通过", name)


if __name__ == "__main__":
    verify()
