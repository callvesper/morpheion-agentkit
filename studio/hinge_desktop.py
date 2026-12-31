"""Real side-panel interaction on a disposable display with the packaged code."""

import importlib

import bpy
import numpy as np
from mathutils import Matrix

from morpheion_agentkit.live import Frame
from morpheion_agentkit.workbench import fingerprint
from review_desktop import click


def exercise(c, kit, area, ui, raw, send, shot):
    from morpheion_agentkit.hinge_case import Study

    demo = importlib.import_module(kit.__name__ + ".bend_demo")
    c.window.scene = bpy.data.scenes.new("折角 · 隔离桌面")
    study = Study(raw)
    case = study.case
    panel = kit.hinge_panel
    obj = demo.make(c, case)
    original = fingerprint(obj.data)
    kit.bend_panel.evaluate(c, [case.controls()], install=True, strain=case.strain)
    prior = fingerprint(obj.data)
    c.scene.frame_set(9)
    p = Frame(c).get(obj.name)["v"]
    view = area.spaces.active.region_3d
    view.view_location = (p.max(0) + p.min(0)) * 0.0005
    view.view_distance = np.ptp(p, axis=0).max() * 0.0015
    view.view_rotation = Matrix(
        np.column_stack([case.bend.params["弯向"], case.bend.params["骨向"], -case.axis])
    ).to_quaternion()
    panel.settings(c, case.controls(), study.options)
    cfg = c.window_manager.morpheion_agentkit_hinge
    ui.active_panel_category = "关节"
    yield 0.95
    assert ui.active_panel_category == "关节"
    shot("折角设置")
    prior_action = obj.data.shape_keys.animation_data.action
    prior_curve = list(prior_action.fcurves)
    prior_keys = list(obj.data.shape_keys.key_blocks)
    prior_record = panel.bend_keys.verify(obj, frame=9)
    yield from click(send, 1085, 478)
    yield 0.75
    assert cfg.note and fingerprint(obj.data) == prior and c.scene.frame_current == 9, "诊断未保留旧层"
    assert np.array_equal(p, Frame(c).get(obj.name)["v"])
    shot("折角诊断")
    c.scene.frame_set(1)
    yield 0.45
    yield from click(send, 1163, 478)
    yield 0.75
    assert c.scene.frame_current == 9 and fingerprint(obj.data) == prior, "最重帧定位失效"
    assert np.array_equal(p, Frame(c).get(obj.name)["v"])
    yield from click(send, 1242, 478)
    yield 0.85
    assert c.scene.frame_current == 9 and fingerprint(obj.data) != prior, "追加折角失败"
    assert obj.data.shape_keys.animation_data.action == prior_action
    assert list(prior_action.fcurves)[: len(prior_curve)] == prior_curve
    assert list(obj.data.shape_keys.key_blocks)[: len(prior_keys)] == prior_keys
    q = Frame(c).get(obj.name)["v"]
    assert np.array_equal(q[case.frozen], p[case.frozen]), "保护点移动"
    shift = float(np.linalg.norm(q - p, axis=1).max())
    assert 0.001 < shift < study.options["限移mm"] + 0.002
    shot("折角追加")
    yield from click(send, 1163, 244)
    yield 0.8
    assert c.scene.frame_current == 9 and fingerprint(obj.data) == prior, "撤回后旧层发生变化"
    assert obj.data.shape_keys.animation_data.action == prior_action
    assert list(prior_action.fcurves) == prior_curve
    assert list(obj.data.shape_keys.key_blocks) == prior_keys
    assert panel.bend_keys.verify(obj, frame=9) == prior_record
    assert np.array_equal(p, Frame(c).get(obj.name)["v"])
    shot("单撤折角")
    yield from click(send, 1106, 610)
    yield 0.85
    assert "校准" in cfg.note and fingerprint(obj.data) == prior and c.scene.frame_current == 9, (
        "单键试算没有保留旧层"
    )
    yield from click(send, 1233, 610)
    yield 0.95
    assert "1 键" in cfg.note and len(obj.data.shape_keys.key_blocks) == len(prior_keys) + 1, (
        "没有单独写入一个回传键"
    )
    assert list(prior_action.fcurves)[: len(prior_curve)] == prior_curve
    assert np.array_equal(p[case.frozen], Frame(c).get(obj.name)["v"][case.frozen])
    shot("受压回传")
    yield from click(send, 1163, 244)
    yield 0.72
    assert (
        fingerprint(obj.data) == prior
        and list(prior_action.fcurves) == prior_curve
        and np.array_equal(p, Frame(c).get(obj.name)["v"])
    )
    kit.bend_panel.rollback(c)
    assert not obj.data.shape_keys and fingerprint(obj.data) == original
    return dict(
        实际点击=["诊断", "定位", "追加", "撤回折角", "试算回传", "单键回传", "撤回折角"],
        定位帧=9,
        位移峰值mm=shift,
        保护点数=len(case.frozen),
        动作和原曲线不变=True,
        原补形键不变=True,
        保护点一致=True,
        底层轨迹复现=True,
        原网格一致=True,
    )
