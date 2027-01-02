"""Bilateral standing body from orthographic masks or a small set of dimensions.

Coordinates and recipe distances are millimetres, +Z up, −Y forward. The
frontal and profile masks may have different margins and pixel scales. Missing
profile measurements use explicit proportions, never an embedded reference.
"""
from copy import deepcopy
import math

import numpy as np

from character_limbs import arm_path, shoulder_rows, surface


EDITABLE = frozenset(('chest_width_mm', 'waist_width_mm', 'hip_width_mm',
                      'shoulder_width_mm', 'arm_angle_deg', 'arm_length_mm'))
OPTIONS = EDITABLE | {'head_height_mm', 'neck_width_mm', 'crotch_height_mm', 'side_facing'}
_GAUGES = {'hip': 2, 'waist': 6, 'chest': 10}


def _number(value, key, lo, hi):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise ValueError(key + ' must be numeric')
    value = float(value)
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f'{key} must be between {lo:g} and {hi:g}')
    return value


def _src(status, basis, reason=None):
    """Provenance of one stored value; direct is reserved for unaggregated readings."""
    return {"status": status, "basis": basis, "direct": False, "reason": reason}


_SOURCE_STATUSES = frozenset(('observed', 'estimated', 'manual', 'missing'))
_SOURCE_BASES = frozenset((
    'manual_option', 'front_chin_scan', 'proportion', 'front_inseam_scan',
    'neck_offset', 'front_band_median', 'side_band_median', 'shoulder_line_fit',
    'front_arm_detection_single_side', 'front_arm_detection_bilateral_average',
    'front_arm_width_bilateral_average', 'front_arm_width_single_side',
    'wrist_taper', 'width_ratio', 'arm_axis',
    'front_legs_median_bilateral_average', 'front_legs_bilateral_center',
    'front_legs_merged_half', 'front_legs_central_half', 'foot_fit',
    'bilateral_symmetry', 'not_recorded', 'manual_gauge', 'manual_gauge_interpolation',
    'front_legs_bilateral_center+clearance_clamp',
    'front_legs_central_half+clearance_clamp', 'proportion+clearance_clamp',
))
_SOURCE_REASONS = frozenset((
    'front_missing', 'chin_uncertain', 'crotch_occluded', 'front_neck_unobserved',
    'front_shoulder_unobserved', 'arm_overlap_or_clipping', 'asymmetric_pose_averaged',
    'front_arm_not_sampled', 'front_arm_sample_rejected', 'front_leg_sample_rejected',
    'torso_overlap_or_clothing', 'profile_occluded', 'side_missing', 'legs_merged',
    'derived_from_head', 'derived_from_width', 'derived_from_controls',
    'derived_from_previous_width', 'derived_sole', 'symmetric_assumption',
    'source_not_recorded',
))
_SOURCE_FIELDS = frozenset(('status', 'basis', 'direct', 'reason'))
_SOURCE_SCALARS = ('head_height_mm', 'crotch_height_mm', 'neck_width_mm',
                   'shoulder_width_mm', 'shoulder_z_mm', 'arm_angle_deg', 'arm_length_mm')
_SOURCE_GROUPS = {
    'torso': ('width', 'depth', 'center_x', 'center_y'),
    'leg': ('width', 'depth', 'center_x', 'center_y'),
    'arm': ('width', 'depth', 'center'),
    'shoulder_profile': ('center_y', 'depth'),
}


def _arm_control_source(key, opt, f, detections, warnings):
    if key in opt:
        return _src('manual', 'manual_option')
    if f is None:
        return _src('missing', 'proportion', 'front_missing')
    if detections == 0:
        return _src('missing', 'proportion', 'arm_overlap_or_clipping')
    if detections == 1:
        return _src('observed', 'front_arm_detection_single_side', 'arm_overlap_or_clipping')
    return _src('observed', 'front_arm_detection_bilateral_average',
                'asymmetric_pose_averaged' if 'asymmetric_pose_averaged' in warnings else None)


