"""Compatibility and bounded, non-executing suggestions for built-in portrait blanks."""
from hashlib import sha256
import json
from pathlib import Path

from morpheion_core import json_io
from morpheion_core.shape_check import measure

SAMPLES = Path(__file__).resolve().parent / "samples"
# Digests include the expanded adapter, as in cpp_runner.bundled_source().
# The first entry in each pair is 854aca1, the second a1cd080 / 5261a2c.
HISTORY = {
    "head.cpp": ("4a4f807a3f7e88dcce203078f2c903cfec0d1a5b2abb92bc380b601687543ad0",
                 "1965b117bd050e2866e4cc3aa71404c9245f65fd950a45bf1e7b58490bc0ebce"),
    "cranium.cpp": ("9559433f32fa2ef4f4e9c5597b565e2018f5c75051d1d4b063c216aeb77f1329",
                    "a98c13d7f028b44eb3d60fcfe470f81359f078ab1b3d764e0315706c773e0797"),
}


# Native function before jaw_follow (3bc66cd and 242855c). The control
# defaults to zero, preserving coordinates and UVs for both charts.
PRE_FOLLOW = {
    "head.cpp": "8123392c62b382d8880f7336f544c95cc2fda3842b67ccd5cacb91395fc294ab",
    "cranium.cpp": "346fde6f7dcef15cd7b5ee485ea7e54328d010112eb0cb2f5d4546a61a855520",
}


def profile_parameters(form, source_digest):
    """Migrate validated passive metadata only between known revisions of the same chart."""
    from cpp_runner import load_source

    old = form.get("源摘要")
    params = form.get("参数", {})
    if not (form.get("类型") == "球面" and params.get("粗模") == params.get("肖像") == 1
            and "head_basis" in params and "jaw_follow" not in params):
        return None
    if "crown_profile" in params:
        for name, digest in PRE_FOLLOW.items():
            if old == digest and "crown_follow" in params and source_digest == sha256(load_source(SAMPLES/name)).hexdigest():
                return dict(params, jaw_follow=0)
        return None
    for name, pair in HISTORY.items():
        if old in pair and source_digest == sha256(load_source(SAMPLES / name)).hexdigest():
            profile = pair.index(old)
            if ("crown_follow" in params) == bool(profile):
                return dict(params, crown_profile=profile, crown_follow=params.get("crown_follow", 0), jaw_follow=0)
    return None


def _crown_spec():
    rows = json_io.loads((SAMPLES / "portrait-lines.json").read_bytes())
    return next(row for row in rows if row["名称"] == "颅顶中央")


def crown_arch(p, tri, boxes):
    """Use the same two first-hit sections and limits as the finished head."""
    spec = _crown_spec()
    row = measure(p, tri, spec, boxes)
    return dict(readings_mm=row["读数mm"], bounds_mm=spec["上下限"],
                missing=row["缺测线"], 通过=row["通过"])


def _regenerate(shape, changes, blank, style, live, argv):
    """Prefer the user's original flags. Never load paths or execute a suggested command."""
    if (argv and list(argv[:2]) == ["generate", "head"]
            and not set(argv).intersection({"--params", "--reuse", "--try-params"})):
        args = list(argv)
        for key, value in changes.items():
            flag = "--" + key.replace("_", "-")
            if flag in args:
                args[args.index(flag)+1] = str(value)
            else:
                args.extend([flag, str(value)])
        return args
    form = shape["函数面"]
    params = json_io.external(form["参数"])
    if "crown_profile" not in params:
        params["crown_profile"] = int("crown_follow" in params)
    density, tolerance = form.get("采样", [1, 0])
    args = ["generate", "head"]
    presets = json_io.loads((SAMPLES / "head-presets.json").read_bytes())
    for name, preset in json_io.external(presets).items():
        if preset.items() <= params.items():
            args.extend(["--preset", name])
            # All six presets supply the portrait mode, sidedness, transition
            # and both cheek gains. The other numeric offsets default to zero.
            defaults = dict(face_width_scale=1, face_height_scale=1, jaw_width_factor=1,
                            crown_follow=.6 if params["crown_profile"] else 0, crown_profile=1)
            params = {k: v for k, v in params.items()
                      if k not in preset and v != defaults.get(k, 0)}
            break
    params.update(changes)
    for key in ("head_basis", "face_height_scale", "skull_arc", "contour_blend"):
        if key in params:
            value = params.pop(key)
            args.extend(["--" + key.replace("_", "-"), str(int(value)) if int(value) == value else str(value)])
    if params:
        args.extend(["--params", json.dumps(params, separators=(",", ":"))])
    args.extend(["--multiplier", str(density)])
    if tolerance:
        args.extend(["--error", str(tolerance)])
    if not blank:
        args.extend(["--features", "on"])
        pens = shape.get("修形", [])
        if isinstance(pens, dict):
            pens = [pens]
        pen = next((row for row in reversed(pens) if "雕刻" in row), {})
        for key in pen.get("disabled_features", ()):
            args.extend(["--" + key, "off"])
        if "立耳" not in shape:
            args.extend(["--ears", "off"])
        else:
            ears = {k: v for k, v in shape["立耳"].items() if k.startswith("ear_")}
            if ears:
                args.extend(["--ear-params", json.dumps(ears, ensure_ascii=False, separators=(",", ":"))])
        if style:
            args.extend(["--style", style])
    args.extend(["--inspect", "head-blank" if blank else "head"])
    if live:
        args.append("--validate")
    return args


