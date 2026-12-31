"""Validate actual Blender curves at every integer frame, including the return to rest."""

from morpheion_agentkit import rig_clock, rig_presets
from morpheion_agentkit.core import check
from morpheion_agentkit.function_mesh import unpack
from morpheion_agentkit.measures import Landmarks
from morpheion_agentkit.motion_frames import at
from morpheion_agentkit.pose import projected, stamp
from morpheion_agentkit.quad_audit import QuadAudit
from morpheion_agentkit.recall_pose import signatures


def bake(c, group, binding, profile, doc, gap, rulers=None):
    from measure_studio import reading, windows

    frames, master, rig, parts = rig_presets.context(c)
    channels = rig_clock.install(c, master, rig, parts, frames, gap)
    centers, edits, _ = profile
    rest = {item["名称"]: unpack(item["形体"]["函数面"])[1] for item in doc["部件"]}
    names = {item["名称"]: item.get("面组", []) for item in doc["部件"]}
    audits = {k: QuadAudit.from_mesh(ob.data, names[k]) for k, ob in parts.items()}
    checks = windows(rulers or {}, names, [r["名称"] for r in frames])
    states = []
    problems = []
    peak = 0.0
    metrics = []
    try:
        for frame in range(1, c.scene.frame_end + 1):
            c.scene.frame_set(frame)
            controls, angles, bones = at(binding, frame, gap)
            ref = binding.assembly(projected(rest, centers, edits, controls, angles), bones)
            # Pose-specific visibility tests apply at their named keys, not neighbouring ticks.
            key = frames[((frame - 1) // gap) % len(frames)]["名称"] if (frame - 1) % gap == 0 else None
            geometry, digest, warnings, deviation = reading(c, group, names, audits, ref, checks.get(key))
            if rulers is not None:
                measurements, extra = Landmarks(rulers, geometry).read(False)
                warnings.extend(extra)
                metrics.append(dict(帧=frame, **measurements))
            if (frame - 1) % gap == 0:
                i = ((frame - 1) // gap) % len(frames)
                if digest != frames[i]["求值"]:
                    warnings.append(dict(项目="关键姿势不一致", 姿势=frames[i]["名称"]))
            states.append(rig_clock.state(master, rig, parts, frames[0], digest))
            peak = max(peak, deviation)
            if warnings:
                problems.append(dict(帧=frame, 原因=warnings))
            del geometry
    finally:
        c.scene.frame_set(1)
    if not problems:
        rig_clock.remember(master, gap, states)
    result = dict(
        帧数=len(states),
        帧距=gap,
        曲线数=channels,
        逐帧摘要=stamp(states),
        帧率=24,
        峰差mm=peak,
        未过=problems,
        范围="整数帧，包含末段回到原位。帧间仍可能有未采到的极值。",
    )
    if rulers is not None:
        result["量体"] = metrics
    return result


def confirm(c, actual):
    frames, master, rig, parts = rig_presets.context(c)
    saved = rig_clock.data(master)
    states = saved["状态"]
    check(
        saved["帧距"] == actual["帧距"]
        and actual["帧数"] == len(states) == c.scene.frame_end
        and c.scene.frame_start == 1
        and c.scene.frame_current == 1
        and c.scene.render.fps == actual["帧率"]
        and stamp(states) == actual["逐帧摘要"]
        and not actual["未过"],
        "冷开时间轴不符",
    )
    try:
        for i, token in enumerate(states, 1):
            c.scene.frame_set(i)
            check(
                rig_clock.state(master, rig, parts, frames[0], signatures(c, parts)) == token,
                "冷开动画不同，帧 " + str(i),
            )
    finally:
        c.scene.frame_set(1)
    return dict(
        回读帧数=len(states), 逐帧摘要=stamp(states), 峰差mm=actual["峰差mm"], 曲线数=actual["曲线数"]
    )


def gain_sample(c, body, channels, field, interval, value):
    """Substitute a single fitted gain on the current pose, then restore its drivers."""
    import numpy as np
    from local_capture import positions, topology
    from morpheion_agentkit.pose_correct import curve_gain

    check(
        channels
        and np.isfinite(value)
        and np.isfinite(interval).all()
        and abs(interval[1] - interval[0]) > 1e-7,
        "强度复查需要有效驱动值、区间和通道",
    )
    goal = curve_gain(interval, value)
    owner = channels[0].id_data
    drivers = []
    original = []
    for channel in channels:
        check(channel.id_data == owner and owner.animation_data, "复查通道需共用驱动宿主")
        path = channel.path_from_id(field)
        f = owner.animation_data.drivers.find(path)
        check(f and not f.mute and f.is_valid and f not in drivers, "驱动无效、已静音或重复 " + path)
        drivers.append(f)
        original.append(float(getattr(channel, field)))
    check(np.isfinite(original).all() and np.ptp(original) < 1e-6, "同组通道强度不同")

    scale = c.scene.unit_settings.scale_length * 1000
    topo = topology(body.data)

    def current():
        return positions(c, body, scale, topo)

    def update():
        owner.update_tag()
        c.view_layer.update()

    before = current()
    try:
        for f in drivers:
            f.mute = True
        update()
        for channel in channels:
            setattr(channel, field, goal)
        update()
        check(all(abs(getattr(ch, field) - goal) < 1e-6 for ch in channels), "复查强度被覆盖")
        distance = np.linalg.norm(current() - before, axis=1)
    finally:
        for ch, initial, f in zip(channels, original, drivers):
            setattr(ch, field, initial)
            f.mute = False
        update()
        restored = float(np.linalg.norm(current() - before, axis=1).max())
        check(
            restored <= 0.0005
            and all(
                f.is_valid and not f.mute and abs(getattr(ch, field) - initial) < 1e-6
                for ch, initial, f in zip(channels, original, drivers)
            ),
            "强度复查未复原",
        )
    index = int(distance.argmax())
    return dict(
        驱动值=value,
        回放强度=original[0],
        曲线强度=goal,
        强度差=abs(original[0] - goal),
        位移差mm=float(distance[index]),
        峰点=index if distance[index] else None,
        复原误差mm=restored,
    )


def audit_gain(c, body, rig, frames, gap, spec):
    """Cold-read named poses, between-key integers and half frames including the loop seam."""
    from math import degrees, hypot, atan2

    scene = c.scene
    start = (scene.frame_current, scene.frame_subframe)
    rows = []
    axis = "XYZ".index(spec["轴"])
    channel = body.data.shape_keys.key_blocks[spec["键"]]
    try:
        for tick in range(2 * (scene.frame_end - 1) + 1):
            frame = 1 + tick / 2
            scene.frame_set(int(frame), subframe=frame % 1)
            bone = rig.evaluated_get(c.evaluated_depsgraph_get()).pose.bones[spec["骨"]]
            rest = bone.bone.matrix_local.to_quaternion()
            q = rest @ bone.rotation_quaternion.normalized() @ rest.inverted()
            if q.w < 0:
                q.negate()
            check(hypot(q.w, q[axis + 1]) > 1e-6, "当前骨姿的指定轴扭转不唯一")
            value = degrees(2 * atan2(q[axis + 1], q.w))
            name = frames[(tick // (2 * gap)) % len(frames)]["名称"] if tick % (2 * gap) == 0 else None
            if name in spec["驱动值"]:
                check(abs(value - spec["驱动值"][name]) < 0.001, "骨角与输入驱动值不符 " + name)
            row = gain_sample(c, body, [channel], "value", spec["区间"], value)
            rows.append(dict(帧=frame, 档位=name, **row))
    finally:
        scene.frame_set(start[0], subframe=start[1])
    return dict(
        键=spec["键"],
        骨=spec["骨"],
        轴=spec["轴"],
        区间=spec["区间"],
        样本数=len(rows),
        强度峰差=max(rows, key=lambda r: r["强度差"]),
        位移峰差=max(rows, key=lambda r: r["位移差mm"]),
        复原峰差mm=max(r["复原误差mm"] for r in rows),
        逐帧=rows,
    )
