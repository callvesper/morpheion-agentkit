"""Headless, local, native-only explicit overlay operation. Source files are never saved."""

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
    family, step, src, table, dst, temp = sys.argv[sys.argv.index("--") + 1 :]
    check(bpy.app.background and Path(src).samefile(bpy.data.filepath), "需要指定的工程")
    c = bpy.context
    continuation = family == "edition"
    divide = family == "slot"
    if continuation or divide:
        family = "grade"
    with installed() as kit:
        check(family in ("interpose", "cohort", "groom", "grade", "hem", "allowance", "cladding", "drape", "flare", "transfer", "palette"), "未知工序")
        if family == "palette":
            request = json.loads(Path(table).read_bytes())
            check(
                step == "试算"
                and not Path(dst).exists()
                and not bpy.data.libraries
                and set(request) == {"对象"},
                "请用分槽列槽",
            )
            obj = c.view_layer.objects.get(request["对象"])
            atomic(Path(dst), module(kit, "grade_slot").inventory(c, obj))
            return
        scene = module(kit, family + "_scene")
        panel = module(kit, family + "_panel")
        if step == "核对":
            data = json.loads(Path(dst).read_bytes())
            one = c.view_layer.objects[data["成员"][0]]
            check(scene.verify(c, one)["批次"] == data["批次"], "冷开批次不同")
            if family == "groom":
                check(scene.inspect(c, one) == data["梳理后"], "冷开梳理层次不同")
            if family in ("hem", "allowance", "cladding", "drape", "flare", "transfer"):
                check(scene.replay(c, one)["形态摘要"] == data["形态摘要"], "冷开衣形不同")
            back = scene.revoke(c, one)
            if family == "grade":
                check(
                    back.get("撤去材质", back["恢复材质"]) == len(data["分项"])
                    and back.get("合回槽数", 0) == data.get("分出槽数", 0)
                    and back["原批次"] == data["原批次"],
                    "原配色恢复失败",
                )
                if continuation or (divide and "接续" in data):
                    check(scene.verify(c, one)["批次"] == data["接续"], "冷开单撤后前批次变化")
            elif family == "groom":
                check(back["撤回层数"] == len(data["成员"]), "冷开撤梳理层数不同")
            elif family in ("hem", "allowance"):
                check(
                    back["撤回键数"] == data["留键数"] and back["保留补样"] == data["保留补样"]
                    and (family!="allowance" or back["保留改摆"]==data["保留改摆"]),
                    "衣片单撤不符",
                )
            elif family=="transfer":
                check(back["撤回件数"]==len(data["成员"]) and back["撤回节点数"]==data["轨迹节点数"],"转移单撤不符")
            elif family=="flare":
                check(back["撤回件数"]==len(data["成员"]) and back["撤回键数"]==data["留键数"] and back["保留同移"]==data["底层同移数"],"扩口单撤不符")
            elif family in ("cladding", "drape"):
                check(back["保留"]==data["承载"] and back["撤去"]==data["目标"] and back["批次"]==data["批次"],"随动层撤回不符")
            elif family == "cohort":
                check(back["撤回件数"] == len(data["成员"]), "冷开同移件数不同")
            else:
                check(back["撤回键数"] == data["新增键数"], "冷开未能单撤")
            return
        check(step in ("装入", "试算") and not Path(dst).exists(), "需要新的试算记录")
        check(
            not bpy.data.libraries and not any(o.is_editmode for o in bpy.data.meshes),
            "另存模式只处理本地网格工程",
        )
        raw = json.loads(Path(table).read_bytes())
        if family in ("groom", "grade", "hem", "allowance", "cladding", "drape", "flare", "transfer"):
            check(type(raw) is dict and set(raw) == {"对象", "配方"}, "座舱需要完整对象清单")
        objs, spec = panel.inputs(c, raw)
        if family == "groom" and spec.get("诊断") is True:
            check(step == "试算" and set(spec) <= {"诊断", "层次"}, "诊断仅接受层次检查，不能另存")
            atomic(Path(dst), scene.diagnose(c, objs, spec.get("层次", [])))
            return
        if divide:
            spec = module(kit, "grade_slot").expand(scene.paint.verify(c, objs), spec)
        if continuation and "接续" not in spec:
            spec = dict(spec, 接续=scene.verify(c, objs)["批次"])
        result = scene.evaluate(c, objs, spec, install=step == "装入")
        if divide:
            result["使用表"] = dict(对象=objs.name, 配方=spec)
        if family in ("cladding", "drape"):
            result["成员"]=[result["目标"]]
        elif family in ("grade", "hem", "allowance"):
            result["成员"] = [objs.name]
        elif family == "groom":
            result["成员"] = [o.name for o in objs]
        elif family == "cohort":
            result["成员"] = [objs[k].name for k in scene.Roster(spec).members]
        if step == "装入":
            check(
                not Path(temp).exists()
                and "FINISHED"
                in bpy.ops.wm.save_as_mainfile(
                    filepath=temp, copy=True, compress=True, relative_remap=True
                ),
                "生成副本失败",
            )
        atomic(Path(dst), result)


if __name__ == "__main__":
    main()