class _View:
    """Map occupied pixel intervals to world units. Pixel centres are i + 1/2."""

    def __init__(self, image, height, mirror=False):
        mask = np.asarray(image)
        if (mask.ndim != 2 or mask.dtype.kind not in 'buif' or
                not np.isfinite(mask).all() or not mask.any()):
            raise ValueError('expected a non-empty 2D silhouette')
        mask = mask.astype(bool, copy=False)
        if mirror:
            mask = mask[:, ::-1]
        occupied = mask.any(axis=1)
        first, last = np.flatnonzero(occupied)[[0, -1]]
        self.mask = mask[first:last + 1]
        self.rows = len(self.mask)
        if self.rows < 32:
            raise ValueError('a full figure at least 32 pixels tall is required')
        self.h = height
        self.mm = height / self.rows
        low = np.argmax(self.mask, axis=1)
        high = mask.shape[1] - np.argmax(self.mask[:, ::-1], axis=1)
        valid = self.mask.any(axis=1)
        z = 1 - (np.arange(self.rows) + .5) / self.rows
        trunk = valid & (z > .49) & (z < .72)
        if trunk.sum() < .13 * self.rows:
            raise ValueError('silhouette missing most of the torso')
        self.x0 = float(np.median((low[trunk] + high[trunk]) / 2))

    def row(self, z):
        return self.mask[int(np.clip((self.h - z) / self.mm, 0, self.rows - 1))]

    def spans(self, z):
        edges = np.flatnonzero(np.diff(self.row(z), prepend=False, append=False))
        return (edges.reshape(-1, 2) - self.x0) * self.mm

    def band(self, z, central=False):
        # Ignore thin noise and use several nearby samples on a high-res mask.
        out = []
        for offset in (-.003, 0, .003):
            spans = self.spans(z + self.h * offset)
            if central:
                spans = spans[(spans[:, 0] < 0) & (spans[:, 1] > 0)]
            if len(spans):
                out.append([spans[0, 0], spans[-1, 1]])
        if not out:
            return 0., 0.
        a, b = np.median(out, axis=0)
        return float(b - a), float((a + b) / 2)

    def arms(self, x, z, fallback, warnings):
        """Estimate the arm axes independently in the outer half of each arm."""
        ys, xs = np.nonzero(self.mask)
        zrel = (ys + .5) * self.mm - (self.h - z)
        xrel = (xs + .5 - self.x0) * self.mm
        detected = []
        for sign in (-1, 1):
            dx = sign * xrel - x
            r = np.hypot(dx, zrel)
            keep = (dx > .027 * self.h) & (zrel > -.08 * self.h)
            band = keep & (r > .16 * self.h) & (r < .33 * self.h)
            if np.count_nonzero(band) < 5:
                continue
            angle = np.median(np.arctan2(dx[band], zrel[band]))
            d = dx * np.sin(angle) + zrel * np.cos(angle)
            e = dx * np.cos(angle) - zrel * np.sin(angle)
            along = d[keep & (np.abs(e) < .05 * self.h)]
            if not len(along):
                continue
            length = np.percentile(along, 99.9)
            if .26 * self.h <= length <= .56 * self.h:
                detected.append((float(np.degrees(angle)), float(length)))
        self.arm_detections = len(detected)
        if len(detected) != 2:
            warnings.append('arm_overlap_or_clipping')
        elif abs(detected[0][0] - detected[1][0]) > 9:
            warnings.append('asymmetric_pose_averaged')
        if not detected:
            return fallback, self.h * .42
        angle, length = np.mean(detected, axis=0)
        return float(np.clip(angle, 15, 90)), float(length)

    def level_shoulders(self, width, z):
        """Recover the shoulder line from near-horizontal arms in a T stance."""
        top = 1. - self.mask.argmax(axis=0) / self.rows
        bottom = self.mask[::-1].argmax(axis=0) / self.rows
        x = (np.arange(len(top)) + .5 - self.x0) / self.rows
        # The outer arm band is free of the torso and hands. Fit each side
        # independently so a sleeve, raised hand or cropped arm can veto it.
        peaks, lines = [], []
        for sign in (-1, 1):
            dx = sign * x
            free = ((dx > .15) & (dx < .34) & (top - bottom > .012)
                    & (top - bottom < .092) & (abs(top - z / self.h) < .09))
            if free.sum() < max(6, .12 * self.rows):
                return width, z
            line = np.polyfit(dx[free], (top[free] + bottom[free]) * .5, 1)
            if abs(line[0]) > .20:
                return width, z
            lines.append(line)
            band = (dx > .067) & (dx < .122) & (abs(top - z / self.h) < .06)
            if not band.any():
                continue
            peak = top[band].max()
            outer = free & (dx < .20)
            if outer.any() and peak - np.median(top[outer]) > .007:
                peaks.append(float(np.median(dx[band & (top > peak - .002)])))
        if len(peaks) == 2 and abs(peaks[0] - peaks[1]) < .015:
            width = sum(peaks) * self.h
        heights = [np.polyval(line, width / (2 * self.h)) for line in lines]
        if abs(heights[0] - heights[1]) > .012:
            return width, z
        return width, float(np.mean(heights)) * self.h

    def arm_width(self, x, z, angle, distance):
        # Cut normal to each detected arm. Only a band intersecting the axis counts.
        u = np.arange(-.06 * self.h, .06 * self.h, self.mm)
        sine, cosine = math.sin(angle), math.cos(angle)
        v = x + distance * sine + u * cosine
        y = np.floor((self.h - z + distance * cosine - u * sine) / self.mm).astype(int)
        widths = []
        sides = set()
        for sign in (-1, 1):
            col = np.floor(self.x0 + sign * v / self.mm).astype(int)
            valid = (col >= 0) & (col < self.mask.shape[1]) & (y >= 0) & (y < self.rows)
            filled = np.zeros(len(u), bool)
            filled[valid] = self.mask[y[valid], col[valid]]
            # A pale hand can have a few background-coloured highlights.
            # Only bridge short, bounded gaps away from the trunk.
            if distance > .22 * self.h:
                indices = np.flatnonzero(filled)
                gaps = np.diff(indices)
                for i in np.flatnonzero((gaps > 1) & ((gaps - 1) * self.mm <= .008 * self.h)):
                    filled[indices[i]:indices[i + 1]] = True
            edges = np.flatnonzero(np.diff(filled, prepend=False, append=False))
            for a, b in edges.reshape(-1, 2):
                if a > 0 and b < len(u) and u[a] < self.mm and u[b - 1] > -self.mm:
                    widths.append((b - a) * self.mm)
                    sides.add(sign)
        self.arm_width_sides = len(sides)
        return float(np.mean(widths)) if widths else 0.

    def legs(self, z):
        spans = self.spans(z)
        # A speck just inside a calf must not replace the entire leg span.
        spans = spans[spans[:, 1] - spans[:, 0] > .004 * self.h]
        if not len(spans):
            return 0., 0., False
        # At low arm angles the two hands can flank the thighs.
        central = spans[(spans[:, 0] < 0) & (spans[:, 1] > 0)]
        if len(central):
            width = (central[0, 1] - central[0, 0]) * .5
            return float(width), float(width / 2), False
        a, b = spans[spans[:, 1] < 0], spans[spans[:, 0] > 0]
        if not len(a) or not len(b):
            return 0., 0., False
        left, right = a[-1], b[0]
        width = (left[1] - left[0] + right[1] - right[0]) * .5
        return float(width), float((right.sum() - left.sum()) * .25), True


