"""Millimetre offsets on the front of the studio portrait blank (Z up, -Y forward)."""
import numpy as np

from .core import check, smootherstep
from .routes import number


LIMITS = {
    "lower_face_height": 12, "chin_length": 5, "chin_width": 10, "chin_roundness": 3,
    "chin_support": 1, "jaw_width": 12, "mouth_height": 4, "nose_height": 7,
}


def validate(options):
    check(type(options) is dict and options.keys() <= LIMITS.keys(), "未知头面比例项")
    for key, amount in options.items():
        number(amount, -LIMITS[key], LIMITS[key], key)
    lower, chin = (options.get(k, 0) for k in ("lower_face_height", "chin_length"))
    check(abs(lower + chin) <= 13, "颏底累计高差超过 13 mm，请减小下脸或下巴改量")
    return options


def blank_lift(z, params):
    """Generated front centreline displacement in mm below the fixed brow datum."""
    below = np.maximum(164 - z, 0.)
    return (below * (1 - params.get("face_height_scale", 1))
            - params.get("midface_height", 0) * smootherstep(below / 48)
            - params.get("lower_face_height", 0) * smootherstep((below - 48) / 56))


def lift(z, profile):
    """Anchor the orbital rim. Move the nose base less than the lips, the chin at full weight."""
    return (-profile.get("lower_face_height", 0) * smootherstep((137 - z) / 75)
            - profile.get("chin_length", 0) * smootherstep((91 - z) / 26))


def shifts(profile):
    chin = float(lift(69, profile))
    mouth = float(lift(94, profile)) + profile.get("mouth_height", 0)
    nose = float(lift(114, profile))
    check(mouth - chin > -12 and nose - mouth > -9, "唇颏或鼻唇间距过窄，请减少纵向压缩")
    return {"下巴": chin, "口周": mouth, "唇缝": mouth, "上唇": mouth, "下唇": mouth,
            "鼻翼": nose, "鼻尖": nose, "鼻梁": 0.}


def deform(mesh, profile):
    """Change the blank before drawing relief. Fade out before the nape, ear roots and neck."""
    validate(profile)
    offsets = shifts(profile)
    info = mesh["函数网格"]
    check(info["类型"] == "球面", "比例控制需要肖像头坯")
    p = mesh["v"]
    x, y, z = p.T
    # The folded under-chin and neck overlap in Z. Material rows disambiguate them.
    u, v = info["格数"]
    band = smootherstep(((np.arange(len(p)) // u + 1) / v - .223) / .109)
    face = smootherstep((-y - 27) / 38) * band
    side = smootherstep((-y - 24) / 36) * band
    chin = smootherstep((89 - z) / 20)
    q = p.copy()
    q[:, 2] += face * (lift(z, profile) - profile.get("chin_roundness", 0) * chin
                       * smootherstep(abs(x) / 22) * smootherstep((49 - abs(x)) / 23))
    # Broad, shallow support between the chin pad and lower lip, not a second chin tip.
    support = 76.5 + .55 * offsets["下巴"] + .45 * offsets["下唇"]
    strength = min(1., abs(profile.get("lower_face_height", 0)) / 6 + abs(profile.get("chin_length", 0)) / 4
                   + abs(profile.get("chin_roundness", 0)) / 3)
    if strength:
        # A broad chin already supports the lower lip. Measure transverse relief on the
        # unedited surface, independently of generator, point count and camera.
        from .projection import rays
        depth = rays(p, mesh["f"], "-Y", np.array([[-16., 76.], [0., 76.], [16., 76.]]))
        check(np.all(depth > 45), "无法在颏部定位横截线，请检查头坯")
        strength *= smootherstep((depth[1] - .5 * (depth[0] + depth[2]) - 2.8) / 2.8)
    pad = np.exp(-(x / 29)**2 - ((q[:, 2] - support) / 8.4)**2)
    flank = np.exp(-((abs(x) - 19) / 15)**2 - ((q[:, 2] - support - 4.7) / 8.3)**2)
    spread = pad + .8 * flank * smootherstep(abs(x) / 16)
    params = mesh.get("head_parameters", {})
    blend = number(params.get("contour_blend", 0), 0, 1, "contour_blend")
    correction = (.72 * strength + profile.get("chin_support", 0)) * spread
    if strength and blend:
        # The new blank already carries the flanks. Keep automatic support
        # near the centre and follow the actual height of the chin tip.
        centre = 69 + blank_lift(69, params) + offsets["下巴"]
        tip = np.exp(-(x / 9)**2 - ((q[:, 2] - centre) / 9.5)**2)
        narrow = .78 * pad * np.exp(-(x / 8)**2) + .5 * tip
        correction += .72 * strength * blend * (narrow - spread)
    q[:, 1] -= face * correction
    # Width controls are total left-to-right changes, with no seam at X=0.
    q[:, 0] += .5 * np.tanh(x / 16) * (
        profile.get("chin_width", 0) * face * chin
        + profile.get("jaw_width", 0) * side * smootherstep((126 - z) / 31) * (1 - chin))
    return q
