"""Build and cold-open four explicit, editable mesh studies in a disposable background process."""

import json, sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_agentkit import bend_demo, bend_replay
from morpheion_agentkit.bend_pack import Layer, Skin, lengths
from morpheion_agentkit.bend_scene import Surface, rollback
from morpheion_agentkit.continuity import self_crossings
from morpheion_agentkit.core import check
from morpheion_agentkit.hinge import Hinge
from morpheion_agentkit.hinge_case import KINDS, Study, example
from morpheion_agentkit.hinge_keys import Overlay, open_layer, revoke
from morpheion_agentkit.live import Frame
from morpheion_agentkit.pose import stamp
from morpheion_agentkit.stretch_relay import Relay
from morpheion_agentkit.workbench import fingerprint
from storage import atomic, sha
from stretch_relay_check import CUES, trial


def prepare(c, kind):
    study = Study(example(kind))
    controls = study.case.controls()
    groups = (controls["保护组"], controls["影响组"])
    s, old = open_layer(c, extra=groups)
    check(bool(old) == study.layered and s.scene.frame_current == s.tick == 1, "原受压层或首帧有误")
    bend, _, _ = s.patch(controls)
    h = Hinge(s.rest, s.tri, bend.ids, study.options, influence=np.clip(bend.weight, 0.0, 1.0))
    skin = Skin(h.ids, s.weights, s.names)
    poses = []
    transforms = []
    prior = []
    for i, q, m in s.before():
        poses.append(q)
        transforms.append(m)
        prior.append(s.signature((q, m)))
    shift, material, coeff, maps, report = trial(kind, study, h, skin, poses, transforms)
    n = len(poses)
    layer = Layer("受压回传", h.ids, material[None, :], coeff[:, None], [n // 2], 0.0)
    relay = Relay(h)
    goal = [relay.move(shift, m) for m in maps]
    return dict(
        scene=s,
        old=old,
        groups=groups,
        layer=layer,
        relay=relay,
        report=report,
        start=poses,
        goal=goal,
        matrices=transforms,
        prior=stamp(prior),
        write=bool(np.any(material)),
    )


def build(c, kind, folder):
    study = Study(example(kind))
    obj = bend_demo.make(c, study.case)
    raw = fingerprint(obj.data)
    if study.layered:
        bend_replay.evaluate(c, [study.case.controls()], install=True, strain=study.case.strain)
    before = fingerprint(obj.data)
    data = prepare(c, kind)
    s = data["scene"]
    layer = data["layer"]
    relay = data["relay"]
    if data["write"]:
        tape = Overlay(s, data["old"], layer.ids, extra=data["groups"])
        for j, i in enumerate(s.frames):
            tape.keep(i, data["start"][j], data["matrices"][j], data["goal"][j])

        def inspect(i, q, m):
            relay.confirm(data["start"][i - 1], q, i)

        proof = tape.commit(
            [layer],
            dict(关节=study.case.controls(), 折角=study.options, 回传=CUES[kind]),
            budget=0.001,
            audit=inspect,
        )
        check(proof["涉及相穿对"] == 0 and proof["回装峰差mm"] < 0.001, "回装发生相穿或超差")
    check(c.scene.frame_current == 1, "回装未回到首帧")
    unit = 1000.0 * c.scene.unit_settings.scale_length
    from mathutils import Matrix

    for area in c.screen.areas:
        if area.type != "VIEW_3D":
            continue
        space = area.spaces.active
        space.overlay.show_overlays = False
        space.clip_start = 0.00001
        space.shading.light = "STUDIO"
        view = space.region_3d
        p = study.case.p
        view.view_location = (p.min(0) + p.max(0)) / (2.0 * unit)
        view.view_distance = max(0.004, float(np.ptp(p, axis=0).max() * 1.5 / unit))
        view.view_rotation = Matrix(
            np.column_stack(
                [study.case.bend.params["弯向"], study.case.bend.params["骨向"], -study.case.axis]
            )
        ).to_quaternion()
        view.view_perspective = "ORTHO"
    model = folder / (kind + ".blend")
    check(
        not model.exists()
        and not model.is_symlink()
        and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(model), compress=True),
        "试片写入失败",
    )
    account = dict(
        pixel_provenance="FITTED",
        sha256=sha(model),
        试片=kind,
        原网格=raw,
        底层网格=before,
        底层轨迹=data["prior"],
        写入=data["write"],
        受压底层=study.layered,
        量测=data["report"],
        原生回传键数=int(data["write"]),
    )
    atomic(model.with_suffix(".json"), account)
    print("写入", kind, account["sha256"], flush=True)


def audit(c, kind, record):
    check(
        c.scene.frame_current == 1
        and len(c.scene.objects) == 2
        and len(bpy.data.scenes) == 1
        and not bpy.data.libraries
        and not bpy.data.texts
        and not bpy.data.sounds
        and c.scene.render.fps == 24,
        "试片身份不符",
    )
    obj = c.active_object
    initial = Surface(c, extra=("保护材料", "作用材料"))
    full = []
    for i, q, m in initial.before():
        check(self_crossings(Frame(c).surface(obj.name))["严格相穿对"] == 0, "求值出现相穿")
        full.append(q)
    if record["写入"]:
        revoke(c)
    check(fingerprint(obj.data) == record["底层网格"], "单撤没有恢复原动作")
    data = prepare(c, kind)
    check(
        data["prior"] == record["底层轨迹"]
        and data["write"] == record["写入"]
        and stamp(data["report"]) == stamp(record["量测"]),
        "撤回重算结果与记录不符",
    )
    ids = data["layer"].ids
    relay = data["relay"]
    peak = 0.0
    points = []
    for i, (start, delta, v) in enumerate(zip(data["start"], data["goal"], full, strict=True), 1):
        relay.confirm(start, v, i)
        peak = max(peak, float(lengths(v[ids] - start[ids] - delta).max()))
        points.append(fingerprint_coords(v))
    check(peak < 0.001 and points[0] == points[-1], "真实回装超差或首尾未闭合")
    if record["受压底层"]:
        rollback(c)
    check(not obj.data.shape_keys and fingerprint(obj.data) == record["原网格"], "未恢复原位")
    return dict(
        试片sha256=record["sha256"],
        实际帧数=len(full),
        原生键数=int(data["write"]),
        形态回读峰差mm=peak,
        轨迹=stamp(points),
        首尾闭合=True,
        保护点峰差mm=0.0,
        相穿对=0,
        冷开单撤一致=True,
        全撤一致=True,
        确认帧数=len(points),
        折角受压证据=record["量测"],
    )


def fingerprint_coords(values):
    from morpheion_agentkit.live import fingerprint as digest

    return digest(values)


def main():
    mode, folder = sys.argv[sys.argv.index("--") + 1 :]
    root = Path(folder)
    check(
        bpy.app.background
        and not bpy.data.filepath
        and mode in ("生成", "核验")
        and not root.is_symlink()
        and not root.parent.is_symlink(),
        "请在独立后台和空场景中指定新目录或明确的试片目录",
    )
    if mode == "生成":
        root.mkdir(parents=True)
        for kind in KINDS:
            bpy.ops.wm.read_factory_settings(use_empty=True)
            build(bpy.context, kind, root)
    else:
        values = {}
        for kind in KINDS:
            model = root / (kind + ".blend")
            note = model.with_suffix(".json")
            check(not model.is_symlink() and not note.is_symlink(), "拒绝试片链接")
            data = json.loads(note.read_bytes())
            check(
                data["试片"] == kind
                and sha(model) == data["sha256"]
                and data["pixel_provenance"] == "FITTED",
                "试片摘要不符",
            )
            check(
                "FINISHED" in bpy.ops.wm.open_mainfile(filepath=str(model), load_ui=False, use_scripts=False),
                "试片冷开失败",
            )
            values[kind] = audit(bpy.context, kind, data)
            print("复验", kind, values[kind]["形态回读峰差mm"], flush=True)
        record = root / "cold-check.json"
        check(not record.is_symlink(), "拒绝回读记录链接")
        if record.exists():
            check(stamp(json.loads(record.read_bytes())) == stamp(values), "复开证据变化")
        else:
            atomic(record, values)
        print("试片复验", stamp(values), flush=True)


if __name__ == "__main__":
    main()