def _chin(view, warnings):
    h = view.h
    # The throat is a sustained narrow interval between head and shoulders.
    t = np.linspace(.072, .282, 106)
    width = np.array([view.band(h * (1 - f), True)[0] / h for f in t])
    width = np.convolve(width, [.25, .5, .25], 'same')
    k = int(np.argmin(np.where((t >= .112) & (t <= .256), width, np.inf)))
    top = float(np.max(width[:k]))
    if .016 <= width[k] <= .089 and width[k] < top * .82:
        starts = np.flatnonzero(width[:k] > width[k] + .16 * (top - width[k]))
        if len(starts) and .10 <= t[starts[-1]] <= .25:
            return float((t[starts[-1]] + .012) * h)
    warnings.append('chin_uncertain')
    return h / 7


def _inseam(view, warnings):
    h = view.h
    # Highest sustained leg gap. Isolated gaps in hair or clothing do not count.
    run = 0
    last = 0.
    for f in np.linspace(.31, .60, 96):
        if view.legs(f * h)[2]:
            run += 1
            if run >= 4:
                last = float(f)
        else:
            run = 0
    if .36 < last < .59:
        return h * last
    warnings.append('crotch_occluded')
    return h * .46


def _observed(value, guess, lo=.61, hi=1.47):
    return value if lo * guess < value < hi * guess else guess


def _foot(legs, h):
    """Fit a load-bearing sole to an ankle and a robust toe/heel envelope.

    The very last image row may show only a few contact pixels. Taking a depth
    from that row or switching to an unrelated fallback creates a pinched sole.
    """
    ankle = legs[-7]
    _, x, y, width, depth = ankle
    front, back = y - .5 * depth, y + .5 * depth
    samples = legs[-4:-1]
    toe = min(min(row[2] - .5 * row[4] for row in samples), front - .05 * h)
    heel = max(max(row[2] + .5 * row[4] for row in samples), back + .004 * h)
    ball = max(width, max(row[3] for row in samples))
    center = float(np.median([row[1] for row in samples]))
    # Moving from the ankle to the ball, then slightly inwards at contact.
    for row, (u, v, w) in zip(legs[-6:], (
            (.22, .46, .10), (.51, .76, .35), (.78, .94, .64),
            (.96, 1., .86), (1., .96, 1.), (.95, .69, .88))):
        a = front + u * (toe - front)
        b = back + v * (heel - back)
        row[1:] = [x + w * (center - x), .5 * (a + b), width + w * (ball - width), b - a]


