"""Welded lips, oral cavity and independent dental arches and tongue, in mm, -Y front."""

import numpy as np

from character_eye import cut, front, zipper
from morpheion_core.core import check
from morpheion_core.routes import number


LIMITS = {
    "x": (0., -5, 5), "z": (93.5, 77, 111), "width": (38., 24, 48), "corner": (0., -2, 2),
    "gap": (10., 5, 12), "smile": (3.2, 1, 4), "lift": (2., .5, 2.5),
}
KEYS = ("Smile", "Mouth_Open", "Mouth_Corner_L", "Mouth_Corner_R")
COUNT = 96
REST_GAP = .6


def _strips(rows):
    """Walk successive CCW rings, starting at the front perimeter."""
    start, end = rows[:-1], rows[1:]
    return np.stack((start, np.roll(start, -1, 1), np.roll(end, -1, 1), end), axis=2)


def _solid(name, color, x, y, z, lower):
    """Close a sweep along X, using a pair of triangle fans for its rounded ends."""
    points = np.stack(np.broadcast_arrays(x, y, z), axis=-1)
    rings = np.arange(points.size // 3).reshape(points.shape[:2])
    faces = _strips(rings).reshape(-1, 4).tolist()
    points = np.vstack((points.reshape(-1, 3), points[[0, -1]].mean(axis=1)))
    for ring, pole in ((rings[0, ::-1], len(points)-2), (rings[-1], len(points)-1)):
        faces.extend([[int(a), int(b), pole] for a, b in zip(ring, np.roll(ring, -1))])
    shapes = {}
    if lower:
        shapes["Mouth_Open"] = points + [0., 0., -lower]
    return dict(name=name, v=points, f=faces, color=color, shapes=shapes)


def _enamel(part, u, z):
    """Darken the receding molars and blend the roots into the gingiva."""
    # One shade per face along the sweep. The two end caps are recessed.
    lateral = np.clip((abs((u[1:]+u[:-1])*.5)-.49)/.5, 0., 1.)
    height = (z[1:]+z[:-1])*.5
    gum = np.clip((abs((height+np.roll(height, -1, 1))*.5)-3.45)/1.75, 0., 1.)
    tone = np.rint(8*np.maximum(lateral, gum)).astype(int).ravel().tolist()
    tone.extend([8]*(len(part["f"])-len(tone)))
    part["materials"] = tone
    part["colors"] = np.linspace(part["color"], (.30, .10, .12), 9).tolist()


def _inside(cx, cz, half, axis, opening):
    """Rounded enamel bands with shallow divisions. The jaw and tongue descend separately."""
    u = np.linspace(-1., 1., 49)[:, None]
    a = np.arange(16) * (2*np.pi/16)

    def soft_box(t):
        return np.sign(t) * np.abs(t)**.55

    result = []
    for side, name in ((1, "Teeth_Upper"), (-1, "Teeth_Lower")):
        x = cx + half * (.90 if side > 0 else .85) * u
        relief = .1 * np.cos(np.pi * 8 * u)
        radius = 1. - .2 * u**8
        y = axis(x) + 5.7 + 8.6*u**2 + radius * (.96 - relief) * soft_box(np.cos(a))
        height = 2.3 if side > 0 else 1.55
        z = cz + side * (.77 + .5*u**2 + height + (height-relief) * radius * soft_box(np.sin(a)))
        tooth = _solid(name, (.98, .945, .89), x, y, z, 0. if side > 0 else .55*opening)
        _enamel(tooth, u, z-cz)
        result.append(tooth)

    # Keep the tip behind the incisors even with the lower arch fully down.
    u = np.sin(np.linspace(-1.48, 1.48, 23)[:, None])
    radius = np.sqrt(1.-u*u)
    x = cx + .65*half*u
    y = axis(x) + 15.3 + 6.45*radius*np.cos(a)
    z = cz - 3.25 - .42*np.cos(a) + 2.1*radius*np.sin(a)
    result.append(_solid("Tongue", (.84, .37, .43), x, y, z, .31*opening))
    return result


def _rings(cfg, sample, axis):
    """Build the outer lip field and the inward turn in one shared angular chart."""
    cx, cz, half = cfg["x"], cfg["z"], cfg["width"]/2
    angle = np.arange(COUNT) * (2*np.pi/COUNT)
    u, v = np.cos(angle).round(14), np.sin(angle).round(14)
    # A rounded rectangle leaves space above the lifted corners. The outer
    # perimeter stays completely fixed, even if all four shape keys are added.
    r = np.array([0., .4, .9, 1.5, 2.1, 3.1, 4.5, 6., 7.5, 9.])[:, None] / 9
    h = np.array([REST_GAP/2, .8, 1.5, 2.45, 3.6, 5.15, 7.4, 9.9, 12.6, 15.])[:, None]
    x = (half + 9.*r)*u*(1+.30*r*v**2)
    z = v*h*(1+.33*r*u**2)
    upper = slice(COUNT//2, None, -1)
    ceiling = np.interp(x, x[-1, upper], z[-1, upper])
    seam = abs(v) * REST_GAP/2
    fade = np.clip(1 - (abs(z)-seam)/np.maximum(ceiling-seam, 1.e-8), 0., 1.)
    fade[-1] = 0.
    w = np.minimum(1., abs(x)/half)
    corners = w*w*(3.-2.*w) * np.cos(np.clip((abs(x)-half)/9., 0., 1.)*np.pi/2)**2
    bow = (729./16.) * w**2 * (1.-w)**4
    z += (cfg["corner"]*corners - .32*bow)*fade
    x += cx
    z += cz
    # The peaks of the upper lip straddle the philtrum, the lower pad is
    # broadest at its middle. The seam turns behind the pads, into the head.
    relief = np.array([0., .65, 1.35, 1.82, 1.58, 1.02, .44, .18, .05, 0.])[:, None]
    volume = np.where(v > 0, .83+.21*bow, .96)
    face = sample(x, z)
    # The physical width of an angular interval collapses at the two
    # commissures. Vanish to second order there so the rounded pads do not
    # leave a crease *outside* the lip even on a denser parent mesh.
    taper = np.clip((1.-w)*1.7,0.,1.)
    pad = relief * volume * abs(v)**1.25 * (taper**2*(3.-2.*taper))
    y = face + (axis(x)-face)*(1-r)**2.3 - pad
    y[0] = axis(x[0])
    lips = np.stack((x, y, z), axis=2)
    lift = corners*fade
    drop = (.5*v - .24*v*v) * fade
    spread = (1-r)*u

    # The back of the cavity closes with a small rounded pole. All depth
    # stations and the three independent solids share the same facial curve.
    depth = np.array([.46, .94, 1.65, 2.72, 4.2, 6., 9., 12.5, 16., 20., 23., 25., 26., 26.5])[:, None]
    radius = np.r_[half+np.array([-.1, -.23, -.18, .3, 1., 2.2, 3., 3., 2.4, .9, -2.]),
                   half*np.array([.75, .45, .21])][:, None]
    height = np.array([.23, .23, 1.25, 3.75, 7.85, 9.5, 10., 10.4, 10., 9., 7.6, 5.2, 2.7, 1.3])[:, None]
    # The floor turns more gradually than the roof. A symmetric throat
    # would reach the outside of the chin during a wide, lifted smile.
    floor = height.copy()
    floor[2:8, 0] = [.94, 2.08, 3.9, 5.9, 7.8, 9.]
    height = np.where(v < 0., floor, height)
    weight = np.clip(1-depth/2.72, 0., 1.)
    wall_x = cx + radius*u
    wall_z = cz + height*v + weight*(z[0]-cz-seam*np.sign(v))
    # An offset narrow return hides the enamel through a resting smile
    # without welding the upper and lower lips together.
    wall_z[:3] -= np.array([.08, .57, .28])[:, None] * v**2
    wall = np.stack((wall_x, axis(wall_x)+depth, wall_z), axis=2)
    surface = np.vstack((lips[::-1], wall))
    points = np.vstack((surface.reshape(-1, 3), [cx, axis(cx)+26.7, cz]))

    def field(outer, inside):
        return np.r_[np.vstack((outer[::-1], inside)).ravel(), 0.]

    lift = field(lift, weight*lift[0])
    spread = field(spread, weight*u)
    opening = cfg["gap"]-REST_GAP
    # The descending pad follows the chin in depth. The inward turn shares
    # its displacement, then returns to the fixed wall before the teeth.
    settle = np.zeros_like(x)
    lower = v < 0.
    dz = drop[:, lower] * opening
    shift = sample(x[:, lower], z[:, lower]+dz) - face[:, lower]
    settle[:, lower] = np.clip(shift, -.85, 1.15) - .042*pad[:, lower]*dz
    # The commissures pivot without dragging the inward turn sideways.
    settle *= v**2
    settle[-1] = 0.
    settle = field(settle, weight*settle[0])
    drop = field(drop, drop[0]*np.clip((26.7-depth)/6, 0., 1.))
    shapes = {}
    for name, dz in zip(KEYS, (lift*cfg["smile"], drop*opening,
                               lift*cfg["lift"]*(points[:, 0] > cx),
                               lift*cfg["lift"]*(points[:, 0] < cx))):
        key = points.copy()
        key[:, 2] += dz
        if name == "Mouth_Open":
            key[:, 1] += settle
        if name == "Smile":
            key[:, 0] += .23*cfg["smile"]*spread
            key[:, 1] += axis(key[:, 0])-axis(points[:, 0])
        shapes[name] = key
    return points, shapes, len(lips)-1


def build(skin, options):
    """Replace one front disk in place. The caller compacts all unused skin vertices once."""
    check(type(options) is dict and options.keys() <= LIMITS.keys(), "未知口部参数")
    cfg = {k: number(options.get(k, d), lo, hi, "mouth."+k) for k, (d, lo, hi) in LIMITS.items()}
    cx, cz, half = cfg["x"], cfg["z"], cfg["width"]/2
    center, radii = (cx, cz), (half+11., 17.)
    sample = front(skin, center, radii)
    line = np.linspace(cx-half-12, cx+half+12, 73)
    depth = sample(line, cz)

    def axis(x):
        return np.interp(x, line, depth)

    points, shapes, seam = _rings(cfg, sample, axis)
    parts = _inside(cx, cz, half, axis, cfg["gap"]-REST_GAP)
    start = len(skin["v"])
    vertices = np.vstack((skin["v"], points))
    pole = len(vertices)-1
    rows = np.arange(start, pole).reshape(-1, COUNT)
    # Stay on the front of the jaw even for a wide, off-centre mouth.
    # An unsuitable location must leave the caller's skin untouched.
    patch = dict(v=skin["v"], f=skin["f"])
    border = cut(patch, center, radii, power=3, y_limit=-54)
    skin["f"] = patch["f"] + zipper(vertices, border, rows[0])
    colors = skin.setdefault("face_colors", {})
    tint = np.array([.83, .33, .40])
    painted = skin.get("style")=="portrait"
    if painted:
        tint = np.array([.775,.209,.268])
    face = np.asarray(skin["color"])
    for i, strip in enumerate(_strips(rows)):
        faces = strip.tolist()
        skin["f"].extend(faces)
        if i >= seam-4:
            if i < seam and painted:
                mix = (.24,.58,.74,.86)[i-seam+4]
                for f in faces:
                    weight = mix*(1. if vertices[f,2].mean()>cz else .76)
                    colors[tuple(sorted(f))] = tuple(face+(tint-face)*weight)
                continue
            if i < seam:
                mix = (.06, .19, .35, .54)[i-seam+4]
                color = tuple((face*(1.-mix)+tint*mix).tolist())
            else:
                color = (.31, .085, .12) if i == seam else (.19, .045, .071)
            colors.update((tuple(sorted(f)), color) for f in faces)
    for a, b in zip(rows[-1], np.roll(rows[-1], -1)):
        f = [int(a), int(b), pole]
        skin["f"].append(f)
        colors[tuple(sorted(f))] = (.19, .045, .071)
    for name, old in skin.setdefault("shapes", {}).items():
        skin["shapes"][name] = np.vstack((old, points))
    for name, key in shapes.items():
        skin["shapes"][name] = np.vstack((skin["v"], key))
    skin["v"] = vertices
    return parts, dict(seam_ids=rows[seam].tolist(), parameters=cfg, keys=list(KEYS),
                       lip_loop_vertices=COUNT, lip_loops=seam+1,
                       cavity_loops=len(rows)-seam-1, rest_gap_mm=REST_GAP,
                       attachments=[p["name"] for p in parts])
