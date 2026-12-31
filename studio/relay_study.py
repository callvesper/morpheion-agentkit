"""Cold-read the installed add-on's one-key pressure correction and the original animation."""

import importlib
import json
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_agentkit.core import check
from morpheion_agentkit.hinge_case import Study
from morpheion_agentkit.relay_stroke import coefficients, timing
from storage import atomic, canonical, digest, sha


def export(spec):
    from scene_study import export_study

    def verify(r):
        data = r["回传"]
        check(
            r["配方摘要"] == digest(spec)
            and r["原网复原"]
            and r["底层复原"]
            and r["过渡中止复原"] == (data["原生写入"] and spec["单键"].get("分段", 2) > 1)
            and r["保护峰差mm"] == 0.0
            and r["原生时刻数"] >= data["帧数"]
            and data["形态数"] in (0, 1)
            and (
                not data["原生写入"]
                or (data["回读采样数"] == data["采样数"] and data["过渡与整帧峰差mm"] < 0.001)
            )
            and r["回放峰差mm"] < 0.001
            and not r["相穿对"],
            "回传试件冷开结果不同",
        )

    return export_study("受压回传", spec, __file__, verify)


def module(kit, k):
    return importlib.import_module(kit.__name__ + "." + k)


def first(c, kit, spec, study, path, save):
    import bpy
    from mathutils import Matrix

    from morpheion_agentkit.workbench import fingerprint

    trial = study.case
    obj = module(kit, "bend_demo").make(c, trial)
    initial = fingerprint(obj.data)
    if study.layered:
        kit.bend_panel.evaluate(c, [trial.controls()], install=True, strain=trial.strain)
    start = fingerprint(obj.data)
    op = module(kit, "relay_scene").evaluate
    begin = time.monotonic()
    info = op(c, trial.controls(), study.options, spec["单键"], install=save, detail=True)
    if not save:
        check(fingerprint(obj.data) == start, "试算改动原件")
        return info
    obj["回传耗时秒"] = time.monotonic() - begin
    obj["回传读回"] = canonical(info)
    obj["回传底层"] = start
    obj["回传基准"] = initial
    view = trial.bend.params
    unit = c.scene.unit_settings.scale_length * 1000.0
    for area in c.screen.areas:
        if area.type == "VIEW_3D":
            space = area.spaces.active
            space.clip_start = 0.00001
            space.overlay.show_overlays = False
            pos = space.region_3d
            pos.view_location = (trial.p.min(0) + trial.p.max(0)) / (2 * unit)
            pos.view_distance = max(0.004, float(np.ptp(trial.p, axis=0).max() * 1.5 / unit))
            pos.view_rotation = Matrix(
                np.column_stack([view["弯向"], view["骨向"], -trial.axis])
            ).to_quaternion()
            pos.view_perspective = "ORTHO"
    c.scene.frame_set(spec["单键"]["校准帧"])
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "工程未保存",
    )


def capture(c, moments):
    from morpheion_agentkit.continuity import self_crossings
    from morpheion_agentkit.live import Frame

    old = c.scene.frame_current
    obj = c.active_object
    out = {}
    try:
        for t in moments:
            a = int(np.floor(t))
            c.scene.frame_set(a, subframe=t - a)
            surface = Frame(c).surface(obj.name)
            check(not self_crossings(surface, limit=1)["严格相穿对"], f"第 {t} 帧自穿")
            out[t] = surface["v"]
    finally:
        c.scene.frame_set(old)
    return out


