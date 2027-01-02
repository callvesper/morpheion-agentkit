"""Procedural body cage. The torso branches into sleeves and two leg loops."""
import math

import numpy as np


def _angles(count):
    return np.arange(count) * (2 * np.pi / count)


def _oval(count, z, x, y, w, d):
    t = _angles(count)
    return np.column_stack((x + .5 * w * np.sin(t), y - .5 * d * np.cos(t),
                            np.full(count, z)))


def _curve(rows):
    """Insert shape-preserving Hermite midpoints between editable sections."""
    p = np.asarray(rows, float)
    step = np.diff(p, axis=0)
    tangent = np.zeros_like(p)
    a, b = step[:-1], step[1:]
    np.divide(2 * a * b, a + b, out=tangent[1:-1], where=a * b > 0)
    tangent[0], tangent[-1] = step[0], step[-1]
    samples = np.empty((2 * len(p) - 1, p.shape[1]))
    samples[::2] = p
    samples[1::2] = .5 * (p[:-1] + p[1:]) + .125 * (tangent[:-1] - tangent[1:])
    return samples


class _Cage:
    def __init__(self):
        self.v = []
        self.f = []

    def put(self, points):
        start = len(self.v)
        self.v.extend(points)
        return list(range(start, len(self.v)))

    def join(self, top, bottom, reverse=False, skip=()):
        """Bridge two CCW rings. Unequal sizes only occur in the neck transition."""
        m, n = len(top), len(bottom)
        i = j = 0
        while i < m or j < n:
            edge = i
            face = [top[i % m], bottom[j % n]]
            step_top = (i + 1) * n
            step_bottom = (j + 1) * m
            if step_bottom <= step_top:
                j += 1
                face.append(bottom[j % n])
            if step_top <= step_bottom:
                i += 1
                face.append(top[i % m])
            if edge not in skip:
                self.f.append(tuple(reversed(face)) if reverse else tuple(face))

    def cap(self, ring, reverse=False):
        center = self.put([np.mean([self.v[i] for i in ring], axis=0)])[0]
        for i, end in enumerate(ring):
            a, b = ring[i - 1], end
            self.f.append((a, b, center) if reverse else (b, a, center))

    def soften(self, ids):
        neighbours = {i: set() for i in ids}
        for face in self.f:
            for j, i in enumerate(face):
                if i in neighbours:
                    neighbours[i].update((face[j - 1], face[(j + 1) % len(face)]))
        for _ in range(2):
            v = np.asarray(self.v)
            for i, adj in neighbours.items():
                self.v[i] = .58 * v[i] + .42 * v[list(adj)].mean(axis=0)


