"""Native eye sockets, continuous lids, ocular globes and brows. Millimetres, -Y front."""

import numpy as np

from character_lids import LID_KEYS, PUPIL_KEYS, envelope, modes
from morpheion_core.core import check
from morpheion_core.projection import bounds, rays
from morpheion_core.routes import number


def front(skin, center, radii):
    """Freeze the local first-hit surface before an opening is cut."""
    p = skin["v"]
    near = (np.abs(p[:, [0, 2]] - center) <= np.asarray(radii) + 6).all(1) & (p[:, 1] < -15)
    tri = []
    for f in skin["f"]:
        if near[f[0]]:
            tri.append(f[:3])
            if len(f) == 4:
                tri.append([f[0], f[2], f[3]])
    tri = np.asarray(tri, int)
    check(len(tri), "五官位置未落在头坯正面")
    boxes = bounds(p, tri)

    def sample(x, z):
        x, z = np.broadcast_arrays(x, z)
        y = -rays(p, tri, "-Y", np.column_stack((x.ravel(), z.ravel())), boxes)
        check(np.isfinite(y).all(), "五官超出正面可见范围，请缩小或向中心移动")
        return y.reshape(x.shape)

    return sample


def cut(skin, center, radii, slope=0., power=2, y_limit=-15):
    """Excise the closed vertex star of a sheared ellipse, retaining original vertex IDs."""
    x, y, z = skin["v"].T
    u = x - center[0]
    v = z - center[1] - slope * u
    inside = (y < y_limit) & ((abs(u) / radii[0])**power + (abs(v) / radii[1])**power < 1.)
    rim, keep = set(), []
    for face in skin["f"]:
        if any(inside[i] for i in face):
            for a, b in zip(face, (*face[1:], face[0])):
                if (b, a) in rim:
                    rim.remove((b, a))
                else:
                    rim.add((a, b))
        else:
            keep.append(face)
    nxt = dict(rim)
    check(rim and len(nxt) == len(rim), "五官选区须有一条简单外环")
    loop = [min(nxt)]
    for _ in range(len(nxt) - 1):
        loop.append(nxt[loop[-1]])
    check(len(set(loop)) == len(rim) and nxt[loop[-1]] == loop[0], "五官选区跨越多个表面")
    skin["f"] = keep
    return loop


def zipper(p, outer_ids, inner_ids):
    """Triangulate a nonconvex annulus in XZ. Both rims are CCW, viewed from -Y."""
    outer, inner = np.asarray(outer_ids), np.asarray(inner_ids)
    m, n = len(outer), len(inner)
    # Anchor at the shortest bridge. Each step advances one edge on one
    # rim. Positive signed area at every step rules out flipped triangles.
    d2 = ((p[outer, None] - p[inner])**2).sum(2)
    a, b = np.unravel_index(d2.argmin(), d2.shape)
    outer, inner = np.roll(outer, -a), np.roll(inner, -b)
    outer, inner = np.r_[outer, outer[0]], np.r_[inner, inner[0]]
    u, v = p[outer, None], p[inner]

    def cost(edge, bridge):
        area = edge[..., 0]*bridge[..., 2] - edge[..., 2]*bridge[..., 0]
        weight = (bridge**2).sum(-1) + ((bridge-edge)**2).sum(-1) + (edge**2).sum(-1)
        return np.where(area > 1.e-7, weight / np.maximum(area, 1.e-7), np.inf)

    advance_outer = cost(np.diff(u, axis=0), v - u[:-1])
    advance_inner = cost(-np.diff(v, axis=0), u - v[1:])
    best = np.full((m+1, n+1), np.inf)
    best[0, 0] = 0.
    up = np.zeros_like(best, bool)
    for s in range(1, m+n+1):
        i = np.arange(max(s-n, 0), min(m, s)+1)
        j = s - i
        ca = best[i-1, j] + advance_outer[i-1, j]
        cb = best[i, j-1] + advance_inner[i, j-1]
        ca[i == 0] = cb[j == 0] = np.inf
        best[i, j] = np.minimum(ca, cb)
        up[i, j] = ca < cb
    check(np.isfinite(best[m, n]), "无法无翻面地连接开孔，请检查五官尺寸和位置")
    faces = []
    while m or n:
        if up[m, n]:
            faces.append([outer[m-1], outer[m], inner[n]])
            m -= 1
        else:
            faces.append([outer[m], inner[n], inner[n-1]])
            n -= 1
    return np.asarray(faces).tolist()


