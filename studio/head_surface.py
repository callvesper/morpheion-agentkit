"""Measure editable portrait blanks in mm, before adding facial relief or ears."""
import numpy as np

from morpheion_core.continuity import project
from morpheion_core.head_profile import blank_lift, compact_face
from morpheion_core import jaw_check
from morpheion_core.projection import bounds, rays
from morpheion_core.shape_check import measure
from portrait_gauge import border_edges
from head_guidance import crown_arch

SAG_LIMIT = .10
OBLIQUE_LIMIT = .45
TURN_LIMITS = (-3, 20)
SILHOUETTE_LIMITS = {12: .10, 20: .15}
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


def chin_silhouette(p, tri, height):
    """Measure each outer jaw envelope in the quick-view orthographic projection.

    Inputs in world mm. height(z) maps a nominal facial station to the generated
    face. Register the start to the actual free chin so a change in jaw length
    or chin length does not move the first chord onto the neck. The two spans
    are fixed vertical distances, and signed sag is horizontal in the image.
    """
    # Keep the registration window local even on a very short face. The upper
    # probe lies below the nose, with an extra 10 mm for the longest chord.
    step = .25
    x, y, z = p.T
    chin = (abs(x) < 12) & (y < -54)
    if not chin.any():
        return {}
    bottom = float(z[chin].min())
    top = float(height(109))
    if not np.isfinite([bottom, top]).all() or not 12 <= top-bottom <= 110:
        return {}
    grid = np.arange(np.ceil((bottom + 1.) / step)*step, top + 10 + step/2, step)
    # Clip only by height before finding the outer envelope. Filtering by
    # Y first would incorrectly accept hidden surfaces behind the neck.
    h = z[tri]
    faces = tri[(h.max(axis=1) >= grid[0]) & (h.min(axis=1) <= grid[-1])]
    a, b, c = faces.T
    za, zb, zc = z[a], z[b], z[c]
    cos, sin = np.cos(np.deg2rad(40)), np.sin(np.deg2rad(40))
    result = {}
    for side, name in ((1, "X"), (-1, "-X")):
        # -40 degrees puts +X on the right, +40 puts -X on the left.
        u = side*cos*x - sin*y
        front = (u[b]-u[a])*(zc-za) > (u[c]-u[a])*(zb-za)
        i, j = border_edges(faces[front]).T
        keep = (z[i] != z[j]) & (np.maximum(u[i], u[j]) > 0)
        i, j = i[keep], j[keep]
        if not len(i):
            return {}
        # Evaluate the triangle envelope, independent of pixels and shading.
        n = np.arange(len(grid))
        curve = np.empty(len(grid))
        xyz = np.empty((len(grid), 3))
        # Severely folded meshes can have many silhouette edges. Bound
        # temporary memory even when every second triangle changes sign.
        batch = max(1, 500_000 // len(i))
        for start in range(0, len(grid), batch):
            rows = slice(start, start + batch)
            t = (grid[rows, None] - z[i]) / (z[j] - z[i])
            hit = (t >= 0) & (t <= 1)
            proj = np.where(hit, u[i] + t*(u[j]-u[i]), -np.inf)
            k = proj.argmax(axis=1)
            r = np.arange(len(k))
            curve[rows] = proj[r, k]
            xyz[rows] = p[i[k]] + t[r, k, None]*(p[j[k]] - p[i[k]])
        valid = np.isfinite(curve) & (xyz[:, 1] < -38)
        missing = np.r_[0, np.cumsum(~valid)]
        spans = []
        for span in (12, 20):
            r = int(span / (2*step))
            centres = n[(n >= r) & (n < len(grid)-r) & (grid <= top)]
            idx = centres[missing[centres+r+1] == missing[centres-r]]
            record = dict(span_mm=span, samples=len(idx), missing=len(centres)-len(idx))
            if len(idx):
                earlier, mid, later = curve[idx-r], curve[idx], curve[idx+r]
                sag = .5*(earlier + later) - mid
                best = sag.argmax()
                turn = np.degrees(np.arctan2(later-mid, span/2)
                                  - np.arctan2(mid-earlier, span/2))
                record.update(sag_mm=round(max(0., float(sag[best])), 6),
                              signed_sag_mm=round(float(sag[best]), 6),
                              at_mm=xyz[idx[best]].round(4).tolist(),
                              turn_deg=round(float(turn[best]), 4))
            spans.append(record)
        result[name] = spans
    return result


def _vault_arc(p, tri, azimuth, half_spans):
    """Radial trace in an orthographic plane from the occiput to the crown.

    Rotate the posterior axis toward either temple. Nearly vertical tangents
    that a top-down probe would miss remain ordinary ray intersections.
    """
    angle = np.deg2rad(azimuth)
    x, y, z = p.T
    uv = np.column_stack((x*np.sin(angle) + (y-8)*np.cos(angle), z-170))

    def cross(u, v):
        return u[..., 0]*v[..., 1] - u[..., 1]*v[..., 0]

    a, b, c = uv[tri].transpose(1, 0, 2)
    front = cross(b-a, c-a) > 0
    # On a closed mesh both ends of each silhouette edge also touch the
    # back. Cull interior faces, discarding any cut edges this introduces.
    back = np.zeros(len(p), bool)
    back[tri[~front]] = True
    i, j = border_edges(tri[front & (back[tri].sum(axis=1) >= 2)]).T
    keep = back[i] & back[j]
    i, j = i[keep], j[keep]
    if not len(i):
        return None
    # Margins on both ends leave room for the longer chord. Use the outer
    # envelope, never the first internal layer of a partially obscured arc.
    theta = np.arange(-18., 113., .125)
    rays_2d = np.column_stack((np.cos(np.deg2rad(theta)), np.sin(np.deg2rad(theta))))
    xyz = np.empty((len(theta), 3))
    radii = np.empty(len(theta))
    a, b = uv[i], uv[j]
    batch = max(1, 300_000 // len(i))
    for start in range(0, len(theta), batch):
        rows = slice(start, start+batch)
        d = rays_2d[rows, None, :]
        den = cross(d, b-a)
        with np.errstate(divide="ignore", invalid="ignore"):
            t = cross(a, d)/den
            dist = np.where((t >= -1.e-9) & (t <= 1+1.e-9), cross(a, b)/den, -np.inf)
        k = dist.argmax(axis=1)
        n = np.arange(len(k))
        radii[rows] = dist[n, k]
        if not np.isfinite(radii[rows]).all() or np.min(radii[rows]) < 30:
            return None
        xyz[rows] = p[i[k]] + t[n, k, None]*(p[j[k]]-p[i[k]])
    profile = rays_2d*radii[:, None]
    lengths = np.linalg.norm(np.diff(profile, axis=0), axis=1)
    if np.any((lengths > 1) | (lengths <= 0)):
        return None  # Do not bridge gaps or jumps to another surface.
    s = np.r_[0., lengths.cumsum()]
    step = .25
    padding = int(max(half_spans)/step)
    grid = np.arange(0., s[-1], step)
    ray_angles = np.interp(grid, s, theta)
    centres = np.flatnonzero((ray_angles >= -1) & (ray_angles <= 85))
    if not len(centres) or centres[0] < padding or centres[-1]+padding >= len(grid):
        return None
    line = np.column_stack([np.interp(grid, s, axis) for axis in profile.T])
    row = dict(azimuth_deg=azimuth, samples=len(centres), peak_deg=[], median_deg=[], at_mm=[])
    for half in half_spans:
        k = int(half/step)
        left = line[centres] - line[centres-k]
        right = line[centres+k] - line[centres]
        turns = np.degrees(np.arctan2(abs(cross(left, right)), np.sum(left*right, axis=1)))
        pos = grid[centres[turns.argmax()]]
        row["peak_deg"].append(round(float(turns.max()), 3))
        row["median_deg"].append(round(float(np.median(turns)), 3))
        row["at_mm"].append([round(float(np.interp(pos, s, axis)), 2) for axis in xyz.T])
    return row


def vault_outline(p, tri):
    """Flag concentrated turning at two scales for review without scoring style."""
    report = dict(half_span_mm=[5, 10], review_deg=[7, 14], review_ratio=2.5,
                  views=[], missing_views_deg=[], review_views_deg=[])
    for angle in (0, 45, -45):
        row = _vault_arc(p, tri, angle, report["half_span_mm"])
        if row is None:
            report["missing_views_deg"].append(angle)
            continue
        report["views"].append(row)
        if all(peak > max(limit, report["review_ratio"]*median)
               for peak, median, limit in zip(row["peak_deg"], row["median_deg"], report["review_deg"])):
            report["review_views_deg"].append(angle)
    return report


def _chin_profile(p, tri, height, first):
    """Project the free contour and the clipped horizontal rulers separately."""
    a, b, c = p[tri].transpose(1, 0, 2)
    edges = border_edges(tri[np.cross(b-a, c-a)[:, 1] < 0])
    a, b = p[edges].transpose(1, 0, 2)
    roof = height(60) + 60
    cutoff = -24

    def across(axis, level):
        # Test Y at the actual crossing. A segment midpoint can lie on
        # either side of the clip even when the crossing does not.
        hit = (a[:, axis] < level) != (b[:, axis] < level)
        start = a[hit]
        delta = b[hit] - start
        t = (level - start[:, axis])/delta[:, axis]
        q = start + t[:, None]*delta
        return q[(q[:, 1] <= cutoff) & (q[:, 2] < roof), 2-axis]

    # Only real silhouette edges support the 3 mm tangents. At the same
    # X the cut plane can also intersect the throat and the base of the neck.
    z = np.array([min(across(0, x), default=np.nan) for x in range(-39, 40)])
    missing = int(np.isnan(z).sum())
    turns = None
    if not missing:
        slope = np.degrees(np.arctan2(z[3:]-z[:-3], 3))
        bend = slope[3:]-slope[:-3]
        turns = np.round([bend.min(), bend.max()], 3).tolist()

    # An extremum of the clipped profile is either a projected contour
    # or an intersection with Y=-24. Use a side ray per side at the same
    # deformed height. Keep the original 39 mm guard against neck hits.
    widths, clipped = {}, {}
    for station in (70, 80, 90):
        x = across(2, height(station))
        sides = []
        used_cut = False
        for sign, axis in ((1, "X"), (-1, "-X")):
            outer = max(sign*x, default=0.)
            cut = first(axis, cutoff, station)
            if cut is not None and cut > max(39., outer):
                outer = cut
                used_cut = True
            if outer > 0:
                sides.append(outer)
        widths[station] = round(sum(sides), 3) if len(sides) == 2 else None
        if used_cut and len(sides) == 2:
            clipped[str(station)] = widths[station]
    return turns, missing, widths, clipped


def inspect_blank(p, tri, params):
    """Combine moving bilateral probes with the side-jaw jump test."""
    boxes = bounds(p, tri)

    def height(z):
        return float(z + blank_lift(z, params))

    def first(axis, a, z):
        d = float(rays(p, tri, axis, np.array([[a, height(z)]]), boxes)[0])
        return d if np.isfinite(d) and d > 25 else None

    # Compact front diagonals follow their two landmarks. Side probes,
    # oblique chords and tangent spacing retain fixed physical spans.
    compact = compact_face(params)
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
                        low, high = (height(h-6), height(h+6)) if compact else (z-6, z+6)
                        lines.append([a-6*sign, low, a+6*sign, high])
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
    turns, missing_columns, chin_widths, clipped = _chin_profile(p, tri, height, first)
    missing_widths = [h for h, width in chin_widths.items() if width is None]
    if (missing_columns or missing_widths or not turns
            or turns[0] < TURN_LIMITS[0] or turns[1] > TURN_LIMITS[1]):
        failed.append("chin")

    silhouette = chin_silhouette(p, tri, height)
    for axis in axes:
        cuts = silhouette.get(axis, [])
        if not cuts or any(row["missing"] or not row["samples"] for row in cuts):
            failed.append("silhouette_" + axis)
            continue
        for cut in cuts:
            cut["limit_mm"] = SILHOUETTE_LIMITS[cut["span_mm"]]
            cut["exceeded"] = cut["sag_mm"] > cut["limit_mm"]
        # A shallow isolated shoulder is a style choice. Corroborate a
        # reversal at two scales before refusing the otherwise valid blank.
        if all(cut["exceeded"] for cut in cuts):
            failed.append("silhouette_" + axis)
    arch = crown_arch(p, tri, boxes)
    if arch["missing"]:
        failed.append("crown_arch")
    vault = vault_outline(p, tri)
    if vault["missing_views_deg"]:
        failed.append("vault_outline")
    jaw = list(jaw_check.inspect(p, tri, params=params).values())
    if not all(row["通过"] for row in jaw):
        failed.append("jaw")
    peaks = [row["峰值"] for row in jaw if row["峰值"] is not None]
    return dict(
        jaw_width_mm=round(sum(widths), 3) if None not in widths else None,
        chin_width_mm=chin_widths[70], chin_turn_deg=turns,
        chin_turn_limits_deg=list(TURN_LIMITS), missing_chin_columns=missing_columns,
        missing_chin_widths_mm=missing_widths, clipped_widths_mm=clipped,
        line_count=2*sum(len(offsets)*len(levels) for offsets, levels in (FRONT, SIDE)),
        missing_lines=sum(row["missing"] for row in groups.values()),
        sag_limit_mm=SAG_LIMIT, bulge_ratio_limit=1, lines=groups,
        oblique_chin=oblique, oblique_limit_mm=OBLIQUE_LIMIT,
        chin_silhouette=silhouette, vault_outline=vault, crown_arch=arch,
        jaw_metrics=["position_mm", "tangent_deg", "curvature_per_mm"],
        jaw_limits=jaw_check.LIMITS.tolist(), jaw_shift_mm=jaw[0].get("jaw_shift_mm", 0),
        jaw_peak=np.max(peaks, axis=0).tolist() if peaks else None,
        jaw_samples=sum(row["采样点向"] for row in jaw),
        unmeasured_jaw_samples=sum(row["缺测点向"] for row in jaw),
        jaw_single_line_exceedances=sum(row["单线超限点向"] for row in jaw),
        failed=failed,
    )
