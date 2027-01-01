"""Millimetre offsets on the front of the studio portrait blank (Z up, -Y forward)."""
import numpy as np

from .core import check, smootherstep
from .routes import number


LIMITS = {
    "lower_face_height": 12, "chin_length": 5, "chin_width": 10, "chin_roundness": 3,
    "chin_support": 1, "jaw_width": 12, "mouth_height": 4, "nose_height": 7,
    "eye_height": 4, "nose_position": 4,
}


def validate(options):
    check(type(options) is dict and options.keys() <= LIMITS.keys(), "未知头面比例项")
    for key, amount in options.items():
        number(amount, -LIMITS[key], LIMITS[key], key)
    lower, chin = (options.get(k, 0) for k in ("lower_face_height", "chin_length"))
    check(abs(lower + chin) <= 13, "颏底累计高差超过 13 mm，请减小下脸或下巴改量")
    return options


def blank_lift(z, params):
    """Front displacement in mm. Below .90 the additional scale pivots at Z=104."""
    below = np.maximum(164 - z, 0.)
    scale = params.get("face_height_scale", 1)
    return (below * (1 - scale) - 60 * max(0., .9-scale)
            - params.get("midface_height", 0) * smootherstep(below / 48)
            - params.get("lower_face_height", 0) * smootherstep((below - 48) / 56))


def compact_face(params):
    return (params is not None and "head_basis" in params
            and number(params.get("face_height_scale", 1), .68, 1.1, "face_height_scale") < .9)


def station(z, params):
    """World height of a secondary sculpt station on a compact generated face."""
    if compact_face(params):
        return float(z + blank_lift(z, params))
    return z


def falloff(z, low, high, params):
    a, b = station(low, params), station(high, params)
    check(b > a, "头坯纵向落点顺序异常")
    return smootherstep((b - z) / (b - a))


def lift(z, profile, params=None):
    """Anchor the orbital rim. Move the nose base less than the lips, the chin at full weight."""
    return (-profile.get("lower_face_height", 0) * falloff(z, 62, 137, params)
            - profile.get("chin_length", 0) * falloff(z, 65, 91, params))


def shifts(profile, params=None):
    chin_z = station(69, params)
    mouth_z = station(94, params)
    # The compact brush group and inspection line are registered at the tip.
    nose_z = station(116, params) if compact_face(params) else 114
    chin = float(lift(chin_z, profile, params))
    mouth = float(lift(mouth_z, profile, params)) + profile.get("mouth_height", 0)
    bridge = profile.get("nose_position", 0.)
    nose = float(lift(nose_z, profile, params)) + bridge
    eye = profile.get("eye_height", 0.)
    # The original 25 and 20 mm spacings allowed contractions of 12 and
    # 9 mm. Keep both those caps and the remaining physical clearance.
    if params and "head_basis" in params:
        # Legacy brush deltas above may be expressed relative to the
        # neutral head, but clearance is always measured on the actual face.
        chin_z, mouth_z, nose_z = (z + blank_lift(z, params) for z in (69, 94, 116))
    check(mouth - chin > max(-12, 13 - (mouth_z - chin_z))
          and nose - mouth > max(-9, 11 - (nose_z - mouth_z)),
          "唇颏或鼻唇间距过窄，请减少纵向压缩")
    return {"下巴": chin, "口周": mouth, "唇缝": mouth, "上唇": mouth, "下唇": mouth,
            "鼻翼": nose, "鼻尖": nose, "鼻梁": bridge,
            "上睑": eye, "下睑": eye, "眼窝": eye, "眼球面": eye}


def deform(mesh, profile):
    """Change the blank before drawing relief. Fade out before the nape, ear roots and neck."""
    validate(profile)
    params = mesh.get("head_parameters", {})
    offsets = shifts(profile, params)
    info = mesh["函数网格"]
    check(info["类型"] == "球面", "比例控制需要肖像头坯")
    p = mesh["v"]
    x, y, z = p.T
    # The folded under-chin and neck overlap in Z. Material rows disambiguate them.
    u, v = info["格数"]
    band = smootherstep(((np.arange(len(p)) // u + 1) / v - .223) / .109)
    face = smootherstep((-y - 27) / 38) * band
    side = smootherstep((-y - 24) / 36) * band
    chin = falloff(z, 69, 89, params)
    q = p.copy()
    q[:, 2] += face * (lift(z, profile, params) - profile.get("chin_roundness", 0) * chin
                       * smootherstep(abs(x) / 22) * smootherstep((49 - abs(x)) / 23))
    # Broad, shallow support between the chin pad and lower lip, not a second chin tip.
    span = (station(94, params) - station(69, params)) / 25
    support = station(76.5, params) + .55 * offsets["下巴"] + .45 * offsets["下唇"]
    strength = min(1., abs(profile.get("lower_face_height", 0)) / 6 + abs(profile.get("chin_length", 0)) / 4
                   + abs(profile.get("chin_roundness", 0)) / 3)
    if strength:
        # A broad chin already supports the lower lip. Measure transverse relief on the
        # unedited surface, independently of generator, point count and camera.
        from .projection import rays
        level = station(76, params)
        depth = rays(p, mesh["f"], "-Y", np.array([[-16., level], [0., level], [16., level]]))
        check(np.all(depth > 45), "无法在颏部定位横截线，请检查头坯")
        strength *= smootherstep((depth[1] - .5 * (depth[0] + depth[2]) - 2.8) / 2.8)
    pad = np.exp(-(x / 29)**2 - ((q[:, 2] - support) / (8.4 * span))**2)
    flank = np.exp(-((abs(x) - 19) / 15)**2 - ((q[:, 2] - support - 4.7 * span) / (8.3 * span))**2)
    spread = pad + .8 * flank * smootherstep(abs(x) / 16)
    blend = number(params.get("contour_blend", 0), 0, 1, "contour_blend")
    correction = (.72 * strength + profile.get("chin_support", 0)) * spread
    if strength and blend:
        # The new blank already carries the flanks. Keep automatic support
        # near the centre and follow the actual height of the chin tip.
        centre = 69 + blank_lift(69, params) + offsets["下巴"]
        tip = np.exp(-(x / 9)**2 - ((q[:, 2] - centre) / (9.5 * span))**2)
        narrow = .78 * pad * np.exp(-(x / 8)**2) + .5 * tip
        correction += .72 * strength * blend * (narrow - spread)
    q[:, 1] -= face * correction
    # Width controls are total left-to-right changes, with no seam at X=0.
    q[:, 0] += .5 * np.tanh(x / 16) * (
        profile.get("chin_width", 0) * face * chin
        + profile.get("jaw_width", 0) * side * falloff(z, 95, 126, params) * (1 - chin))
    return q
