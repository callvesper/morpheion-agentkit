"""An eyelid opening can move within a fixed orbit. Units are native head mm."""
import numpy as np


LID_KEYS = ("upper_lid_z", "lower_lid_z", "lid_corner_z", "lower_lid_sweep", "lid_taper")
PUPIL_KEYS = ("pupil_width_ratio", "pupil_height_ratio", "pupil_glint_deg")


def envelope(t, s, half, roundness):
    """Legacy rim above the line joining the two canthi. t is positive outwards."""
    upper = s > 0
    lid = half*s*np.where(upper, abs(s)**.25*(1+.13*t), abs(s)**.55*(1-.13*t))
    if roundness:
        rounded = half*np.where(upper, abs(s)**1.18*(1+.06*t), -abs(s)**.70)
        lid += roundness*(rounded+.11*half*t*t-lid)
    return lid


def modes(t, upper):
    """Centre heights, common corners, and lower-rim asymmetry.

    Both arcs share a displacement at each corner. Normalise the odd mode
    so one mm raises the outer third by one mm at t=1/sqrt(3).
    """
    q = 1.-t*t
    taper = (t**4*q**.8)/((2/2.8)**2*(.8/2.8)**.8)
    return np.column_stack((q*upper, q*(1.-upper), t*t, (1.-upper)*t*q*(1.5*np.sqrt(3.)),
                            np.where(upper, -taper, taper)))


def _trace(rgb, x, sign, features):
    """Find the inner border of the dark lash, then the lower rim.

    Reject truncated or low-contrast columns. Coordinates refer to analysis
    pixels. The width of the ink band only defines the search neighbourhood.
    """
    w, h = features["eye_width"], features["eye_ink_height"]
    rows = []
    for i in range(int(x-.45*w), int(x+.45*w)+1):
        t = (i-x)*sign*2/w
        line = features["eye_center"]-features["eye_tip"]*t/2
        y0, y1 = round(line)-round(.78*h), round(line)+round(.85*h)
        if i < 1 or i+1 >= rgb.shape[1] or y0 < 0 or y1 > len(rgb) or abs(t) >= 1:
            continue
        c = rgb[y0:y1, i-1:i+2].mean(1)
        lum = c @ [.32, .58, .10]
        green = c[:, 1]
        idx = np.arange(len(c))
        zone = (idx+y0-line)/h
        expected = -.31+.22*t*t
        upper = np.argmin(np.where((zone > -.56) & (zone < .23), lum+85*(zone-expected)**2, np.inf))
        after = (idx > upper) & (idx < upper+.28*h) & (zone < .30)
        if lum[upper] > 95 or not after.any():
            continue
        change = np.gradient(lum)-.6*(idx-upper)
        start = np.argmax(np.where(after, change, -np.inf))
        # A bright catchlight can have a stronger leading edge than the
        # eyelid. Prefer the rise into the dark pupil if it is resolved.
        if abs(t) < .3 and lum[start:start+2].max() > lum[start+3]+60:
            prior = np.flatnonzero(after & (idx < start-1) & (lum > lum[upper]+12))
            if len(prior):
                start = prior[0]
        bottom = .48*np.sqrt(1-t*t)+.14+.1*t
        near = (zone > max(zone[start]+.13, bottom-.225)) & (zone < bottom+.185)
        low = np.argmin(np.where(near, green+280*(zone-bottom)**2, np.inf))
        if low+2 >= len(c) or low < start+3 or lum[upper+1:low].max()-lum[upper] < 26:
            continue
        # On the outer sclera, black lower lashes can be several pixels
        # thick. Use the descending edge, not the darkest point in the ink.
        if t > .39:
            peak = start+np.argmax(green[start:low+1])
            if green[peak]-green[low] > 16:
                low = peak+np.argmin(np.diff(green[peak:low+1]))+.5
        if low > start+1:
            rows.append((t, y0+start, y0+low))
    return np.asarray(rows, float).reshape(-1, 3)