def _neck(cage, neck, recipe, target):
    h = recipe['height_mm']
    external = 'ring' in neck
    if external:
        ring = np.asarray(neck['ring'], float)
        if (ring.ndim != 2 or ring.shape[1] != 3 or len(ring) < 8 or
                not np.isfinite(ring).all() or np.ptp(ring[:, 2]) > .002 * h):
            raise ValueError('neck ring must be a horizontal loop of XYZ points')
    else:
        ring = _oval(32, neck.get('z_mm', recipe['neck_z_mm']), 0.,
                     neck.get('center_y_mm', 0.), neck.get('width_mm', recipe['neck_width_mm']),
                     neck.get('depth_mm', recipe['neck_width_mm'] * 1.04))
    ids = cage.put(ring)
    x, y, z = (ring.min(axis=0) + ring.max(axis=0)) * .5
    w, d, _ = np.ptp(ring, axis=0)
    if min(w, d) <= 0 or np.min(ring[:, 2]) <= target[:, 2].max():
        raise ValueError('neck ring is degenerate or below the shoulder transition')
    # Reorder indices only. Callers can weld vertex k directly to source k.
    q = ring[:, :2] - (x, y)
    if np.sum(q[:, 0] * np.roll(q[:, 1], -1) - q[:, 1] * np.roll(q[:, 0], -1)) < 0:
        ids.reverse()
    angles = np.arctan2(q[ids, 0], -q[ids, 1])
    turns = (np.roll(angles, -1) - angles) % (2 * np.pi)
    if np.min(turns) < 1e-7 or np.max(turns) >= np.pi or not np.isclose(turns.sum(), 2*np.pi):
        raise ValueError('neck ring must wind once around its centre')
    start = int(np.argmin(abs(angles)))
    ids = ids[start:] + ids[:start]
    if not external:
        cage.cap(ids, True)

    # Ease from the supplied boundary into the clavicles. A dense seam is
    # reduced progressively, keeping the rest of the body independent of N.
    n = len(ids)
    steps = max(3, math.ceil(math.log2(n / 32.)) + 1)
    for i in range(1, steps + 1):
        frac = i / (steps + 1.)
        count = max(32, n // (2 ** i))
        t = _angles(count)
        section = _oval(count, z, x, y, w, d)
        dest = np.stack([np.interp(t, _angles(32), coord, period=2 * np.pi)
                         for coord in target.T], axis=1)
        section[:, :2] += (dest[:, :2] - section[:, :2]) * frac ** 1.6
        section[:, 2] += (dest[:, 2] - z) * frac
        lower = cage.put(section)
        cage.join(ids, lower)
        ids = lower
    return ids


def arm_path(recipe):
    """Keep an entire tilted arm section clear of the adjacent trunk span.

    Displacing only the inner vertices can fold a low arm back through itself.
    Displace the axis instead, preserving the measured diameters.
    """
    h = recipe['height_mm']
    a = math.radians(recipe['arm_angle_deg'])
    x, z = .5 * recipe['shoulder_width_mm'], recipe['shoulder_z_mm']
    s, w, d = _curve(recipe['arm']).T
    # Rotate the section gradually from the deltoid into the upper arm.
    # Short arms need a slower turn, or the inside edges cross at the armpit.
    turn = min(.55 * (np.pi / 2 - a), 3.0 * (s[1] - s[0]) / w[:4].max())
    tilt = a + np.maximum(0., 1 - np.arange(len(s)) / 3) * turn
    u, v = x + s * math.sin(a), z - s * math.cos(a)
    inner = u - .5 * w * np.cos(tilt)
    dz = .5 * w * np.sin(tilt)
    # Every point in a strip is inside the joint bounding box of its rings.
    # Include all intervening Hermite samples, not just the two end heights.
    lo = np.minimum((v - dz)[:-1], (v - dz)[1:])
    hi = np.maximum((v + dz)[:-1], (v + dz)[1:])
    trunk = _curve(recipe['torso'])
    height, radius = trunk[:, 0], .5 * trunk[:, 3]
    edge = np.maximum(np.interp(lo, height, radius), np.interp(hi, height, radius))
    inside = (lo[:, None] <= height) & (height <= hi[:, None])
    edge = np.maximum(edge, np.max(inside * radius, axis=1))
    # A very short torso may put the bottom of the first arm ring below
    # the axilla. Give its connecting strip room to turn clear of the chest.
    overlap = max(0., height[-1] - (v[0] - dz[0]))
    margin = .003 * h
    clearance = np.maximum(edge + margin - np.minimum(inner[:-1], inner[1:]), 0.)
    clearance[0] = max(clearance[0], radius[-1] + margin + .6 * overlap - inner[0])
    # Release the correction towards the wrist without reversing the axis.
    # The first four stations turn together, keeping the shoulder round.
    shifts = np.maximum(np.r_[clearance[0], clearance], np.r_[clearance, clearance[-1]])
    shifts[:4] = shifts[:4].max()
    slope = .8 * math.sin(a)
    for i in range(4, len(s)):
        shifts[i] = max(shifts[i], shifts[i-1] - slope * (s[i] - s[i-1]))
    return np.column_stack((u + shifts, v, tilt, w, d)), float(shifts.max())


def _arm(cage, root, path, sign, soften):
    t = _angles(len(root))
    points = [np.asarray([cage.v[i] for i in root])]
    for x, z, tilt, w, d in path:
        up = .5 * w * np.cos(t)
        u = x + up * math.cos(tilt)
        v = d * .5 * np.sin(t)
        height = z + up * math.sin(tilt)
        points.append(np.column_stack((sign * u, v, height)))
    # Round the deltoid along the arm, retaining the exact shared loop.
    # Local corner cutting keeps new sections within adjacent control hulls.
    cap = points[:5]
    cap[1] = .25 * cap[0] + .5 * cap[1] + .25 * cap[2]
    for _ in range(2):
        smooth = [cap[0]]
        for a, b, c in zip(cap, cap[1:], cap[2:]):
            smooth.extend((.25 * a + .75 * b, .75 * b + .25 * c))
        cap = [*smooth, cap[-1]]
    prev = root
    for i, section in enumerate(cap[1:] + points[5:]):
        ring = cage.put(section)
        cage.join(prev, ring, reverse=sign < 0)
        if i == 0:
            soften.extend(ring)
        prev = ring
    cage.cap(prev, reverse=sign < 0)


def shoulder_rows(recipe):
    """Clavicle and upper chest levels shared by profile sampling and lofting."""
    h, z = recipe['height_mm'], recipe['shoulder_z_mm']
    w = recipe['shoulder_width_mm']
    armhole = recipe['torso'][-1]
    lift = max(0., (recipe['arm_angle_deg'] - 35.) / 55.)
    top = z + (.017 + .008 * lift) * h
    for frac, width, depth in ((0., .91 * w, .076 * h), (.20, .945 * w, .094 * h),
                               (.46, .97 * w, .108 * h), (.74, .92 * w, .114 * h),
                               (1., armhole[3], armhole[4])):
        yield frac, top * (1 - frac) + armhole[0] * frac, armhole[2] * frac, width, depth


def _shoulders(cage, recipe, neck, soften):
    h, z = recipe['height_mm'], recipe['shoulder_z_mm']
    armhole = recipe['torso'][-1]
    lift = max(0., (recipe['arm_angle_deg'] - 35.) / 55.)
    patches = []
    skip = set(range(5, 11)) | set(range(21, 27))
    for i, (frac, height, y, width, depth) in enumerate(shoulder_rows(recipe)):
        if 'shoulder_profile' in recipe and i < 4:
            # Ease an observed posterior shift into the fixed neck boundary.
            center, diameter = recipe['shoulder_profile'][i]
            weight = min(1., .4 + 1.3 * frac)
            y += weight * (center - y)
            depth += weight * (diameter - depth)
        pts = _oval(32, height, 0., y, width, depth)
        pts[:, 2] += (1 - frac) * ((-.003 + .005 * lift) * h) * np.sin(_angles(32)) ** 2
        if not i:
            prev = _neck(cage, neck, recipe, pts)
        # Interior points of both windows are omitted entirely.
        ids = [None] * 32
        keep = [j for j in range(32) if i in (0, 4) or j not in skip or j in (5, 21)]
        for j, key in zip(keep, cage.put(pts[keep])):
            ids[j] = key
        cage.join(prev, ids, skip=skip if i else ())
        patches.append(ids)
        prev = ids

    path, _ = arm_path(recipe)
    for sign, center in ((1, 8), (-1, 24)):
        # Start at the shoulder tip, travel posteriorly and around the axilla.
        root = [patches[0][center + j * sign] for j in range(4)]
        root += [row[center + 3 * sign] for row in patches[1:]]
        root += [patches[-1][center + j * sign] for j in range(2, -4, -1)]
        root += [row[center - 3 * sign] for row in patches[-2::-1]]
        root += [patches[0][center - j * sign] for j in (2, 1)]
        # On short trunks, smoothing the upper boundary pulls the armpit
        # below the next measured ring.
        soften.extend(i for i in root if i not in patches[-1] or armhole[0] < z - .04 * h)
        _arm(cage, root, path, sign, soften)
    return patches[-1]


def _lower(cage, recipe, hips, soften):
    """Share a sagittal saddle between the two inner thighs."""
    h, z = recipe['height_mm'], recipe['crotch_height_mm']
    back, front = np.array(cage.v[hips[16]]), np.array(cage.v[hips[0]])
    t = np.arange(1, 8) / 8
    saddle = back + (front - back) * t[:, None]
    saddle[:, 2] = z + (saddle[:, 2] - z) * (1 - 4 * t * (1 - t))
    bridge = cage.put(saddle)
    soften.extend(hips)
    for sign in (1, -1):
        prev = [hips[j * sign] for j in range(17)] + bridge
        for i, (height, x, y, w, d) in enumerate(_curve(recipe['leg'])):
            t = _angles(len(prev)) - np.pi / 6
            u = x + w * .5 * np.sin(t)
            v = y - d * .5 * np.cos(t)
            # Wider ball, slimmer heel and a slight inward bias at the big toe.
            foot = max(0., 1 - height / (.042 * h))
            u += foot * w * (.07 * np.sin(2 * t) - .08 * np.cos(t))
            points = np.column_stack((sign * np.maximum(u, .0008 * h), v,
                                      np.full(len(t), height)))
            ring = cage.put(points)
            cage.join(prev, ring, reverse=sign < 0)
            if i < 2:
                soften.extend(ring)
            prev = ring
        cage.cap(prev, reverse=sign < 0)


def surface(recipe, neck):
    cage = _Cage()
    soften = []
    prev = _shoulders(cage, recipe, neck, soften)
    for section in _curve(recipe['torso'])[-2::-1]:
        ring = cage.put(_oval(32, *section))
        cage.join(prev, ring)
        prev = ring
    _lower(cage, recipe, prev, soften)
    cage.soften(soften)
    vertices = np.asarray(cage.v, float)
    if not np.isfinite(vertices).all():
        raise ValueError('non-finite body coordinates')
    return vertices, cage.f
