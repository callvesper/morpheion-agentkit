"""Run the shipped review operators on a disposable, explicitly provided assembly."""

from copy import deepcopy
import importlib

import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.actuator import install
from morpheion_agentkit.pose import plan
from morpheion_agentkit.review_data import checked, seal
from loft_studio import snapshot, separate
from plugin_test import installed, array_selection


def refused(fn, words):
    try:
        fn()
    except ValueError as exc:
        check(words in str(exc), "错误拒收原因 " + str(exc))
    else:
        raise ValueError("未拦截 " + words)


def verify(c, recipe):
    check(
        type(recipe) is dict and set(recipe) == {"基面", "控制", "回传", "峰值"}, "需要带控制的迁移复查试片"
    )
    doc, control, record = recipe["基面"], recipe["控制"], recipe["峰值"]
    data = checked(record)
    before = snapshot(c)
    try:
        with installed() as kit, separate(c, doc) as group:
            panel = kit.review_panel
            recall = importlib.import_module(kit.__name__ + ".recall_pose")
            obj = group.parts[data["部件"]]
            master = group.parts[control["主件"]]
            axes, edits, _ = plan(doc, control)
            install(group, control, axes, edits)
            obj.select_set(True)
            c.view_layer.objects.active = obj
            c.view_layer.update()
            base = recall.signatures(c, group.parts)
            flags = array_selection(obj)

            for item in recipe["回传"]:
                active = panel.load(c, item)
                for kind, ids in active["ids"].items():
                    if len(ids):
                        panel.select_points(c, panel.valid(c), kind)
                        actual = np.flatnonzero(panel.picker.masks(obj.data)[0])
                        check(np.array_equal(np.sort(ids[:1024]), actual), "回传选区内容变化")
                panel.picker.operate(c, None, "RESTORE")
                check(array_selection(obj) == flags, "回传选区未还原")
                panel.clear()
            # Partial edits and changed control values must never be overwritten.
            key = "控制_" + next(iter(edits))
            master[key] = 0.167
            master.update_tag(refresh={"OBJECT"})
            c.view_layer.update()
            refused(lambda: recall.switch(c, data, False, panel.clear), "当前姿势不符")
            check(master[key] == 0.167, "覆盖了用户姿势")
            master[key] = 0.0
            master.update_tag(refresh={"OBJECT"})
            c.view_layer.update()

            def fail():
                raise ValueError("注入回读失败")

            refused(lambda: recall.switch(c, data, False, fail), "注入回读失败")
            check(recall.signatures(c, group.parts) == base, "未回退至静止")
            wrong = deepcopy(data)
            wrong["全档读数"]["新网指纹"] = "0" * 64
            refused(lambda: recall.switch(c, wrong, False, panel.clear), "回读不符")
            check(recall.signatures(c, group.parts) == base, "指纹错误后未回退")
            recall.switch(c, data, False, lambda: panel.load(c, record))
            state = panel.valid(c)
            check(state["side"] == "密网" and state["peak"] == data["密网点"], "峰值定位错误")
            panel.select_points(c, state, "动作峰点")
            check(
                np.flatnonzero(panel.picker.masks(obj.data)[0]).tolist() == [data["密网点"]],
                "动作峰值选区错误",
            )
            panel.picker.operate(c, None, "RESTORE")
            stale = deepcopy(data)
            stale["连边摘要"]["密网"] = "1" * 64
            refused(lambda: panel.load(c, seal(stale)), "过期")
            check(panel.current(c) is None, "过期记录仍显示")
            if recipe["回传"]:
                refused(lambda: panel.load(c, recipe["回传"][0]), "过期")
            recall.switch(c, data, True, panel.clear)
            check(
                recall.signatures(c, group.parts) == base and array_selection(obj) == flags,
                "选区或动作未回位",
            )
            refused(lambda: panel.load(c, record), "过期")
            # A duplicate matching object prevents uniquely binding all controls.
            extra = obj.copy()
            try:
                c.collection.objects.link(extra)
                c.view_layer.update()
                refused(lambda: recall.switch(c, data, False, panel.clear), "同源副本")
            finally:
                import bpy

                bpy.data.objects.remove(extra, do_unlink=True)
                c.view_layer.update()
            return dict(
                回位=True,
                回传记录数=len(recipe["回传"]),
                峰点=int(state["peak"]),
                选区还原=True,
                换网拦截=True,
                旧姿势拦截=True,
                保留手改=True,
                复现还原=True,
                读回失败回退=True,
                同源副本拦截=True,
            )
    finally:
        check(snapshot(c) == before, "复查安装包测试未回位")
