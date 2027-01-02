"""Explicit front/profile observations, without reading images or characters.

The result has the fields consumed by character_image.locate and
character_preview.compare.  Coordinates are pixel centres in original-ROI
columns [0, width-1] and rows [0, height-1]: every frame size must equal its
meta["source_size"], and a smaller analysis_size is metadata only (no
rescaling).  Box and mouth widths use inclusive pixel endpoints, matching
character_image._ink.  Crown-to-chin spans need at least 30 pixels.  Only
chin_z is exposed as a raw/target head dimension; front widths and skull
depth are listed in excluded rather than measured from the silhouette.
"""

from morpheion_core.core import check
from morpheion_core.routes import number

FORMAT = "morpheion/observations/1"
EXCLUDED = ("skull_width", "face_width", "jaw_width", "chin_width", "skull_depth")
CHIN_Z_ALLOWANCE = 14.0
MAX_SIDE_PX = 25_000_000
NOSE_REJECT_PX = 20.0
NOSE_REJECT_FRACTION = 0.05


def _fields(value, required, optional, name):
    check(isinstance(value, dict), name + " 需要 JSON 对象")
    check(all(isinstance(key, str) for key in value), name + " 的键名需要字符串")
    keys = set(value)
    unknown = keys - required - optional
    check(not unknown, name + " 含未知键: " + ", ".join(sorted(unknown)))
    missing = required - keys
    check(not missing, name + " 缺少必需键: " + ", ".join(sorted(missing)))


def _size(value, name, strict):
    check(
        isinstance(value, list if strict else (list, tuple))
        and len(value) == 2
        and all(type(side) is int and 1 <= side <= MAX_SIDE_PX for side in value),
        name + " 需要 1–25000000 的两个整数",
    )
    return [value[0], value[1]]


def _pixels(value, name):
    return _size(value, name, True)


def _meta_size(meta, name):
    check(isinstance(meta, dict), name + " 需要字典")
    source = _size(meta.get("source_size"), name + " source_size", False)
    if "analysis_size" in meta:
        analysis = _size(meta["analysis_size"], name + " analysis_size", False)
        check(all(analysis[i] <= source[i] for i in (0, 1)),
              name + " analysis_size 不能大于 source_size")
    return source


def _pixel(value, limit, name):
    return number(value, 0, limit - 1, name)


def _box(value, size, name):
    check(isinstance(value, list) and len(value) == 4, name + " 需要 [x0, y0, x1, y1]")
    x0 = _pixel(value[0], size[0], name + "[0]")
    y0 = _pixel(value[1], size[1], name + "[1]")
    x1 = _pixel(value[2], size[0], name + "[2]")
    y1 = _pixel(value[3], size[1], name + "[3]")
    check(x0 < x1 and y0 < y1, name + " 需要 x0 < x1 且 y0 < y1")
    return x0, y0, x1, y1


def _eyes(value, size, center_x):
    check(isinstance(value, list) and len(value) == 2, "front.eyes 需要两个眼框")
    left = _box(value[0], size, "front.eyes[0]")
    right = _box(value[1], size, "front.eyes[1]")
    check(left[2] < right[0], "front.eyes 两眼框不能交叠")
    left_x = (left[0] + left[2]) / 2.0
    right_x = (right[0] + right[2]) / 2.0
    check(left_x < center_x < right_x, "front.eyes 需分列 front.center_x 两侧")
    return left, right


def _mouth(value, size):
    check(isinstance(value, list) and len(value) == 3, "front.mouth 需要 [左界, 行, 右界]")
    x0 = _pixel(value[0], size[0], "front.mouth[0]")
    y = _pixel(value[1], size[1], "front.mouth[1]")
    x1 = _pixel(value[2], size[0], "front.mouth[2]")
    check(x0 < x1, "front.mouth 需要左界 < 右界")
    return x0, y, x1


def _point(value, size, name):
    check(isinstance(value, list) and len(value) == 2, name + " 需要 [x, y]")
    x = _pixel(value[0], size[0], name + "[0]")
    y = _pixel(value[1], size[1], name + "[1]")
    return x, y