def solve(front=None, side=None, height_mm=1650., options=None):
    """Return an editable JSON recipe and observation diagnostics. No file IO."""
    h = _number(height_mm, 'height_mm', 1., 100000.)
    if options is not None and not isinstance(options, dict):
        raise ValueError('body options must be a mapping')
    opt = {} if options is None else options
    if not opt.keys() <= OPTIONS:
        raise ValueError('unknown body options: ' + str(opt.keys() - OPTIONS))
    facing = opt.get('side_facing', 'left')
    if facing not in ('left', 'right'):
        raise ValueError('side_facing must be left or right')
    f = _View(front, h) if front is not None else None
    p = _View(side, h, facing == 'right') if side is not None else None
    warnings = []
    if not p:
        warnings.append('depth_estimated')
    if not f:
        warnings.append('front_proportions_estimated')

    def dim(key, default, lo, hi):
        return _number(opt.get(key, default), key, lo * h, hi * h)

    head_default = _chin(f, warnings) if f else h / 7
    if 'head_height_mm' in opt:
        head_source = _src('manual', 'manual_option')
    elif f is None:
        head_source = _src('missing', 'proportion', 'front_missing')
    elif 'chin_uncertain' in warnings:
        head_source = _src('missing', 'proportion', 'chin_uncertain')
    else:
        head_source = _src('observed', 'front_chin_scan')
    head = dim('head_height_mm', head_default, .09, .28)
    crotch_default = _inseam(f, warnings) if f else h * .46
    if 'crotch_height_mm' in opt:
        crotch_source = _src('manual', 'manual_option')
    elif f is None:
        crotch_source = _src('missing', 'proportion', 'front_missing')
    elif 'crotch_occluded' in warnings:
        crotch_source = _src('missing', 'proportion', 'crotch_occluded')
    else:
        crotch_source = _src('observed', 'front_inseam_scan')
    crotch = dim('crotch_height_mm', crotch_default, .33, .60)
    neck_z = h - head * 1.18
    shoulder_z = neck_z - h * .03
    shoulder_z_source = _src('estimated', 'neck_offset', 'derived_from_head')
    if shoulder_z - crotch < .17 * h:
        raise ValueError('head and crotch leave insufficient length for torso')
    neck_guess = h * .057
    neck_sample = f.band(h - head * 1.09, True)[0] if f else 0.
    neck_width = _observed(neck_sample, neck_guess) if f else neck_guess
    neck_adopted = f is not None and .61 * neck_guess < neck_sample < 1.47 * neck_guess
    if 'neck_width_mm' in opt:
        neck_source = _src('manual', 'manual_option')
    elif f is None:
        neck_source = _src('missing', 'proportion', 'front_missing')
    elif neck_adopted:
        neck_source = _src('observed', 'front_band_median')
    else:
        neck_source = _src('missing', 'proportion', 'front_neck_unobserved')
    neck_width = dim('neck_width_mm', neck_width, .025, .115)
    shoulder = h * .208
    shoulder_source = _src('missing', 'proportion',
                           'front_missing' if f is None else 'front_shoulder_unobserved')
    # The highest row in which the neck has widened to the deltoid region.
    if f:
        found = [f.band(shoulder_z + t * h, True)[0]
                 for t in (.039, .034, .029, .024, .019, .014, .009)]
        candidates = [w for w in found if .175 * h < w < .235 * h]
        if candidates:
            shoulder = candidates[0]
            shoulder_source = _src('observed', 'front_band_median')
    if 'shoulder_width_mm' in opt:
        shoulder_source = _src('manual', 'manual_option')
    shoulder = dim('shoulder_width_mm', shoulder, .133, .32)
    angle, length = f.arms(shoulder * .5, shoulder_z, 35., warnings) if f else (35., h * .42)
    if f and angle >= 80:
        breadth, z = f.level_shoulders(shoulder, shoulder_z)
        if crotch + .17 * h < z < neck_z - .028 * h:
            old_shoulder, old_z = shoulder, shoulder_z
            shoulder = dim('shoulder_width_mm', breadth, .133, .32)
            shoulder_z = z
            if 'shoulder_width_mm' not in opt and abs(breadth - old_shoulder) > 1e-9:
                shoulder_source = _src('observed', 'shoulder_line_fit')
            if abs(shoulder_z - old_z) > 1e-9:
                shoulder_z_source = _src('observed', 'shoulder_line_fit')
            angle, length = f.arms(shoulder * .5, shoulder_z, angle, warnings)
    arm_detections = int(getattr(f, 'arm_detections', 0)) if f else 0
    arm_angle_source = _arm_control_source('arm_angle_deg', opt, f, arm_detections, warnings)
    arm_length_source = _arm_control_source('arm_length_mm', opt, f, arm_detections, warnings)
    angle = _number(opt.get('arm_angle_deg', angle), 'arm_angle_deg', 15, 90)
    length = dim('arm_length_mm', length, .245, .56)
    arms = []
    arm_sources = []
    # distance along arm, frontal width, ratio of sagittal to frontal diameter.
    for t, w, ratio in ((.04, .073, .94), (.105, .066, 1.), (.18, .059, 1.02),
                        (.27, .054, 1.06), (.343, .049, 1.03), (.40, .044, 1.00),
                        (.45, .048, .98), (.51, .048, .93), (.61, .039, .94),
                        (.70, .03, 1.04), (.755, .028, 1.08), (.795, .031, 1.11),
                        (.845, .042, .95), (.905, .038, .90), (.96, .03, .80),
                        (.988, .021, .72), (1., .01, .70)):
        width = h * w
        width_source = _src('missing', 'proportion',
                            'front_missing' if f is None else 'front_arm_not_sampled')
        if f and t <= .96 and (t >= .095 or angle >= 80):
            sample = f.arm_width(shoulder * .5, shoulder_z, math.radians(angle), length * t)
            low = .27 if t > .755 else .53
            if low * width < sample < 1.55 * width:
                width = sample
                width_source = (_src('observed', 'front_arm_width_bilateral_average')
                                if f.arm_width_sides == 2 else
                                _src('observed', 'front_arm_width_single_side', 'arm_overlap_or_clipping'))
            else:
                width_source = _src('missing', 'proportion', 'front_arm_sample_rejected')
        if f and t > .96:
            width = min(width, arms[-1][1] * (.67 if t < 1. else .51))
            width_source = _src('estimated', 'wrist_taper', 'derived_from_previous_width')
        arms.append([length * t, width, width * ratio])
        arm_sources.append({
            "width": width_source,
            "depth": _src('estimated', 'width_ratio', 'derived_from_width'),
            "center": _src('estimated', 'arm_axis', 'derived_from_controls'),
        })

    # Anatomical levels are fractions of the detected crotch-to-shoulder span.
    torso = []
    torso_sources = []
    gauges = {}
    observed = {}
    for level, w, d, shift, label in (
            (.09, .183, .124, .008, None), (.15, .192, .130, .009, None),
            (.20, .194, .131, .008, 'hip'), (.27, .184, .124, .006, None),
            (.34, .163, .112, .004, None), (.42, .148, .102, .001, None),
            (.48, .143, .099, .0, 'waist'), (.56, .148, .104, -.001, None),
            (.65, .159, .113, -.002, None), (.73, .170, .123, -.005, None),
            (.79, .177, .126, -.006, 'chest'), (.852, .174, .119, -.002, None)):
        z = crotch + level * (shoulder_z - crotch)
        width = w * h
        measured, dx = f.band(z, True) if f else (0., 0.)
        if f and .56 * width < measured < 1.33 * width and abs(dx) < width * .11:
            width = measured
            width_source = _src('observed', 'front_band_median')
        elif f:
            warnings.append('torso_overlap_or_clothing')
            measured = 0.
            width_source = _src('missing', 'proportion', 'torso_overlap_or_clothing')
        else:
            width_source = _src('missing', 'proportion', 'front_missing')
        if p:
            depth, y = p.band(z)
            side_ok = .56 * h * d < depth < 1.56 * h * d and abs(y) <= h * .065
        else:
            depth, y = 0., 0.
            side_ok = False
        if not side_ok:
            if p:
                warnings.append('profile_occluded')
            depth, y = d * h, shift * h
            reason = 'profile_occluded' if p else 'side_missing'
            depth_source = _src('missing', 'proportion', reason)
            center_y_source = _src('missing', 'proportion', reason)
        else:
            depth_source = _src('observed', 'side_band_median')
            center_y_source = _src('observed', 'side_band_median')
        if label:
            gauges[label] = len(torso)
            if measured:
                observed[label] = measured
        torso.append([z, 0., y, width, depth])
        torso_sources.append({
            "width": width_source,
            "depth": depth_source,
            "center_x": _src('estimated', 'bilateral_symmetry', 'symmetric_assumption'),
            "center_y": center_y_source,
        })

    legs = []
    leg_sources = []
    # The ankle gives the foot a stable lateral anchor even on splayed feet.
    for t, w, d, x, sy in (
            (.995, .087, .108, .048, .004), (.944, .086, .105, .048, .003),
            (.884, .083, .098, .049, .001), (.806, .075, .087, .050, -.001),
            (.715, .066, .074, .051, -.003), (.625, .056, .062, .051, -.005),
            (.572, .053, .059, .052, -.006), (.530, .053, .057, .052, -.005),
            (.477, .051, .057, .052, .000), (.410, .054, .065, .053, .006),
            (.360, .054, .069, .053, .009), (.288, .047, .059, .054, .010),
            (.209, .038, .046, .054, .008), (.150, .033, .041, .054, .006),
            (.111, .035, .045, .054, .004), (.086, .037, .056, .054, -.002),
            (.068, .045, .085, .055, -.017), (.052, .054, .123, .055, -.034),
            (.037, .058, .144, .056, -.044), (.016, .057, .148, .056, -.044),
            (.0, .052, .141, .056, -.044)):
        z = t * crotch
        wx, cx, separate = 0., 0., False
        if f:
            row = max(z, .5 * f.mm)
            samples = [f.legs(row + offset * h) for offset in (-.002, 0, .002)]
            wx, cx, apart = np.median(samples, axis=0)
            wx, cx, separate = float(wx), float(cx), bool(apart)
        merged = bool(f and not separate and .1 < t < .9)
        if merged:
            warnings.append('legs_merged')
        if .49 * w * h < wx < 1.55 * w * h and .018 * h < cx < .19 * h:
            width = wx
            if separate:
                width_source = _src('observed', 'front_legs_median_bilateral_average')
                center_source = _src('observed', 'front_legs_bilateral_center')
            else:
                width_source = _src('estimated', 'front_legs_merged_half', 'legs_merged')
                center_source = _src('estimated', 'front_legs_central_half', 'legs_merged')
        else:
            width, cx = w * h, x * h
            reason = 'front_missing' if f is None else (
                'legs_merged' if merged else 'front_leg_sample_rejected')
            width_source = _src('missing', 'proportion', reason)
            center_source = _src('missing', 'proportion', reason)
        before_cx = cx
        cx = max(width * .5 + h * .0015, cx)
        if cx != before_cx:
            center_source = dict(center_source, basis=center_source['basis'] + '+clearance_clamp')
        if p:
            depth, cy = p.band(max(z, .5 * p.mm))
            side_ok = .46 * d * h < depth < 1.74 * d * h and abs(cy) <= h * .14
        else:
            depth, cy = 0., 0.
            side_ok = False
        if not side_ok:
            depth, cy = d * h, sy * h
            reason = 'profile_occluded' if p else 'side_missing'
            depth_source = _src('missing', 'proportion', reason)
            center_y_source = _src('missing', 'proportion', reason)
        else:
            depth_source = _src('observed', 'side_band_median')
            center_y_source = _src('observed', 'side_band_median')
        legs.append([z, cx, cy, width, depth])
        leg_sources.append({
            "width": width_source,
            "depth": depth_source,
            "center_x": center_source,
            "center_y": center_y_source,
        })
    if f or p:
        _foot(legs, h)
        for source in leg_sources[-6:]:
            source.update({
                "width": _src('estimated', 'foot_fit', 'derived_sole'),
                "depth": _src('estimated', 'foot_fit', 'derived_sole'),
                "center_x": _src('estimated', 'foot_fit', 'derived_sole'),
                "center_y": _src('estimated', 'foot_fit', 'derived_sole'),
            })
    warnings = list(dict.fromkeys(warnings))
    recipe = dict(height_mm=h, head_height_mm=head, crotch_height_mm=crotch,
                  shoulder_z_mm=shoulder_z, shoulder_width_mm=shoulder,
                  neck_z_mm=neck_z, neck_width_mm=neck_width, side_facing=facing,
                  arm_angle_deg=angle, torso=torso, arm=arms, leg=legs,
                  gauges=gauges, observed_widths_mm=observed)
    shoulder_sources = []
    if p:
        profile = []
        for frac, z, y, _, depth in shoulder_rows(recipe):
            if frac == 1.:
                break
            diameter, center = p.band(z)
            if .045 * h < diameter < .17 * h and abs(center) < .05 * h:
                y, depth = center, diameter
                shoulder_sources.append({
                    "center_y": _src('observed', 'side_band_median'),
                    "depth": _src('observed', 'side_band_median'),
                })
            else:
                shoulder_sources.append({
                    "center_y": _src('missing', 'proportion', 'profile_occluded'),
                    "depth": _src('missing', 'proportion', 'profile_occluded'),
                })
            profile.append([y, depth])
        recipe['shoulder_profile'] = profile
    else:
        shoulder_sources = [
            {"center_y": _src('missing', 'proportion', 'side_missing'),
             "depth": _src('missing', 'proportion', 'side_missing')}
            for _ in range(4)
        ]
    provenance = {
        "scalars": {
            "head_height_mm": head_source,
            "crotch_height_mm": crotch_source,
            "neck_width_mm": neck_source,
            "shoulder_width_mm": shoulder_source,
            "shoulder_z_mm": shoulder_z_source,
            "arm_angle_deg": arm_angle_source,
            "arm_length_mm": arm_length_source,
        },
        "torso": torso_sources,
        "leg": leg_sources,
        "arm": arm_sources,
        "shoulder_profile": shoulder_sources,
    }
    edits = {k: opt[k] for k in EDITABLE if k in opt}
    recipe, provenance = revise_with_provenance(recipe, edits, provenance)
    return recipe, dict(warnings=warnings, symmetry='bilateral_average',
                        observed_widths_mm=observed, head_height_mm=head,
                        crotch_height_mm=crotch, arm_angle_deg=angle,
                        arm_length_mm=length, shoulder_width_mm=shoulder,
                        provenance=provenance)