def _angles(n):
    theta = np.arange(n) * (2*np.pi/n)
    return np.cos(theta).round(14), np.sin(theta).round(14)


def _strip(a, b):
    return [[i, j, k, l] for i, j, k, l in
            zip(a, a[1:]+a[:1], b[1:]+b[:1], b)]


def _orbital_field(surface, x0, z0, a, b):
    """Fit a local depth chart. Both lids and globe bend with the temple."""
    x = np.linspace(x0-a-4, x0+a+4, 41)
    z = np.linspace(z0-b-5, z0+b+5, 11)
    y = surface(x, z[:, None])

    def depth(dx, dz):
        # Polynomial in Z, piecewise linear in X. No extrapolation across
        # the nose or over the contour. Add a broad convex corneal arc.
        values = [np.interp(dx+x0, x, row) for row in terms]
        return np.polyval(values, dz) + .003*dx*dx + .004*dz*dz - .8

    terms = np.polyfit(z-z0, y, 3)
    return depth


def _socket(center, extent, orb, slope, side, field, sample, roundness, lash, adjust, closed):
    """A single manifold strip: face to eyelid, tarsal return, posterior wall."""
    x0, z0 = center
    a, b = extent
    rx, rz = orb
    t, s = _angles(64)
    lateral = t*side
    upper = s > 0
    lid = envelope(lateral, s, b, roundness)
    lift, floor, corner, sweep, _ = adjust
    arch = .49*b
    skew = 0.
    rise = 0.

    def smooth(u):
        t = np.clip(u, 0., 1.)
        return t*t*(3.-2.*t)

    if np.any(adjust):
        # The rounded open rim has a static corner rise which the legacy
        # closed seam does not. Ease only that part into the blink; changing
        # one lid must not reshape the opposite open rim or shift its centre.
        rise = smooth(np.max(abs(adjust)))*lid[0]
        lid += modes(lateral, upper) @ adjust
        # At full closure, meet about a quarter of the way up from the
        # lower rim. The angles at each end still share one corner.
        arch += corner-(.255*lift+.745*floor)
        # Share the odd displacement equally to keep the blink line
        # between the two rims near a swept-up inner corner.
        skew = .5*sweep*(1.5*np.sqrt(3.))
        check(np.all(lid[1:32]-lid[:32:-1] > .024*s[1:32]), "上下睑相交，请增大开口或减小睑缘偏移")
    if closed:
        # A hairline clearance avoids welding opposite vertices. The dark
        # return keeps the sclera occluded at the contact line.
        # 1 - (1 - t²)² vanishes at the centre and is flat at the corners.
        # A quadratic rise alone steepens the seam through the last strips.
        lid = corner+(skew*lateral-arch)*s**2 + .012*s + rise*(1.-s**4)
    rows = []

    def ring(u, v, relief=0., blend=0., arc=0., shift=0.):
        dx = u*t + shift
        # The seam is a function of physical X. Evaluating it at the
        # angle alone would let the wider folds cross near the canthi.
        if closed and arc:
            u = dx/a
            v = v + arch*arc*(u**2-t*t) + skew*arc*side*(u*(1-u*u)-t*(1-t*t))
            v += rise*arc*((1.-t*t)**2-(1.-u*u)**2)
        dz = v + slope*dx
        y = field(dx, dz) + relief
        if blend:
            y += blend*(sample(x0+dx, z0+dz)-y)
        rows.append(np.column_stack([x0+dx, y, z0+dz]))

    # The outer canthus carries the thickest part of the lash. Its full
    # profile is attached to the animated skin, including the turned edge.
    width = .75 + .55*lateral + lash*(.5+.44*lateral)
    # Taper both strokes into the same corner. An additive Z offset on
    # both strokes lifts the lower lash across the seam on near-full blinks.
    ink = np.where(upper, 1.27+.79*lateral, .33+.16*lateral)
    ink += lash*np.where(upper, 1.+.6*lateral, .08)
    edge = lid + ink*s
    # A fixed raised stroke pinches the skin where the projected rim
    # narrows. Below one mm blend towards the depth of the actual seam.
    # Restrict this correction to the ends of the stroke, preserving
    # the central half and the transition onto the cheek. Ease in with
    # edit size so untouched legacy sockets are unchanged.
    breadth = np.hypot(width*t, ink*s)
    fade = (1.-smooth(breadth))*smooth(2.*abs(t)-1.)*min(1., np.max(abs(adjust)))

    def profile(relief, f=0.):
        return relief+fade*(-.48*(1.-f)-relief)

    # Slide the outer samples along the same cut ellipse. Connecting a
    # lowered corner to the old angular samples would shear the last
    # strips through one another when blinking. The remap is monotone
    # because |corner + rise| < b+5.4. The two endpoints use the same X.
    rotation = (corner+rise)*t/(b+5.4)
    shifted = s*np.cos(rotation)+t*np.sin(rotation)
    spread = (a+4.)*(t*np.cos(rotation)-s*np.sin(rotation)-t)
    for f, relief, blend in ((1., 0., 1.), (.73, .1, .76), (.45, .16, .33),
                             (.22, -.4, .08), (0., -.72, 0.)):
        ring(a + width*(1-f) + 4*f, edge*(1-f) + (b+5.4)*shifted*f,
             profile(relief, f), blend, 1-f, spread*f)
    ring(a+.52*width, lid+.56*(edge-lid), profile(-.98), arc=1.)
    ring(a+.13*width, lid+.16*(edge-lid), profile(-.85), arc=1.)
    ring(a, lid, -.48)
    # Tilt the short return when closed to keep the clearance from
    # showing through as a bright thread in a frontal view.
    ring(a, lid+.12*s**2 if closed else lid, .34)
    for f in (.06, .22, .45, .72, 1.):
        ring(a+f*(rx+1.35-a), lid*(1-f)+(rz+1.35)*s*f, .48+1.3*f**.65, arc=1-f)
    ring(rx+1.6, (rz+1.6)*s, 2.7)
    ring(rx+1.6, (rz+1.6)*s, 7.)
    for phi in np.linspace(.14, 1.44, 9):
        ring((rx+1.6)*np.cos(phi), (rz+1.6)*s*np.cos(phi), 7.+23*np.sin(phi))
    if np.any(adjust):
        # X is invariant through a blink. Each projected turn is affine in
        # blink weight, so check both endpoints on every exterior strip.
        quads = np.stack((rows[:7], np.roll(rows[:7], -1, axis=1),
                          np.roll(rows[1:8], -1, axis=1), rows[1:8]), axis=2)[..., [0, 2]]
        edge = np.roll(quads, -1, axis=2)-quads
        nxt = np.roll(edge, -1, axis=2)
        check(np.all(edge[..., 0]*nxt[..., 1] > edge[..., 1]*nxt[..., 0]),
              "睑缘偏移使眼角翻折，请减小睑缘或眼角偏移")
    return np.vstack([*rows, [x0, field(0., 0.)+30., z0]])