def observe_explicit(data, front_meta, side_meta, base, reference_mm=None):
    """Adapt one strict explicit-observation JSON object to observe's dict.

    ``front`` requires size_px, center_x, crown_y and chin_y; eyes, mouth and
    nose_y are optional.  At least one front feature or a side profile is
    required.  Eye boxes must not overlap and their centres must lie on
    opposite sides of front.center_x.  ``side`` and ``side_meta`` must both be
    absent or both present; side requires size_px, crown_y, chin_y, facing,
    nose and lip, with iris optional.  Missing features use the usual observe
    review codes (eyes_unobserved, mouth_unobserved, depth_unobserved).

    Calibration uses reference_mm (the --head-mm range 100–350 mm) or
    base crown_z - chin_z.  Side rows map to front rows through the two
    crown/chin spans for profile.front_y.  A front nose_y stays in
    features_px["nose_y"]; when a side row is also given, the projected row
    stays in profile["front_y"], any difference adds nose_y_mismatch, and a
    difference over max(20 px, 5% of the front crown/chin span) is rejected.
    With no front nose_y, the side row supplies features_px["nose_y"].
    Facing must put the lip (and iris, when present) behind the nose
    horizontally.
    """
    _fields(data, {"format", "front"}, {"side"}, "观测")
    check(data["format"] == FORMAT, "format 需要 " + FORMAT)

    check(isinstance(base, dict), "base 需要字典")
    check("crown_z" in base and "chin_z" in base, "base 缺少 crown_z 或 chin_z")
    crown_z = number(base["crown_z"], -1e15, 1e15, "base.crown_z")
    base_chin_z = number(base["chin_z"], -1e15, 1e15, "base.chin_z")
    check(crown_z > base_chin_z, "base 需要 crown_z > chin_z")
    if reference_mm is None:
        height = crown_z - base_chin_z
    else:
        height = number(reference_mm, 100, 350, "reference_mm")

    front = data["front"]
    _fields(front, {"size_px", "center_x", "crown_y", "chin_y"},
            {"eyes", "mouth", "nose_y"}, "front")
    front_size = _pixels(front["size_px"], "front.size_px")
    check(front_size == _meta_size(front_meta, "front_meta"),
          "front.size_px 需要与 front_meta.source_size 一致")
    center_x = _pixel(front["center_x"], front_size[0], "front.center_x")
    crown_y = _pixel(front["crown_y"], front_size[1], "front.crown_y")
    chin_y = _pixel(front["chin_y"], front_size[1], "front.chin_y")
    check(chin_y - crown_y >= 30.0, "front 颅顶至颏底至少需要 30 像素")

    features = {}
    if "eyes" in front:
        left, right = _eyes(front["eyes"], front_size, center_x)
        check(
            crown_y < left[1] < left[3] < chin_y and crown_y < right[1] < right[3] < chin_y,
            "front.eyes 需要落在 crown_y 与 chin_y 之间",
        )
        features.update(
            eye_center=(left[1] + left[3] + right[1] + right[3]) / 4.0,
            eye_x=((right[0] + right[2]) - (left[0] + left[2])) / 4.0,
            eye_width=((left[2] - left[0] + 1.0) + (right[2] - right[0] + 1.0)) / 2.0,
            eye_height=((left[3] - left[1] + 1.0) + (right[3] - right[1] + 1.0)) / 2.0,
            eye_tip=0.0,
        )
    if "mouth" in front:
        x0, y, x1 = _mouth(front["mouth"], front_size)
        check(crown_y < y < chin_y, "front.mouth 需要落在 crown_y 与 chin_y 之间")
        features.update(
            mouth_center=y,
            mouth_width=x1 - x0 + 1.0,
            mouth_x=(x0 + x1) / 2.0,
            corner=0.0,
        )
    nose_front = None
    if "nose_y" in front:
        nose_front = _pixel(front["nose_y"], front_size[1], "front.nose_y")
        check(crown_y < nose_front < chin_y, "front.nose_y 需要落在 crown_y 与 chin_y 之间")

    has_side = "side" in data
    check(has_side == (side_meta is not None), "side 与 side_meta 需要同时提供或同时省略")
    check(
        has_side or "eyes" in front or "mouth" in front or "nose_y" in front,
        "至少需要一个正面五官观测或侧面观测",
    )

    profile = None
    side_out = None
    side_front_y = None
    if has_side:
        side = data["side"]
        _fields(side, {"size_px", "crown_y", "chin_y", "facing", "nose", "lip"},
                {"iris"}, "side")
        side_size = _pixels(side["size_px"], "side.size_px")
        check(side_size == _meta_size(side_meta, "side_meta"),
              "side.size_px 需要与 side_meta.source_size 一致")
        side_crown_y = _pixel(side["crown_y"], side_size[1], "side.crown_y")
        side_chin_y = _pixel(side["chin_y"], side_size[1], "side.chin_y")
        check(side_chin_y - side_crown_y >= 30.0, "side 颅顶至颏底至少需要 30 像素")
        facing = side["facing"]
        check(isinstance(facing, str) and facing in ("left", "right"),
              "side.facing 需要 left 或 right")
        nose = _point(side["nose"], side_size, "side.nose")
        lip = _point(side["lip"], side_size, "side.lip")
        check(
            side_crown_y < nose[1] < side_chin_y and side_crown_y < lip[1] < side_chin_y,
            "side 鼻唇需要落在 crown_y 与 chin_y 之间",
        )
        sign = 1.0 if facing == "left" else -1.0
        lip_delta = (lip[0] - nose[0]) * sign
        check(lip_delta > 0.0, "side 朝向与鼻唇前后次序不一致")
        iris = None
        if "iris" in side:
            iris = _point(side["iris"], side_size, "side.iris")
            check(side_crown_y < iris[1] < side_chin_y,
                  "side.iris 需要落在 crown_y 与 chin_y 之间")
            iris_delta = (iris[0] - nose[0]) * sign
            check(iris_delta > 0.0, "side 朝向与虹膜前后次序不一致")
        else:
            iris_delta = None
        side_unit = height / (side_chin_y - side_crown_y)
        side_front_y = crown_y + (nose[1] - side_crown_y) * (chin_y - crown_y) / (
            side_chin_y - side_crown_y
        )
        profile = dict(
            direction=facing,
            nose_px=[nose[0], nose[1]],
            nose_to_lip_mm=round(lip_delta * side_unit, 4),
            front_y=side_front_y,
        )
        if iris is not None:
            profile.update(
                iris_px=[iris[0], iris[1]],
                nose_to_iris_mm=round(iris_delta * side_unit, 4),
            )
        side_out = dict(side_meta)
        side_out["mm_per_pixel"] = side_unit

    nose_mismatch = False
    if side_front_y is not None:
        if nose_front is not None:
            difference = abs(nose_front - side_front_y)
            check(
                difference <= max(NOSE_REJECT_PX, NOSE_REJECT_FRACTION * (chin_y - crown_y)),
                f"正面 nose_y 与侧面投影差异过大: {nose_front:.3f} 与 {side_front_y:.3f}",
            )
            nose_mismatch = difference > 1e-6
            features["nose_y"] = nose_front
        else:
            features["nose_y"] = side_front_y
    elif nose_front is not None:
        features["nose_y"] = nose_front

    review = []
    if "eye_center" not in features:
        review.append("eyes_unobserved")
    if "mouth_center" not in features:
        review.append("mouth_unobserved")
    if not has_side:
        review.append("depth_unobserved")
    if nose_mismatch:
        review.append("nose_y_mismatch")

    unit = height / (chin_y - crown_y)
    raw = {"chin_z": crown_z - height}
    target = round(
        min(base_chin_z + CHIN_Z_ALLOWANCE, max(base_chin_z - CHIN_Z_ALLOWANCE, raw["chin_z"])),
        5,
    )
    limited = []
    if abs(target - raw["chin_z"]) > 0.01:
        limited.append("chin_z")
        review.append("outline_limited")

    return dict(
        front=dict(front_meta),
        side=side_out,
        method="explicit",
        profile=profile,
        center_x=center_x,
        top_y=crown_y,
        chin_y=chin_y,
        mm_per_pixel=unit,
        raw_mm=raw,
        targets={"chin_z": target},
        excluded=list(EXCLUDED),
        limited=limited,
        features_px=features,
        review=review,
    )