def _validate(settings):
    """Only accept finite, ordered sections in the native recipe layout."""
    fields = {'height_mm', 'head_height_mm', 'neck_z_mm', 'neck_width_mm',
              'crotch_height_mm', 'shoulder_z_mm', 'shoulder_width_mm',
              'arm_angle_deg', 'side_facing', 'torso', 'leg', 'arm', 'gauges',
              'observed_widths_mm'}
    if not isinstance(settings, dict) or settings.keys() - {'shoulder_profile'} != fields:
        raise ValueError('incomplete or unknown body recipe fields')
    h = _number(settings['height_mm'], 'height_mm', 1., 100000.)
    if 'shoulder_profile' in settings:
        profile = np.asarray(settings['shoulder_profile'])
        if (profile.shape != (4, 2) or profile.dtype.kind not in 'iuf'
                or not np.isfinite(profile).all() or np.any(abs(profile[:, 0]) > .065 * h)
                or np.any(profile[:, 1] < .04 * h) or np.any(profile[:, 1] > .18 * h)):
            raise ValueError('invalid shoulder profile')
    for name, lo, hi in (('head_height_mm', .09, .28), ('neck_width_mm', .025, .115),
                         ('crotch_height_mm', .33, .60), ('neck_z_mm', .66, .90),
                         ('shoulder_z_mm', .63, .88), ('shoulder_width_mm', .133, .32)):
        _number(settings[name], name, lo * h, hi * h)
    _number(settings['arm_angle_deg'], 'arm_angle_deg', 15, 90)
    if settings['side_facing'] not in ('left', 'right') or settings['gauges'] != _GAUGES:
        raise ValueError('invalid side orientation or section indices')
    actual = settings['observed_widths_mm']
    if not isinstance(actual, dict) or not actual.keys() <= _GAUGES.keys():
        raise ValueError('invalid observed sections')
    for value in actual.values():
        _number(value, 'observed width', .01 * h, .4 * h)
    for name, rows, cols, sign in (('arm', 17, 3, 1), ('leg', 21, 5, -1), ('torso', 12, 5, 1)):
        table = settings[name]
        if not isinstance(table, list) or len(table) != rows:
            raise ValueError('invalid section count in ' + name)
        data = np.asarray(table)
        if data.shape != (rows, cols) or data.dtype.kind not in 'iuf':
            raise ValueError('expected numeric sections in ' + name)
        if (not np.isfinite(data).all() or np.any(np.abs(data) > h)
                or np.any(sign * np.diff(data[:, 0]) <= .00001 * h)
                or np.any(data[:, -2:] < h * .001) or np.any(data[:, -2:] > h * .38)):
            raise ValueError('invalid dimensions or order in ' + name)
    leg, torso, arm = settings['leg'], settings['torso'], settings['arm']
    if not (leg[-1][0] == 0 < leg[0][0] < settings['crotch_height_mm']
            < torso[0][0] < torso[-1][0] < settings['shoulder_z_mm'] < settings['neck_z_mm']
            and arm[0][0] > 0 and .245 * h <= arm[-1][0] <= .56 * h):
        raise ValueError('invalid body landmarks or arm length')
    return h


