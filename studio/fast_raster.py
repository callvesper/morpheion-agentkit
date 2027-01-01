"""CPU previews of solid, evaluated meshes. Geometry and linear base colors only."""
import numpy as np

from figure_io import number
from morpheion_core.core import check
from quickview import basis, raster


def _mesh(vertices, triangles, color):
    v, f, c = map(np.asarray, (vertices, triangles, color))
    check(v.ndim == 2 and v.shape[1] == 3 and 0 < len(v) < 2**29 and v.dtype.kind in "fiu"
          and np.isfinite(v).all(), "快照坐标无效")
    check(f.ndim == 2 and f.shape[1] == 3 and 0 < len(f) < 2**29 and f.dtype.kind in "iu"
          and 0 <= f.min() <= f.max() < len(v), "快照索引无效")
    check(c.shape == (3,) and c.dtype.kind in "fiu" and np.all((c >= 0) & (c <= 1)), "需要线性 RGB 基色")
    # Loose vertices and vertices belonging to other material groups cannot affect framing.
    used = np.zeros(len(v), dtype=bool)
    used[f] = True
    if not used.all():
        v, f = v[used], (np.cumsum(used, dtype=np.int32) - 1)[f]
    v = np.asarray(v, dtype=np.float64)
    check(np.max(np.abs(v)) < 1e30, "快照坐标过大")
    return v, np.ascontiguousarray(f, dtype=np.int32), c


def _camera(parts, frames, aspect, camera):
    if camera is None:
        low = np.min([v.min(0) for v, _, _ in parts], axis=0)
        high = np.max([v.max(0) for v, _, _ in parts], axis=0)
        center = (low + high) * 0.5
        span = 0.0
        for v, _, _ in parts:
            for axes in frames:
                x, y = np.abs((v - center) @ axes[:, :2]).max(0)
                span = max(span, 2.24 * max(x / aspect, y))
    else:
        check(isinstance(camera, dict) and set(camera) == {"center_mm", "height_mm"}, "快照机位字段无效")
        center, span = camera["center_mm"], camera["height_mm"]
        check(isinstance(center, (list, tuple)) and len(center) == 3 and all(map(number, center))
              and max(map(abs, center)) < 1e30, "快照中心坐标无效")
    check(number(span) and 1e-10 < span < 1e15, "快照视野无效")
    return np.asarray(center, dtype=float), float(span)


def _shade(buffer, ids, colors, gray, scale):
    """Camera-space soft key, fill and a grazing reflection. No cast shadows."""
    depth = buffer[:, :, 0]
    hit = np.isfinite(depth)
    x, y, z = buffer[hit, 1:].T
    key = -.56*x + .59*y + .58*z
    if gray:
        # Average the diffuse terminator over a finite light source. The
        # hard max(0, dot) kink otherwise looks like a crease on round jaws.
        radius = .18
        key = np.where(np.abs(key) < radius, (key + radius)**2 / (4*radius), key)
    key = np.clip(key, 0, 1)
    reflection = np.clip(-.315*x + .332*y + .89*z, 0, 1) ** 28
    light = .24 + .1*y + .1*z + .69*key
    glint = .105*reflection + .08*(1-z)**3
    base = np.array([.65, .67, .71], dtype=np.float32) if gray else colors[ids[hit]]
    rgb = np.clip(base * light[:, None] + glint[:, None], 0, 1)
    image = np.empty((*hit.shape, 3), dtype=np.uint8)
    image[:] = [51, 61, 76]
    image[hit] = 255 * np.power(rgb, 1/2.2) + .5
    if scale == 2:
        total = image[::2, ::2].astype(np.uint16)
        total += image[1::2, ::2]
        total += image[::2, 1::2]
        total += image[1::2, 1::2]
        image = ((total + 2) // 4).astype(np.uint8)
        hit = hit[::2, ::2] | hit[1::2, ::2] | hit[::2, 1::2] | hit[1::2, 1::2]
    return image, int(hit.sum())


def _view(parts, axes, width, height, center, span, gray):
    # Use four subpixels on typical iteration frames, bound scratch space at large sizes.
    scale = 2 if width * height <= 1024**2 else 1
    w, h = width * scale, height * scale
    step = span / h
    buffer = np.empty((h, w, 4), dtype=np.float32)
    buffer[:, :, 0] = -np.inf
    ids = np.empty((h, w), dtype=np.int32)
    clipped = False
    for i, (v, f, _) in enumerate(parts):
        p = (v - center) @ axes
        # Restrict the existing rasterizer to this part's footprint, keeping
        # the same world-space pixel centers and shared depth across all parts.
        xy = p[:, :2] / step + (w/2, h/2)
        low, high = xy.min(0), xy.max(0)
        clipped |= bool(np.any(low < 0) or np.any(high > (w, h)))
        x0, y0 = np.floor(low).clip(0, (w, h)).astype(int)
        x1, y1 = np.ceil(high).clip(0, (w, h)).astype(int)
        if x0 >= x1 or y0 >= y1:
            continue
        p[:, 0] -= (x0 + x1 - w) * step / 2
        p[:, 1] -= (y0 + y1 - h) * step / 2
        tile = raster(p, f, x1 - x0, y1 - y0, step, True)
        region = np.s_[h-y1:h-y0, x0:x1]
        visible = tile[:, :, 0] > buffer[region][:, :, 0]
        np.copyto(buffer[region], tile, where=visible[:, :, None])
        ids[region][visible] = i
    colors = np.asarray([c for _, _, c in parts], dtype=np.float32)
    image, pixels = _shade(buffer, ids, colors, gray, scale)
    return image, dict(clipped=clipped, foreground_pixels=pixels)


def render(meshes, angles, width, height, gray=False, camera=None):
    """Return RGB arrays, a reusable orthographic frame in mm, and per-view coverage."""
    check(all(type(n) is int and 64 <= n <= 2048 for n in (width, height)) and type(gray) is bool,
          "快照宽高须在 64–2048 像素之间，灰模开关须为布尔值")
    check(isinstance(angles, (list, tuple)) and 1 <= len(angles) <= 16 and
          all(isinstance(a, (list, tuple)) and len(a) == 2 and all(map(number, a))
              and abs(a[0]) <= 360 and abs(a[1]) <= 360 for a in angles), "快照机位无效")
    parts = [_mesh(v, f, c) for v, f, c in meshes]
    check(parts, "没有可绘制网格")
    frames = [basis(a) for a in angles]
    center, span = _camera(parts, frames, width / height, camera)
    images, stats = [], []
    for axes in frames:
        image, info = _view(parts, axes, width, height, center, span, gray)
        images.append(image)
        stats.append(info)
    return images, dict(center_mm=center.tolist(), height_mm=span), stats