def _fit_rims(traces, ref, eyes, evidence):
    f, unit = ref["features_px"], ref["mm_per_pixel"]
    evidence["rim_columns"] = list(map(len, traces))
    centers = []
    for a in traces:
        central = a[abs(a[:, 0]) < .09, 1:]
        if (len(a) < .55*f["eye_width"] or len(central) < 2 or
                a[:, 0].min() > -.65 or a[:, 0].max() < .65):
            return {}
        centers.append(np.median(central, axis=0))
    # These observed centre rows are independent of the fitted coefficients.
    # The preview must not measure the new opening against the old ink band.
    evidence["central_rims_px"] = np.mean(centers, axis=0).tolist()
    joint = np.vstack(traces)
    t = np.tile(joint[:, 0], 2)
    upper = np.repeat([True, False], len(joint))
    s = np.sqrt(1-t*t)*np.where(upper, 1, -1)
    base = envelope(t, s, eyes["eye_height"]*.5, eyes["roundness"])+eyes["eye_tip"]*t/2
    delta = (f["eye_center"]-np.r_[joint[:, 1], joint[:, 2]])*unit-base
    design = modes(t, upper)
    # Regularise the raw cubic coefficient. The public sweep is the
    # displacement at its extremum. Bound the influence of stray marks.
    ridge = .26*np.diag([1., 1., 1., (1.5*np.sqrt(3.))**2, 1.])
    weights = np.ones_like(t)
    for _ in range(6):
        left = design.T*weights
        offsets = np.linalg.solve(left@design+ridge, left@delta)
        residual = design@offsets-delta
        weights = 1./np.maximum(1., abs(residual)/.85)
    median, p90 = np.percentile(abs(residual), [50, 90])
    evidence.update(rim_median_px=round(float(median/unit), 3), rim_p90_px=round(float(p90/unit), 3))
    if median > 1.5 or p90 > eyes["eye_height"]*.25 or abs(offsets).max() > min(8., .48*eyes["eye_height"]):
        return {}
    return dict(zip(LID_KEYS, offsets.round(4).tolist()))


def _pupil(rgb, x, y, r):
    """Estimate transverse width only. A covered pole cannot give the height."""
    u = np.arange(round(x-r), round(x+r)+1)
    v = np.arange(round(y-.6*r), round(y+.6*r)+1)
    if r < 7 or u[0] < 0 or v[0] < 0 or u[-1] >= rgb.shape[1] or v[-1] >= len(rgb):
        return [], None
    patch = rgb[v[:, None], u].astype(float)
    mid = np.argmin(abs(u-x))
    band = (abs(u-x) > .50*r) & (abs(u-x) < .77*r)
    core = abs(u-x) < .19*r
    widths = []
    for line in patch[abs(v-y) <= .24*r]:
        signal = line[:, [0, 2]].max(1)
        high, low = np.median(signal[band]), np.median(signal[core])
        if high-low < 28:
            continue
        dark = signal < (high+low)*.5
        left, right = np.flatnonzero(~dark[:mid]), np.flatnonzero(~dark[mid+1:])
        if not dark[mid] or not len(left) or not len(right):
            continue
        first, last = left[-1]+1, mid+right[0]
        if abs((first+last)*.5-mid) <= .18*r:
            widths.append(int(last-first+1))
    # Require a small bright, nearly neutral spot *inside* the iris.
    gleam = ((np.hypot(u-x, v[:, None]-y) < .56*r) &
             (patch.min(2) > 135) & (np.ptp(patch, axis=2) < 70))
    angle = None
    if 0 < gleam.sum() < .12*r*r:
        j, i = np.where(gleam)
        dx, dz = u[i].mean()-x, y-v[j].mean()
        if np.hypot(dx, dz) > .12*r:
            angle = np.arctan2(dz, dx)
    return widths, angle


def _fit_pupils(rgb, f, evidence):
    r = f["iris_radius"]
    pairs = [_pupil(rgb, x, f["eye_center"], r) for x, _ in f["iris_points"]]
    rows, angles = zip(*pairs)
    evidence["pupil_rows"] = list(map(len, rows))
    if min(map(len, rows)) < 3:
        return {}
    widths = np.array(list(map(np.median, rows)))
    evidence["pupil_width_px"] = widths.tolist()
    if np.ptp(widths) > .16*r or any(np.ptp(row) > .35*r for row in rows):
        return {}
    ratio = widths.mean()/(2*r)
    if not .15 <= ratio <= .65:
        return {}
    result = dict(pupil_width_ratio=round(float(ratio), 4))
    if None not in angles:
        mean = np.exp(1j*np.asarray(angles)).mean()
        if abs(mean) > .95:
            result["pupil_glint_deg"] = round(float(np.rad2deg(np.angle(mean))), 2)
    return result


def estimate(rgb, ref, eyes, manual):
    """Infer offsets within the calibrated orbit, never alter its anchors."""
    f = ref["features_px"]
    evidence = dict(independent_acceptance=False)
    params, review = {}, []
    fixed = set(manual)
    if not fixed.intersection((*LID_KEYS, "eye_tip", "eye_width", "eye_height", "eye_z", "eye_x", "roundness")):
        detected = {}
        if (f["eye_width"] >= 30 and f["eye_ink_height"] >= 14 and
                not {"eye_x", "eye_z", "eye_width", "eye_height"}.intersection(ref.get("limited_features", ()))):
            traces = [_trace(rgb, x, sign, f) for (x, _), sign in zip(f["iris_points"], (-1, 1))]
            detected = _fit_rims(traces, ref, eyes, evidence)
        if not detected:
            review.append("lids_unobserved")
        params.update(detected)
    if not fixed.intersection((*PUPIL_KEYS, "iris_radius")):
        pupils = _fit_pupils(rgb, f, evidence)
        if not pupils:
            review.append("pupil_unobserved")
        params.update(pupils)
    return params, evidence, review