def revise(settings, edits):
    """Edit dimensions without re-reading images or resampling measured profiles."""
    h = _validate(settings)
    if not isinstance(edits, dict) or not edits.keys() <= EDITABLE:
        raise ValueError('unsupported body edit, expected ' + ', '.join(sorted(EDITABLE)))
    out = deepcopy(settings)
    for key, low, high in (('arm_angle_deg', 15, 90), ('shoulder_width_mm', .133 * h, .32 * h)):
        if key in edits:
            out[key] = _number(edits[key], key, low, high)
    if 'arm_length_mm' in edits:
        length = _number(edits['arm_length_mm'], 'arm_length_mm', .245 * h, .56 * h)
        scale = length / out['arm'][-1][0]
        for row in out['arm']:
            row[0] *= scale
        out['arm'][-1][0] = length
    # Dimensions are broad deformations. Adjacent samples follow an edited gauge.
    torso = out['torso']
    deltas = []
    for name, i in _GAUGES.items():
        key = name + '_width_mm'
        deltas.append(_number(edits[key], key, .07 * h, .30 * h) - torso[i][3]
                      if key in edits else 0.)
    for i, row in enumerate(torso):
        row[3] += float(np.interp(i, list(_GAUGES.values()), deltas))
        if row[3] < .05 * h:
            raise ValueError('incompatible torso dimensions')
    _validate(out)
    return out