def audit(c, kit, spec, study, path):
    import bpy

    from morpheion_agentkit.bend_pack import lengths
    from morpheion_agentkit.live import fingerprint as vertex
    from morpheion_agentkit.stretch_relay import Relay
    from morpheion_agentkit.workbench import fingerprint
    from hinge_study import calibrated

    obj = c.active_object
    info = json.loads(obj["回传读回"])
    frames = range(1, len(study.case.angles) + 1)
    cfg = timing(spec["单键"], frames)
    weights = coefficients(cfg)
    check(
        not bpy.data.libraries
        and not bpy.data.texts
        and c.scene.frame_current == cfg["校准帧"]
        and len(c.scene.objects) == 2
        and c.scene.frame_end == frames.stop - 1,
        "时钟不符",
    )
    moments = sorted(set(frames) | weights.keys())
    check(len(moments) * len(obj.data.vertices) <= 12_000_000, "复读试片过大")
    corrected = capture(c, moments)
    if info["原生写入"]:
        module(kit, "hinge_keys").revoke(c)
    check(fingerprint(obj.data) == obj["回传底层"], "未单撤")
    base = capture(c, moments)
    s, op = calibrated(c, study, kit)
    relay = Relay(op)
    for i, q in corrected.items():
        if i in weights:
            relay.confirm(base[i], q, i)
        else:
            check(np.array_equal(q, base[i]), "段外变化")
    scene = module(kit, "relay_scene")
    failure = False
    if info["原生写入"] and cfg["分段"] > 1:
        from unittest.mock import patch

        # Fail in the installed overlay, specifically during the first fractional read.
        tick = c.scene.frame_current
        before = obj.data.shape_keys.animation_data.action if obj.data.shape_keys else None
        original = scene.Contact.find

        def interfere(contact, *args, **kwargs):
            if c.scene.frame_subframe > 0:
                raise ValueError("过渡读回中止")
            return original(contact, *args, **kwargs)

        with patch.object(scene.Contact, "find", interfere):
            try:
                scene.evaluate(c, study.case.controls(), study.options, spec["单键"], install=True)
            except ValueError as exc:
                failure = str(exc) == "过渡读回中止"
        after = obj.data.shape_keys.animation_data.action if obj.data.shape_keys else None
        check(
            failure
            and before == after
            and fingerprint(obj.data) == obj["回传底层"]
            and c.scene.frame_current == tick
            and c.scene.frame_subframe == 0
            and all(np.array_equal(p, base[t]) for t, p in capture(c, moments).items()),
            "过渡被拒绝后没有完整恢复底层",
        )
    repeat = scene.evaluate(
        c, study.case.controls(), study.options, spec["单键"], install=True, detail=True
    )
    check(info == json.loads(canonical(repeat)), "复建数据不符")
    again = capture(c, moments)
    err = max(float(lengths(v - again[t]).max()) for t, v in corrected.items())
    check(err < 0.001, "原生重放超差")
    if repeat["原生写入"]:
        module(kit, "hinge_keys").revoke(c)
    check(fingerprint(obj.data) == obj["回传底层"], "复建后未能回到旧动作")
    if study.layered:
        kit.bend_panel.rollback(c)
    check(fingerprint(obj.data) == obj["回传基准"] and not obj.data.shape_keys, "原蒙皮变化")
    return dict(
        配方摘要=digest(spec),
        sha256=sha(path),
        原生时刻数=len(corrected),
        原网复原=True,
        过渡中止复原=failure,
        底层复原=True,
        相穿对=0,
        保护峰差mm=0.0,
        回放峰差mm=err,
        求值摘要=digest([vertex(p) for p in corrected.values()]),
        回传=info,
        应用秒=obj["回传耗时秒"],
    )


def main():
    import bpy

    from plugin_test import installed

    name, mode, key = sys.argv[sys.argv.index("--") + 1 :]
    file = Path(name)
    spec = json.loads(file.read_bytes())
    path = file.with_suffix(".blend")
    study = Study(spec["关节"])
    check(bpy.app.background and mode in ("构建", "试算", "复开"), "请从座舱调用")
    if mode != "复开":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        if mode == "复开":
            result = audit(bpy.context, kit, spec, study, path)
            atomic(file.parent / "readback.json", dict(result, 标识=key))
        else:
            result = first(bpy.context, kit, spec, study, path, mode == "构建")
            if mode == "试算":
                atomic(file.parent / "readback.json", result)


if __name__ == "__main__":
    main()
