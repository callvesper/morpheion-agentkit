"""Exercise the installed add-on through its Blender sidebar on a private display."""
from morpheion_core import json_io as json
import os
from pathlib import Path
import bpy

from paint_study import module
from review_desktop import click
from flex_study import create, motion, snapshot


def exercise(c,kit,area,ui,raw,send,shot):
    c.window.scene=bpy.data.scenes.new("活动骨链")
    obj=create(c,kit,raw)
    p=Path(os.environ["TMPDIR"])/"跨段.json"
    ui.active_panel_category="屈伸"
    state=c.window_manager.morpheion_agentkit_flex
    raw["配方"]["关节"][0]["轴线偏移mm"]=[[-18.,0.,0.],[0.,.18,.35],[32.,0.,0.]]
    p.write_text(json.dumps(raw,ensure_ascii=False))
    state.path=str(p)
    frame=1+raw["试片"]["弯角度"].index(max(raw["试片"]["弯角度"]))
    c.scene.frame_set(frame)
    before=snapshot(c,kit,obj)
    native=module(kit,"flex_scene")
    yield 1.
    assert ui.active_panel_category=="屈伸" and obj==c.active_object
    shot("原片")
    yield from click(send,1101,180)
    assert state.token and snapshot(c,kit,obj)==before,state.message
    floor=next(iter(json.loads(state.stats)["分项"].values()))["局部压缩"]
    span=next(iter(json.loads(state.stats)["分项"].values()))["沿段"]
    assert span and span["有效"]==span["总计"] and span["同帧厚度起伏mm"]>0
    assert span["原中线起伏mm"] is not None and span["原厚度起伏mm"]>0
    assert floor["采样数"]==len(raw["配方"]["运动轨"]["时刻"]) and len(floor["三角点"])==3
    shot("试算")
    yield from click(send,1217,180)
    assert not state.token and "已装入" in state.message,state.message
    evidence=native.verify(c)
    assert evidence["中间帧数"]==len(raw["试片"]["弯角度"])-1
    shot("装入")
    yield from click(send,1100,205)
    assert "核对" in state.message,state.message
    shot("核对")
    readout=p.with_name("各段.json")
    readout.write_text(json.dumps(motion(raw),ensure_ascii=False))
    state.path=str(readout)
    yield .45
    yield from click(send,1100,231)
    assert "已量" in state.message,state.message
    trace=next(iter(json.loads(state.stats)["汇总"].values()))
    assert trace["轴旋峰值度"]>0.1 and trace["中心偏离峰值mm"]>0.1
    shot("量链")
    yield from click(send,1220,205)
    assert "单撤" in state.message and snapshot(c,kit,obj)==before,state.message
    shot("单撤")
    state.path=""
    state.bone="远端"
    state.radius=18.
    state.direction=raw["配方"]["关节"][0]["弯向"]
    state.peak=max(raw["试片"]["弯角度"])
    state.block="保护材料"
    yield .48
    yield from click(send,1100,180)
    assert state.token,state.message
    shot("直接选骨")
    state.motion=.9
    assert not state.token and snapshot(c,kit,obj)==before
    return dict(作用对象=obj.name,中间帧数=evidence["中间帧数"],装入保留原动作=True,局部压缩=floor,沿段=span,
                 改档清空=True,装入点击数=2,核对点击数=1,单撤点击数=1,
                 实际点击=["运动谱试算","装入","核对","量链","单撤","选骨试算"],滑移mm=trace["中心偏离峰值mm"])