def _blank_provenance(settings):
    def rows(names, count):
        return [{name: _src('missing', 'not_recorded', 'source_not_recorded')
                 for name in names} for _ in range(count)]

    return {
        "scalars": {name: _src('missing', 'not_recorded', 'source_not_recorded') for name in _SOURCE_SCALARS},
        **{group: rows(fields, 4 if group == 'shoulder_profile' else len(settings[group]))
           for group, fields in _SOURCE_GROUPS.items()},
    }


def _valid_source_entry(value):
    if not isinstance(value, dict) or set(value) != _SOURCE_FIELDS:
        return False
    status, basis, direct, reason = (value['status'], value['basis'],
                                     value['direct'], value['reason'])
    return (type(status) is str and status in _SOURCE_STATUSES
            and type(basis) is str and basis in _SOURCE_BASES
            and direct is False
            and (reason is None or (type(reason) is str and reason in _SOURCE_REASONS)))


def _check_provenance(previous, settings):
    if not isinstance(previous, dict) or set(previous) != set(('scalars', *_SOURCE_GROUPS)):
        raise ValueError('invalid body provenance groups')
    scalars = previous['scalars']
    if (not isinstance(scalars, dict) or set(scalars) != set(_SOURCE_SCALARS)
            or not all(_valid_source_entry(value) for value in scalars.values())):
        raise ValueError('invalid body provenance scalars')
    for group, fields in _SOURCE_GROUPS.items():
        rows = previous[group]
        count = 4 if group == 'shoulder_profile' else len(settings[group])
        if not isinstance(rows, list) or len(rows) != count:
            raise ValueError('invalid body provenance length: ' + group)
        for row in rows:
            if (not isinstance(row, dict) or set(row) != set(fields)
                    or not all(_valid_source_entry(row[field]) for field in fields)):
                raise ValueError('invalid body provenance station: ' + group)


def revise_provenance(settings, edits, previous=None):
    """Return only the provenance of a prospective revision."""
    return revise_with_provenance(settings, edits, previous)[1]


def revise_with_provenance(settings, edits, previous=None):
    """Mark body edits in a provenance copy, without geometry or previous-source guesses.

    ``settings`` is the unedited body recipe passed to ``revise(settings, edits)``.
    ``previous`` is the provenance mapping (``reading["provenance"]`` or a
    recipe top-level ``body_provenance``), not a whole reading.  Without it,
    old recipes without stored provenance are marked ``missing``/``not_recorded``
    everywhere except the edited dimensions.  Torso
    widths touched by gauge edits are marked manual, including same-value gauge
    overrides and interpolated rows; edited scalar controls are marked manual even
    when supplied unchanged.  ``previous`` must contain exactly the documented
    groups, fields, list lengths, statuses/bases/reasons and plain scalar entries.
    """
    revised = revise(settings, edits)
    if previous is None:
        provenance = _blank_provenance(settings)
    else:
        _check_provenance(previous, settings)
        provenance = deepcopy(previous)
    for index, (before, after) in enumerate(zip(settings['torso'], revised['torso'])):
        if any(row == index and name + '_width_mm' in edits for name, row in _GAUGES.items()):
            provenance['torso'][index]['width'] = _src('manual', 'manual_gauge')
        elif abs(before[3] - after[3]) > 1e-9:
            provenance['torso'][index]['width'] = _src('manual', 'manual_gauge_interpolation')
    for key in ('arm_angle_deg', 'arm_length_mm', 'shoulder_width_mm'):
        if key in edits:
            provenance['scalars'][key] = _src('manual', 'manual_option')
    return revised, provenance


def build(settings, neck=None):
    """Build a connected cage. With a neck ring, the first N points are its seam."""
    _validate(settings)
    if neck is not None and not isinstance(neck, dict):
        raise ValueError('neck must be a mapping')
    vertices, faces = surface(settings, {} if neck is None else neck)
    part = dict(name='Body', v=vertices, f=faces, color=(.78, .55, .43))
    return [part], measure([part], settings)


