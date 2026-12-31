"""Project only the named evaluated objects, optionally on both sides of a property edit."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json

import bpy
from morpheion_core.core import check
from morpheion_core.photo_cover import evaluated
from morpheion_core.routes import number
from rim_cli import measure
from storage import canonical


def capture(c, d):
    if "场景" in d:
        c.window.scene = bpy.data.scenes[d.pop("场景")]
    raw = d.pop("对象")
    check(
        type(raw) is dict and 1 <= len(raw) <= 64 and "分组" not in d and "对照分组" not in d,
        "给出明确对象表，不接受预填网格",
    )
    objects = {}
    for key, names in raw.items():
        check(type(names) is list and names, "每个分组列出物体名")
        objects[key] = [c.view_layer.objects[n] for n in names]
    frame = number(d.pop("帧"), -1000000, 1000000, "帧")
    base = int(frame // 1)
    c.scene.frame_set(base, subframe=frame - base)
    control = d.pop("控制", None)
    if control is not None:
        check(
            type(control) is dict and set(control) == {"对象", "属性", "前", "后"},
            "控制需要对象、属性、前、后",
        )
        ob = c.view_layer.objects[control["对象"]]
        field = control["属性"]
        check(type(ob.get(field)) is float, "需明确的浮点自定义属性")
        for key, target in [("前", "对照分组"), ("后", "分组")]:
            value = number(control[key], -1.0e8, 1.0e8, key)
            ob[field] = value
            ob.update_tag()
            c.view_layer.update()
            check(ob[field] == value, "控制值被覆盖")
            d[target] = evaluated(c, objects)
    else:
        d["分组"] = evaluated(c, objects)
    return dict(measure(d), 场景=c.scene.name, 对象=raw, 帧=frame, 控制=control)


if __name__ == "__main__":
    folder = Path(sys.argv[-2])
    doc = json.loads((folder / "input.json").read_text())
    result = capture(bpy.context, doc)
    (folder / "read.json").write_text(canonical(result))