def guidance(shape, readings, *, blank=False, style=None, live=False, argv=None):
    """Explain active gauges. A blank forecast never overrides a failed feature check."""
    params = shape.get("函数面", {}).get("参数", {})
    if params.get("粗模") != 1 or params.get("肖像") != 1:
        return {}
    advice = []
    changes = {}
    if blank:
        arch = readings.get("crown_arch")
    else:
        row = readings.get("颅顶中央")
        arch = dict(readings_mm=row["读数mm"], bounds_mm=_crown_spec()["上下限"],
                    missing=row["缺测线"], 通过=row["通过"]) if row else None
    if arch and not arch["通过"]:
        low, _ = arch["bounds_mm"]
        keys = ["skull_arc", "skull_width", "model_crown", "forehead_height", "crown_follow"]
        if arch["missing"]:
            reason = "颅顶截线缺测，请先核对头坯的毫米尺度、朝向及网格覆盖。"
        elif min(arch["readings_mm"]) < low:
            reason = "中央拱高偏低。"
            if params.get("head_basis") == 1 and params.get("颅弧", 0) < .8:
                changes["skull_arc"] = .8
                reason += "先试 --skull-arc 0.8 增大颅弧，保留脸长和颅顶高度。"
            else:
                reason += "先检查颅宽与面宽支撑是否过大，再复核降顶幅度。"
                keys.append("face_width_support")
        else:
            reason = "中央拱高偏高，请先复核颅宽是否过窄和颅顶抬高量是否过大。"
        if blank:
            reason += "裸坯保留此造型，加五官后的 head 形检会按同一范围复核。"
        advice.append(dict(check_name="颅顶中央", reason=reason, related_parameters=keys, **arch))
    if blank:
        failed = readings["failed"]
        if any(name.startswith(("front_", "side_", "oblique_", "silhouette_")) for name in failed):
            advice.append(dict(check_name="下颊与颏侧", reason="先检查过渡权重，再逐项减小下颌、颏宽或收束改量。",
                               related_parameters=["contour_blend", "jaw_width_factor", "chin_width_offset",
                                                   "lower_cheek_taper"]))
            if params.get("contour_blend", 0) < 1:
                changes["contour_blend"] = 1
        if "chin" in failed:
            advice.append(dict(check_name="颏底", reason="核对下巴宽度和颏底切线，减少叠加的纵向压缩。",
                               related_parameters=["lower_face_height", "chin_length_offset", "chin_width_offset",
                                                   "chin_arc"]))
        if "jaw" in failed:
            advice.append(dict(check_name="侧颌", reason="检查侧颌缺测及切线跳变，逐项复核颌角和下颊宽度。",
                               related_parameters=["jaw_offset", "lower_cheek_widening", "jaw_width_factor"]))
        if "vault_outline" in failed:
            advice.append(dict(check_name="后枕", reason="后枕轮廓缺测，检查耳后至颅顶的轮廓覆盖并减小降顶幅度。",
                               related_parameters=["model_crown", "forehead_height", "head_depth"]))
    else:
        # These are controls to inspect, not inferred causes or an automatic
        # change of style. List only the failing groups present in the report.
        failed = {k for k, row in readings.items() if not row["通过"]}
        for names, keys, reason in (
            (("枕骨过渡",), ["model_crown", "forehead_height", "crown_follow", "head_depth"],
             "复核后枕弧线，先减少降顶或后脑深度的改量。"),
            (("左颞侧", "右颞侧"), ["temple_arc", "skull_width", "cheekbone_widening"],
             "对照左右颞侧的弦凹与颧弓到颅顶的过渡。"),
            (("颏唇交界", "颏尖体量", "下颊两侧"), ["chin_support", "chin_length", "lower_face_height"],
             "核对下唇、颏唇交界与颏尖，先减少下脸压缩和额外的颏部支撑。"),
            (("鼻尖", "鼻梁"), ["nose_height", "nose_width", "nose_position"],
             "按超差方向复核鼻尖前突、鼻梁强度及鼻位。"),
            (("上睑沟", "下睑沟"), ["eye_height", "eye_width", "eye_tip"],
             "复核眼睑落点与眼尾改量，并对照眼窝和眼睑的笔压。"),
            (("唇缝", "下唇"), ["mouth_height", "mouth_corner", "mouth_width"],
             "复核唇线高度与嘴角改量，并对照唇缝和下唇的笔压。"),
        ):
            labels = [k for k in names if k in failed]
            if labels:
                advice.append(dict(check_name="、".join(labels), reason=reason, related_parameters=keys))
    if not advice:
        return {}
    result = dict(head_guidance=advice)
    if changes:
        result["generation_retry_argv"] = _regenerate(shape, changes, blank, style, live, argv)
        if not blank and not argv:
            result["generation_retry_scope"] = "保留头坯参数，按原五官开关和耳型复查。自定义笔与局部调节需另行重放。"
    return result