def _triangles(parts):
    chunks = []
    for part in parts:
        v = np.asarray(part['v'], float)
        if v.ndim != 2 or v.shape[1] != 3 or not np.isfinite(v).all():
            raise ValueError('expected finite XYZ mesh vertices')
        indices = [(face[0], face[i], face[i + 1])
                   for face in part['f'] for i in range(1, len(face) - 1)]
        if indices:
            ids = np.asarray(indices)
            if ids.dtype.kind not in 'iu' or ids.min() < 0 or ids.max() >= len(v):
                raise ValueError('invalid body mesh index')
            chunks.append(v[ids])
    if not chunks:
        raise ValueError('cannot measure an empty surface')
    return np.concatenate(chunks, axis=0)


def _trunk_section(tri, z):
    """Cut actual triangles, selecting the connected section straddling X=0."""
    below = tri[:, :, 2] < z
    cross = below.any(axis=1) & ~below.all(axis=1)
    part = tri[cross]
    keep = below[cross] != np.roll(below[cross], 1, axis=1)
    a, b = part[keep], np.roll(part, 1, axis=1)[keep]
    points = a + (b - a) * ((z - a[:, 2]) / (b[:, 2] - a[:, 2]))[:, None]
    spans = []
    for lo, hi in sorted((min(x), max(x)) for x in points[:, 0].reshape(-1, 2)):
        if spans and lo < spans[-1][1] + 1e-7:
            spans[-1][1] = max(hi, spans[-1][1])
        else:
            spans.append([lo, hi])
    for lo, hi in spans:
        if lo <= 0 <= hi:
            return float(hi - lo)
    return None


def _iou(tri, view, axis, limit):
    """Rasterize projected triangles with half-open scanlines at pixel centres."""
    n = min(view.rows, 512)
    scale = n / view.h
    height = min(n, int(limit * scale + .5))
    if height < 1:
        raise ValueError('body does not reach the comparison area')
    x = tri[:, :, axis] * scale
    z = tri[:, :, 2] * scale
    # Include projected pixels outside the original horizontal crop.
    left = math.floor(min(x.min(), -view.x0 * n / view.rows))
    right = math.ceil(max(x.max(), (view.mask.shape[1] - view.x0) * n / view.rows))
    if right - left > 16 * n:
        raise ValueError('invalid horizontal extent for silhouette measurement')
    columns = np.floor(view.x0 + (np.arange(left, right) + .5) * view.rows / n).astype(int)
    rows = np.floor((np.arange(height) + .5) * view.rows / n).astype(int)
    valid = (columns >= 0) & (columns < view.mask.shape[1])
    ref = np.zeros((height, right - left), bool)
    ref[:, valid] = view.mask[::-1][np.ix_(rows, columns[valid])]
    order = z.argsort(axis=1)
    x = np.take_along_axis(x, order, axis=1) - left
    z = np.take_along_axis(z, order, axis=1)
    bounds = np.clip(np.ceil(z - .5).astype(int), 0, height)
    delta = np.zeros((height, right - left + 1), np.int32)
    for j in (0, 1):
        counts = bounds[:, j + 1] - bounds[:, j]
        ids = np.repeat(np.arange(len(x)), counts)
        y = np.arange(len(ids)) - np.repeat(np.cumsum(counts) - counts - bounds[:, j], counts)

        def edge(a, b):
            t = (y + .5 - z[ids, a]) / (z[ids, b] - z[ids, a])
            return np.ceil(x[ids, a] + t * (x[ids, b] - x[ids, a]) - .5).astype(int)

        a, b = edge(0, 2), edge(j, j + 1)
        np.add.at(delta, (y, np.minimum(a, b)), 1)
        np.add.at(delta, (y, np.maximum(a, b)), -1)
    pred = np.cumsum(delta[:, :-1], axis=1) > 0
    return float((pred & ref).sum() / max(1, (pred | ref).sum()))


def measure(parts, settings, front=None, side=None):
    """Measure a body cage or an assembled head and body using the same gauges."""
    _validate(settings)
    tri = _triangles(parts)
    low, high = float(tri[:, :, 2].min()), float(tri[:, :, 2].max())
    h = settings['height_mm']
    full = high >= h - .5 * settings['head_height_mm']
    report = dict(height_mm=high - low, floor_z_mm=low, warnings=[],
                  widths_mm={}, width_errors_mm={}, observed_errors_mm={},
                  front_iou=None, side_iou=None, projection_region='full' if full else 'body')
    _, offset = arm_path(settings)
    report['arm_clearance_offset_mm'] = offset
    if offset > .01 * h:
        report['warnings'].append('arm_clearance_adjusted')
    for name, i in settings['gauges'].items():
        z, _, _, width, _ = settings['torso'][i]
        actual = _trunk_section(tri, z)
        report['widths_mm'][name] = actual
        if actual is None:
            report['warnings'].append(name + '_section_missing')
            continue
        report['width_errors_mm'][name] = actual - width
        if abs(actual - width) > .008 * h:
            report['warnings'].append(name + '_section_mismatch')
        if name in settings['observed_widths_mm']:
            report['observed_errors_mm'][name] = actual - settings['observed_widths_mm'][name]
    for axis, (name, mask) in enumerate((('front', front), ('side', side))):
        if mask is None:
            continue
        view = _View(mask, h, axis == 1 and settings['side_facing'] == 'right')
        score = _iou(tri, view, axis, h if full else high)
        report[name + '_iou'] = score
        if score < .8:
            report['warnings'].append(name + '_silhouette_mismatch')
    return report
