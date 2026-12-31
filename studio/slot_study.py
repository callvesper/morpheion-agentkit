"""Cold replay of object-linked palette branches and their protection on linked geometry."""

import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from interpose_study import reject
from paint_study import lights, module
from storage import canonical, digest, sha


def export(doc):
    from scene_study import export_study

    def verify(row):
        check(
            row["输入"] == digest(doc)
            and row["实测"]["改动槽数"] == row["实测"]["分出槽数"] == 3
            and row["实测"]["保护槽数"] == 6
            and row["试算复原"]
            and row["单撤"]
            and row["九帧"]
            and row["再分配"]
            and len(row["拦截"]) >= 10,
            "分槽复验不同",
        )

    out = export_study("分槽", doc, __file__, verify)
    path = Path(out["工程"]).parent / "panel.blend"
    check(not path.is_symlink() and sha(path) == out["冷开"]["原件sha256"], "分槽留样改变")
    return dict(out, 原片=str(path))


def creation(c, kit, doc, model):
    import bpy

    case = module(kit, "slot_case")
    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    first = case.create(c)
    lights(c, 3)
    obj = c.scene.objects[doc["对象"]]
    spec = doc["配方"]
    old = gs.paint.verify(c, first)
    before = mat.state(c, case.brushes())
    geometry = mat.timeline(c, case.brushes())
    source = model.parent / "panel.blend"
    check(
        not source.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(source), copy=True, compress=True),
        "未保存参考工程",
    )
    members = set(bpy.data.materials)
    trial = gs.evaluate(c, obj, spec)
    check(
        set(bpy.data.materials) == members
        and before == mat.state(c, case.brushes())
        and gs.paint.verify(c, first) == old,
        "试算留痕",
    )
    errors = []

    def block(d=spec, **kw):
        errors.append(reject(lambda: gs.evaluate(c, obj, d, install=True, **kw)))
        check(
            set(bpy.data.materials) == members
            and before == mat.state(c, case.brushes())
            and gs.paint.verify(c, first) == old,
            "失败后未复原",
        )

    block(expected="过期")
    block(validator=lambda *_: False)
    for new in (
        {"另名": "铜环"},
        {"槽位": [["中珠", 2]]},
        {"槽位": [["右珠", 8]]},
        {"槽位": [["不存在", 0]]},
        {"槽位": [["左珠", 0], ["中珠", 1], ["右珠", 2]]},
    ):
        wrong = deepcopy(spec)
        wrong["调整"][0]["分槽"].update(new)
        block(wrong)
    build = gs.build

    def interrupted(k, *args):
        if k == "银环":
            raise ValueError("模拟第二种分槽失败")
        return build(k, *args)

    with patch.object(gs, "build", interrupted):
        block()
    added = gs.evaluate(c, obj, spec, expected=trial["批次"], install=True)
    data = gs.paint.verify(c, first)
    check(
        added == dict(trial, 写入=True)
        and len(set(bpy.data.materials) - members) == 2
        and mat.timeline(c, case.brushes()) == geometry,
        "装入后形体或材质数变化",
    )
    for k in old["材质"]:
        check(old["材质"][k] == data["材质"][k], "共用底层材质被改")
    front = mat.state(c, case.brushes())
    check(front != before and len(data["材质"]) == 5, "分槽未生效")
    c.scene["分槽留样"] = canonical(
        dict(
            原件sha256=sha(source),
            旧件=before,
            装入=front,
            动作=geometry,
            实测=trial,
            拦截=errors,
            原材料=sorted(m.name for m in members),
        )
    )
    check(
        not model.exists()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "未保存分槽工程",
    )


def cold(c, kit, doc, model):
    import bpy

    case = module(kit, "slot_case")
    gs = module(kit, "grade_scene")
    mat = module(kit, "paint_case")
    record = json.loads(c.scene["分槽留样"])
    first = c.scene.objects["左珠"]
    right = c.scene.objects["右珠"]
    root, data, old, new = gs.existing(c, right)
    info = gs.verify(c, first)
    check(
        dict(info, 写入=False) == record["实测"]
        and record["装入"] == mat.state(c, case.brushes())
        and mat.timeline(c, case.brushes()) == record["动作"]
        and not gs.names(root)
        and info["分槽"]["朱釉"]["槽位"] == [["中珠", 1], ["右珠", 2]]
        and data["保留"] == {}
        and c.scene.objects["中珠"].material_slots[1].material
        == right.material_slots[2].material
        == new["朱釉"]
        and right.material_slots[0].material == new["银环"]
        and first.material_slots[0].material == old["翠釉"],
        "不同槽序的冷开指派不符",
    )
    errors = record["拦截"]

    def block(action):
        errors.append(reject(action))

    block(lambda: gs.paint.revoke(c, first))
    for m in (new["朱釉"], old["翠釉"]):
        n = next(n for n in m.node_tree.nodes if n.bl_idname == "ShaderNodeEmission")
        n.mute = True
        block(lambda: gs.revoke(c, right))
        n.mute = False
        root["另用"] = m
        block(lambda: gs.revoke(c, first))
        del root["另用"]
    right.material_slots[2].material = old["翠釉"]
    block(lambda: gs.revoke(c, right))
    right.material_slots[2].material = new["朱釉"]
    # One original plus one fork of that same alias, in the same transaction.
    doc2 = dict(
        名称="再分",
        接续=info["批次"],
        调整=[
            dict(材质=["朱釉"], 修改=dict(明度=0.7)),
            dict(材质=["朱釉"], 分槽=dict(另名="淡朱", 槽位=[["右珠", 2]]), 修改=dict(明度=1.2)),
        ],
    )
    second = gs.evaluate(c, first, doc2, install=True)
    check(
        second["改动槽数"] == 2
        and second["分出槽数"] == 1
        and second["保护槽数"] == 7
        and len(gs.layers(c, right)) == 2
        and len(gs.names(root)) == 1,
        "重复分配范围不同",
    )
    doc3 = dict(名称="改分支", 接续=second["批次"], 调整=[dict(材质=["淡朱"], 修改=dict(明度=1.3))])
    third = gs.evaluate(c, right, doc3, install=True)
    check(third["改动槽数"] == 1 and len(gs.layers(c, first)) == 3, "接续影响错误")
    gs.revoke(c, first)
    back = gs.revoke(c, right)
    check(
        back["恢复材质"] == 1
        and back["撤去材质"] == 2
        and back["合回槽数"] == 1
        and gs.verify(c, right) == info
        and mat.state(c, case.brushes()) == record["装入"],
        "接续单撤异常",
    )
    restore = gs.revoke(c, first)
    check(
        restore["恢复材质"] == 2
        and restore["合回槽数"] == 3
        and sorted(bpy.data.materials.keys()) == record["原材料"]
        and mat.timeline(c, case.brushes()) == record["动作"]
        and mat.state(c, case.brushes()) == record["旧件"]
        and not gs.names(root)
        and gs.ATTR not in root
        and gs.HISTORY not in root,
        "合回原槽或保护件变化",
    )
    gs.paint.revoke(c, first)
    return dict(
        sha256=sha(model),
        输入=digest(doc),
        实测=info,
        试算复原=True,
        单撤=True,
        九帧=True,
        再分配=True,
        原件sha256=record["原件sha256"],
        拦截=errors,
        批次=dict(改色=info["修订批次"], 原色=info["原批次"]),
    )


if __name__ == "__main__":
    from scene_study import run_study

    run_study(creation, cold)