_INK = (.105, .076, .134)
_SCLERA = (.985, .973, .991)
_IRIS = [(.105, .097, .208), *map(tuple, np.linspace((.185, .148, .38), (.585, .57, .97), 12)),
         (.76, .833, .997)]


def _globe(label, center, orb, slope, iris, field, blue, red, pupil):
    """One closed globe. Iris, pupil, limbus and glints share its vertices."""
    x0, z0 = center
    rx, rz = orb
    t, s = _angles(72)
    rows, faces, mats = [[x0, field(0., 0.)+2.24, z0]], [], []
    colors = [_SCLERA, _INK, *_IRIS, (1., 1., 1.)]
    tint = blue + red
    if tint:
        azure = [_SCLERA, (.013, .031, .083), (.035, .06, .15),
                 *map(tuple, np.linspace((.027, .057, .134), (.285, .51, .939), 12)),
                 (.38, .68, 1.), (.845, .964, 1.)]
        ruby = [(.97, .916, .9), (.104, .025, .07), (.207, .043, .095),
                *map(tuple, np.linspace((.22, .029, .103), (.94, .081, .217), 8, endpoint=False)),
                *map(tuple, np.linspace((.94, .081, .217), (1., .427, .462), 4)),
                (1., .57, .62), (1., .91, .89)]
        colors = [tuple(c) for c in np.array(colors)*(1-tint)+blue*np.array(azure)+red*np.array(ruby)]
    prev = []

    def ring(dx, dz, ca, color):
        nonlocal prev
        relief = 2.24 + 5.75*(1-ca)**2
        row = np.column_stack([x0+dx, field(dx, dz)+relief, z0+dz])
        start = len(rows)
        rows.extend(row)
        ids = list(range(start, len(rows)))
        if prev:
            faces.extend(_strip(ids, prev))
        else:
            faces.extend([[0, i, j] for i, j in zip(ids, ids[1:]+ids[:1])])
        mats.extend(np.broadcast_to(color, t.shape).tolist())
        prev = ids

    # Boundary parameter in the oblate globe's chart. Preserve a circular
    # pupil by default even on slanted eyes. No coincident corneal caps.
    angle = np.arctan2((s-slope*t)/rz, t/rx)
    dx = rx*np.cos(angle)
    dz = rz*np.sin(angle)+slope*dx
    start = np.arcsin(iris/np.hypot(dx, dz))
    # Curve two small blocks of the iris grid into rounded highlights.
    # The limbus remains circular for every pupil ratio.
    profile = np.array([.2, .31, .4, .45, .5, .55, .6, .65, .7, .75, .8, .85, .90, .94, 1.])
    i, j = np.indices((len(profile), len(t)))
    radius = profile[i]
    theta = j*(2*np.pi/len(t))
    # Palette slots 3..14 run from the upper shadow to the reflected light.
    color = np.rint(8.5 - 2.75*(s+np.roll(s, -1))).astype(int)
    mats_iris = np.broadcast_to(color, i.shape).copy()
    mats_iris[(profile >= .75) & (profile <= .8), :] += (s < -.7).astype(int)
    if tint:
        radius_gain = np.clip((profile[:, None]-.4)/.26, 0., 1.)
        peak = .49-.47*(s+np.roll(s, -1))*.5
        lum = (.52+.48*radius_gain)*peak
        shade = np.rint(3+11*lum)
        # A narrow red reflection runs along the lower part of the iris.
        reflection = (s < -.74) & (profile[:, None] >= .75) & (profile[:, None] <= .84)
        ruby_shade = np.where(reflection, 15, shade)
        mats_iris = np.rint(mats_iris*(1-tint)+blue*shade+red*ruby_shade).astype(int)
    mats_iris[profile <= .40] = 1
    mats_iris[profile > .90] = 2
    pw, ph, glint = pupil
    highlights = ((6, 27, 3), (8, 64+round(5*blue), 2)) if glint is None else ()
    for a, b, size in highlights:
        u, v = (i-a)/size, (j-b)/size
        use = (abs(u)<=1) & (abs(v)<=1)
        radius[use] = profile[a] + .05*size*u[use]*(1-.45*red)*np.sqrt(1-.5*v[use]**2)
        theta[use] = (b+size*v[use]*(1-.53*blue-.43*red)*np.sqrt(1-.5*u[use]**2))*(2*np.pi/len(t))
        mats_iris[use & (u>-1) & (v<1)] = len(colors)-1
    if pw != .4 or ph != .4:
        # Move the actual boundary ring, not the iris pole or limbus.
        # Every ray remains ordered, including a narrow vertical pupil.
        rim = ((np.cos(theta)/pw)**2+(np.sin(theta)/ph)**2)**-.5
        radius = np.where(radius <= .4, radius*(rim/.4), 1.-(1.-radius)*((1.-rim)/.6))
    if glint is not None:
        # Inscribe one catchlight in the pupil. Intersect its disc with
        # eight sectors of the existing rings. Keep positive thickness at
        # both ends, and leave a margin to the elliptical pupil boundary.
        n = len(t)
        step = 2*np.pi/n
        at = round(glint*n/360) % n
        delta = (np.arange(n)-at+n//2) % n-n//2
        use = abs(delta) <= 4
        phi = delta[use]*step
        half = np.sqrt(np.sin(4.1*step)**2-np.sin(phi)**2)
        near, far = np.cos(phi)-half, np.cos(phi)+half
        distance = min(.66*radius[2, at], .95*np.min(radius[2, use]/far))
        radius[0, use] = distance*near
        radius[1, use] = distance*far
        mats_iris[1, (delta >= -4) & (delta < 4)] = len(colors)-1
    for r, ang, colors_i in zip(radius, theta, mats_iris):
        x, z = iris*r*np.cos(ang), iris*r*np.sin(ang)
        ring(x, z, np.sqrt(1-(x/rx)**2-((z-slope*x)/rz)**2), colors_i)
    for f in np.linspace(.125, 1., 8):
        phi = start + f*(np.pi/2-start)
        ring(dx*np.sin(phi), dz*np.sin(phi), np.cos(phi), 0)
    for phi in np.linspace(np.pi/2, np.pi, 13)[1:-1]:
        ring(dx*np.sin(phi), dz*np.sin(phi), np.cos(phi), 0)
    faces.extend([[i, len(rows), j] for i, j in zip(prev, prev[1:]+prev[:1])])
    mats.extend([0]*len(prev))
    rows.append([x0, field(0., 0.)+25.24, z0])
    return dict(name="Eye_"+label, v=np.array(rows), f=faces, shapes={}, color=_SCLERA,
                colors=colors, materials=mats)


def _lashes(label, center, a, side, field, basis, closed, strength, blink, brow):
    """Sweep a single closed lash fan across the animated upper seam."""
    # Additional sections at each tapered point keep the tips sharp
    # without placing a second mesh across the base of the fan.
    knots = np.array([-.2, .08, .17, .232, .276, .282, .46, .61, .72, .79, .80, 1., 1.24])
    spikes = np.array([0., 0., .09, 1.23, 3.45, 0., 0., 0., .87, 3.5, 0., 0., 0.])
    u = np.unique(np.r_[np.linspace(-.95, 1., 79), knots, -.995, -.98, 1.1, 1.17].round(8))
    if side < 0:
        u = u[::-1]
    dy, dz = _angles(10)
    size = .25+.75*strength
    x = a*side*(u - (1-size)*np.maximum(u-1, 0))
    width = np.interp(u, [-.995, -.98, -.95, -.82, -.6, -.2, .25, .66, .88, 1., 1.24],
                      [0., 1.25, 1.85, 3.2, 4., 4.8, 5.5, 5.6, 5.2, 4., 0.])
    height = size*(width + strength*np.interp(u, knots, spikes))
    gain = np.minimum(1., width/3.5)

    # Respect the piecewise linear lower silhouette of the actual brow.
    bx, _, bz = brow["v"].T
    stations, inverse = np.unique(bx, return_inverse=True)
    floor = np.full(len(stations), np.inf)
    np.minimum.at(floor, inverse, bz)
    ceiling = np.interp(x+center[0], stations, floor)-center[1]-.45

    def points(socket, carry):
        arc = socket[7*64:7*64+33]
        arc = arc[np.argsort(arc[:, 0])]
        # Carry the outer wing out along the tangent of the upper arch.
        sample = np.clip(u, -.97, .92)
        z = np.interp(center[0]+a*side*sample, arc[:, 0], arc[:, 2])-center[1]
        z += size*np.interp(u, [-.995, -.98, -.9, .35, .8, .92, 1., 1.24],
                              [-.77, -.51, -.45, -.43, -.15, .25, .8, 2.5])
        room = ceiling-z
        check(np.all(room > .1), "睫毛根部过近眉毛，请提高 brow_z 或降低 eye_tip")
        span = np.minimum(carry*height, room)
        h = z[:, None]+span[:, None]*(.5+.5*dz)
        q = np.broadcast_to(x[:, None], h.shape)
        y = field(q, h) - 1.92 + (.38*dy-.31*dz)*gain[:, None]
        mesh = np.stack([q+center[0], y, h+center[1]], axis=-1)
        return np.vstack([mesh[1:-1].reshape(-1, 3), mesh[[0, -1], 0]])

    v, target = points(basis, 1.), points(closed, .72)
    rings = np.arange(len(v)-2).reshape(-1, len(dy)).tolist()
    faces = []
    for left, right in zip(rings, rings[1:]):
        faces.extend(_strip(left, right))
    for cap, pole in ((rings[0][::-1], len(v)-2), (rings[-1], len(v)-1)):
        faces.extend([[i, j, pole] for i, j in zip(cap, cap[1:]+cap[:1])])
    return dict(name="Lashes_"+label, v=v, f=faces, color=(.078, .046, .108),
                shapes={"Blink_"+label: v+blink*(target-v)})


def _brow(label, center, a, side, tilt, sample):
    """Tapered, rounded brow following the face rather than a flat ribbon."""
    x0, z0 = center
    t = np.linspace(-1., 1., 33)[1:-1, None]
    lateral = side*t
    y, z = _angles(10)
    gain = (1-t*t)**.62 * (1-.46*lateral)
    x = x0+1.02*a*t
    h = z0+tilt*lateral*.5 + 1.9*(1-t*t)*(1+.64*lateral)
    levels = h + 1.12*z*gain
    depth = sample(x, levels) - .61 + .40*y*gain
    rows = np.stack(np.broadcast_arrays(x, depth, levels), -1).reshape(-1, 3).tolist()
    faces = []
    rings = np.arange(len(rows)).reshape(len(x), len(y)).tolist()
    for i, j in zip(rings, rings[1:]):
        faces.extend(_strip(i, j))
    for d, ids in ((-1, rings[0][::-1]), (1, rings[-1])):
        tip = x0+1.02*a*d
        z = z0+tilt*side*d*.5
        faces.extend([[i, j, len(rows)] for i, j in zip(ids, ids[1:]+ids[:1])])
        rows.append([tip, float(sample(tip, z))-.61, z])
    return dict(name="Brow_"+label, v=np.array(rows), f=faces, shapes={}, color=(.22, .147, .245))


MAX_RECESS = 16.


def orbit_offset(vertices,x,z):
    # The largest magnitude of d(offset)/dY is 1.5/48. Even at the
    # upper bound this preserves at least half of the local depth spacing.
    px,py,pz = vertices.T
    def ease(a):
        t = np.clip(a,0.,1.)
        return t*t*(3.-2.*t)
    lateral = (1-np.exp(-(px/(.56*x))**2))*ease((68-abs(px))/29)
    return lateral*np.exp(-((pz-z)/24.)**2)*ease((-py-18)/48)


def pole_depth(skin,eyes):
    """Use exactly the depth field and neutral globe pole used at assembly."""
    x,z = eyes["eye_x"],eyes["eye_z"]
    a,b = eyes["eye_width"]*.5,eyes["eye_height"]*.5
    iris = eyes["iris_radius"]
    slope = eyes["eye_tip"]/(2*a)
    h = max(b+2.9,iris*(1.16+abs(slope)))
    sample = front(skin,(x,z),(a+6,h+8))
    return float(_orbital_field(sample,x,z,a,h)(0.,0.))+2.24


def validate_aperture(eyes):
    """Test the planar constraints before committing inferred offsets.

    Translation, reflection and depth do not affect the signed turns.
    The real depth chart and volume checks still run at assembly/export.
    """
    a, b = eyes["eye_width"]*.5, eyes["eye_height"]*.5
    slope = eyes["eye_tip"]/(2*a)
    orb = (a+2.25, max(b+2.9, eyes["iris_radius"]*(1.16+abs(slope))))
    offsets = np.array([eyes.get(k, 0.) for k in LID_KEYS])

    def plane(x, z):
        return np.zeros_like(x)

    for closed in (False, True):
        _socket((0., 0.), (a, b), orb, slope, 1, plane, plane, eyes["roundness"],
                eyes["lash"], offsets, closed)


def build(skin, options):
    """Add both eyes in place. Preserve incoming vertex IDs and absolute shape targets."""
    check(type(options) is dict and options.keys() <= {
        *LID_KEYS, *PUPIL_KEYS, "eye_x", "eye_z", "eye_width", "eye_height", "eye_tip",
        "iris_radius", "brow_tilt", "brow_z", "blink", "recess", "lash", "iris_blue", "iris_red", "roundness",
    }, "未知眼部参数")
    x = number(options.get("eye_x", 31.5), 23, 39, "eye_x")
    z = number(options.get("eye_z", 150), 124, 169, "eye_z")
    a = number(options.get("eye_width", 36), 23, 45, "eye_width")*.5
    b = number(options.get("eye_height", 17), 7, 28, "eye_height")*.5
    tip = number(options.get("eye_tip", 2), -7, 7, "eye_tip")
    iris = number(options.get("iris_radius", min(9., .8*a)), 3, 14, "iris_radius")
    tilt = number(options.get("brow_tilt", 0), -9, 9, "brow_tilt")
    brow = number(options.get("brow_z", z+b+11.5), 138, 193, "brow_z")
    blink = number(options.get("blink", 1), 0, 1, "blink")
    lash = number(options.get("lash", 0), 0, 1, "lash")
    blue = number(options.get("iris_blue", 0), 0, 1, "iris_blue")
    red = number(options.get("iris_red", 0), 0, 1, "iris_red")
    check(blue+red <= 1., "iris_red 和 iris_blue 之和不能超过 1")
    roundness = number(options.get("roundness", 0), 0, 1, "roundness")
    check(x-a >= 7.5 and x+a <= 53, "眼角应位于距面中线 7.5 到 53 mm")
    check(iris <= .86*a, "虹膜半径过大，须不大于眼宽的 43%")
    check(brow >= z+b+5+abs(tilt)*.25, "眉位过低，请提高 brow_z")
    adjust = np.array([number(options.get(k, 0.), -8., 8., k) for k in LID_KEYS])
    pupil = (number(options.get("pupil_width_ratio", .4), .15, .65, "pupil_width_ratio"),
             number(options.get("pupil_height_ratio", .4), .15, .65, "pupil_height_ratio"),
             number(options["pupil_glint_deg"], -180., 180., "pupil_glint_deg") if "pupil_glint_deg" in options else None)
    recess = number(options.get("recess",0), 0, MAX_RECESS, "recess")
    if recess:
        # Move the orbit and surrounding forehead together, before inserting
        # the lids. A monotonic depth map preserves the order of skin layers.
        delta = orbit_offset(skin["v"],x,z)*recess
        skin["v"][:,1] += delta
        for q in skin.get("shapes",{}).values():
            q[:,1] += delta
    shapes = skin.setdefault("shapes", {})
    accents = skin.setdefault("face_colors", {})
    attachments, report = [], {}
    for side, label in ((1, "L"), (-1, "R")):
        center = (x*side, z)
        slope = side*tip/(2*a)
        orb = (a+2.25, max(b+2.9, iris*1.16+abs(slope)*iris))
        sample = front(skin, center, (a+6, orb[1]+8))
        field = _orbital_field(sample, *center, a, orb[1])
        args = (center, (a, b), orb, slope, side, field, sample, roundness, lash, adjust)
        basis, closed = [_socket(*args, state) for state in (False, True)]
        rim = cut(skin, center, (a+5.6, b+7.1), slope)
        first = len(skin["v"])
        key = "Blink_"+label
        for name, target in shapes.items():
            shapes[name] = np.vstack([target, basis])
        skin["v"] = np.vstack([skin["v"], basis])
        shapes[key] = skin["v"].copy()
        shapes[key][first:] += blink*(closed-basis)
        end = len(skin["v"])-1
        rings = np.arange(first, end).reshape(-1, 64).tolist()
        skin["f"].extend(zipper(skin["v"], rim, rings[0]))
        for i, (u, v) in enumerate(zip(rings, rings[1:])):
            band = _strip(u, v)
            skin["f"].extend(band)
            if i >= 8:
                for face in band:
                    accents[tuple(sorted(face))] = (.92, .88, .93)
            if 4 <= i <= 7:
                for j, face in enumerate(band):
                    outer = j < 38 if side < 0 else j >= 58
                    accents[tuple(sorted(face))] = _INK if j < 32 or outer else (.43, .28, .34)
        last = rings[-1]
        skin["f"].extend([[i, j, end] for i, j in zip(last, last[1:]+last[:1])])
        attachments.append(_globe(label, center, orb, slope, iris, field, blue, red, pupil))
        sample = front(skin, (x*side, brow), (a+3, 9))
        attachments.append(_brow(label, (x*side, brow), a, side, tilt, sample))
        if lash:
            attachments.append(_lashes(label, center, a, side, field, basis, closed, lash, blink, attachments[-1]))
        top, bottom = rings[7][16], rings[7][48]
        report[label] = dict(key=key, seam_ids=rings[7],
                             open_mm=float(skin["v"][top, 2]-skin["v"][bottom, 2]),
                             closed_mm=float(shapes[key][top, 2]-shapes[key][bottom, 2]))
    return attachments, report
