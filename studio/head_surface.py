"""Measure editable portrait blanks in mm, before adding facial relief or ears."""
import numpy as np

from morpheion_core.continuity import project
from morpheion_core.head_profile import blank_lift
from morpheion_core import jaw_check
from morpheion_core.projection import bounds, rays
from morpheion_core.shape_check import measure
from portrait_gauge import chin_profile

SAG_LIMIT = .10
OBLIQUE_LIMIT = .45
TURN_LIMITS = (-3, 20)
FRONT = ((.52, .60, .68, .74), (85, 92, 99))
SIDE = ((8, 12, 16, 20, 24, 28), (86, 94))


def _section(p, tri, boxes, axis, lines):
    """Check both the hollow and the opposite failure, a bulging jaw shelf."""
    spec = dict(方向=axis, 线=lines, 量="弦凹", 上下限=[0, SAG_LIMIT])
    report = measure(p, tri, spec, boxes)
    valid, arches = [], []
    for row in report["分线"]:
        if "首交mm" not in row:
            continue
        h = np.array(row["首交mm"])
        if h.min() <= (45 if axis == "-Y" else 10):
            continue  # A ray may reach the neck below the free chin.
        valid.append(row)
        # Use the physical chord for the .02/mm * half-span² cheek envelope.
        # Projecting onto the chord normal accounts for foreshortening.
        a, b, c, d = row["线"]
        span = np.hypot(c-a, d-b)
        chord = np.hypot(span, h[-1]-h[0])
        bulge = (h - np.linspace(h[0], h[-1], len(h))).max() * span/chord
        arches.append(bulge / (.02 * (chord/2)**2))
    result = dict(axis=axis, missing=len(lines)-len(valid))
    if valid:
        peak = max(valid, key=lambda row: row["读数mm"])
        result.update(sag_mm=max(0., peak["读数mm"]), at_mm=peak["峰位mm"],
                      bulge_ratio=round(float(max(arches)), 6))
    return result


def _chin_oblique(p, tri, side, lift):
    """Normal sag across the diagonal saddle missed by the axial cheek cuts.

    Rotate each side towards the camera. A chord on a silhouette or reaching
    the neck is not a measurement of the chin. Keep the same physical spans
    across both mesh densities, independently of the quick-view lighting.
    """
    from quickview import basis

    axes = basis((side*40, 0))
    origin = np.array([side*16, -75, 78+lift])
    grid = np.arange(-29., 29.1, .5)
    q = (p-origin) @ axes
    q[:, 2] *= -1
    depth, _ = project(q, tri, grid, grid)
    u, v = np.meshgrid(grid, grid)
    points = np.stack([u, v, -depth], axis=2) @ axes.T + origin
    x, y, z = points.transpose(2, 0, 1)
    # Keep a 7 mm guard so the shifted endpoints cannot wrap across the grid.
    mask = ((np.abs(u) < 22) & (np.abs(v) < 22) & (y < -54)
            & (side*x > 5) & (side*x < 28) & (z >= 68+lift) & (z <= 90+lift))
    du, dv = np.gradient(depth, .5)
    normal = 1/np.sqrt(1+du*du+dv*dv)
    peak = np.full_like(depth, -np.inf)
    valid = mask & np.isfinite(normal)
    for i, j in ((0,12), (5,11), (8,8), (11,5), (12,0), (11,-5), (8,-8), (5,-11)):
        a = np.roll(depth, (i, j), (0, 1))
        b = np.roll(depth, (-i, -j), (0, 1))
        valid &= np.maximum(abs(a-depth), abs(b-depth)) < 6.5
        peak = np.maximum(peak, (depth - .5*(a+b))*normal)
    result = dict(samples=int(valid.sum()), excluded=int((mask & ~valid).sum()))
    if valid.any():
        k = np.unravel_index(np.where(valid, peak, -np.inf).argmax(), depth.shape)
        result.update(sag_mm=round(max(0., float(peak[k])), 6), at_mm=points[k].round(4).tolist())
    return result


def inspect_blank(p, tri, params):
    """Combine moving bilateral probes with the station's fixed side-jaw jump test."""
    boxes = bounds(p, tri)

    def height(z):
        return float(z + blank_lift(z, params))

    def first(axis, a, z):
        d = float(rays(p, tri, axis, np.array([[a, height(z)]]), boxes)[0])
        return d if np.isfinite(d) and d > 25 else None

    # Follow actual geometry. Move the centres, keep all physical spans fixed.
    axes = ("X", "-X")
    widths = [first(axis, -40, 95) for axis in axes]
    depth = first("-Y", 0, 88)
    groups = {}
    for sign, axis, width in zip((1, -1), axes, widths):
        for label, direction, origin, grid in (
            ("front", "-Y", width, FRONT), ("side", axis, depth, SIDE)
        ):
            key = label + "_" + axis
            offsets, levels = grid
            if origin is None:
                groups[key] = dict(axis=direction, missing=len(offsets)*len(levels))
                continue
            lines = []
            for x in offsets:
                for h in levels:
                    z = height(h)
                    if label == "front":
                        a = sign*x*width
                        lines.append([a-6*sign, z-6, a+6*sign, z+6])
                    else:
                        y = x-depth
                        lines.append([y, z-8, y, z+8])
            groups[key] = _section(p, tri, boxes, direction, lines)

    failed = [key for key, row in groups.items()
              if row["missing"] or row["sag_mm"] > SAG_LIMIT or row["bulge_ratio"] > 1]
    oblique = {axis: _chin_oblique(p, tri, sign, height(78)-78)
               for sign, axis in zip((1, -1), axes)}
    for axis, row in oblique.items():
        if not row["samples"] or row["sag_mm"] > OBLIQUE_LIMIT:
            failed.append("oblique_" + axis)
    # Register the contour vertically without rescaling the 3 mm tangent spacing.
    chin = chin_profile(p - [0, 0, height(60)-60], tri, cutoff=-24)
    turns = chin.get("转角范围度")
    missing_widths = [int(h) for h, width in chin["宽mm"].items() if width is None]
    if (chin["缺测列"] or missing_widths or not turns
            or turns[0] < TURN_LIMITS[0] or turns[1] > TURN_LIMITS[1]):
        failed.append("chin")

    jaw = list(jaw_check.inspect(p, tri).values())
    if not all(row["通过"] for row in jaw):
        failed.append("jaw")
    peaks = [row["峰值"] for row in jaw if row["峰值"] is not None]
    return dict(
        jaw_width_mm=round(sum(widths), 3) if None not in widths else None,
        chin_width_mm=chin["宽mm"]["70"], chin_turn_deg=turns,
        chin_turn_limits_deg=list(TURN_LIMITS), missing_chin_columns=chin["缺测列"],
        missing_chin_widths_mm=missing_widths,
        line_count=2*sum(len(offsets)*len(levels) for offsets, levels in (FRONT, SIDE)),
        missing_lines=sum(row["missing"] for row in groups.values()),
        sag_limit_mm=SAG_LIMIT, bulge_ratio_limit=1, lines=groups,
        oblique_chin=oblique, oblique_limit_mm=OBLIQUE_LIMIT,
        jaw_metrics=["position_mm", "tangent_deg", "curvature_per_mm"],
        jaw_limits=jaw_check.LIMITS.tolist(),
        jaw_peak=np.max(peaks, axis=0).tolist() if peaks else None,
        jaw_samples=sum(row["采样点向"] for row in jaw),
        unmeasured_jaw_samples=sum(row["缺测点向"] for row in jaw),
        jaw_single_line_exceedances=sum(row["单线超限点向"] for row in jaw),
        failed=failed,
    )
