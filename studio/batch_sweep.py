"""Factorial control test. Hold geometry, projection, handles and inspection window fixed."""

import numpy as np
from batch_accept import sheet, pen, gauges
from morpheion_agentkit.surface import handles
from morpheion_agentkit.function_mesh import load
from morpheion_agentkit.loft import brush_for
from morpheion_agentkit.banding import compare
from morpheion_agentkit.patch_distance import connected
from morpheion_agentkit.core import check


def run(verbose=False):
    n = 81
    raw = sheet(n)
    mesh = load(raw["形体"]["函数面"])[0]
    p, f = mesh["v"], mesh["f"]
    original = pen(n)
    idx = [v["定位"] for v in original["控点"]]
    # Measure spill outside the original union of 10 mm Euclidean discs.
    zone = np.linalg.norm(p[:, None] - p[None, idx], axis=-1).min(1) > 10.00001
    brush = brush_for(mesh, original)
    rows = []
    for local, poly in ((False, False), (True, False), (False, True), (True, True)):
        trial = mesh.copy()
        if local:
            trial["_distance"] = connected(mesh)
        trial["_round_patch"] = poly
        for radius in (5.0, 8.0, 10.0, 12.0, 15.0, 20.0):
            # Single handle. No overlap from the other three can bias the
            # comparison of two points at the same distance from the centre.
            single = brush_for(mesh, dict(控点=[dict(定位=n * n // 2, 位移=[0.0, 0.0, 1.0])], 半径=radius))
            _, q = handles(trial, single)
            radial = q[:, 2].reshape(n, n)
            v1, v2 = radial[40, 50], radial[46, 48]
            params = dict(brush, 半径=radius)
            result, model = handles(trial, params)
            check(result["最大目标误差mm"] < 1.0e-6, "多点试验未达位")
            for gain in (1.0, 0.5, 0.25):
                # Linear handle interpolation. Verify this assumption below.
                values = p + gain * (model - p)
                if gain != 1 and radius == 10.0:
                    ctrl = dict(控点=[dict(定位=k, 位移=[0.0, 0.0, gain]) for k in idx], 半径=radius)
                    _, actual = handles(trial, brush_for(mesh, ctrl))
                    check(abs(actual - values).max() < 1e-9, "推量不满足线性缩放")
                r = compare(values, f, gauges(), (p, f))[0]
                peak = max(r[k]["新增"]["峰值度每mm"] for k in ("横带", "竖带"))
                rows.append(
                    dict(
                        计距="面片" if local else "沿边",
                        衰减="平方距离五次" if poly else "原曲线",
                        半径mm=radius,
                        控点位移mm=gain,
                        单点轴斜5mm=np.round([v1 * gain, v2 * gain], 7).tolist(),
                        四点窄带度每mm=peak,
                        四点单位推量窄带=round(peak / gain, 5),
                        原范围外峰移mm=round(float(abs(values[zone, 2]).max()), 7),
                        四点峰移mm=round(float(abs(values[:, 2]).max()), 7),
                    )
                )
    return dict(
        组数=len(rows),
        范围="离线平面，同一81×81底面、标尺和四个目标。等距点在单点笔上独立测，外溢相对原10毫米圆域。",
        分组=rows if verbose else [a for a in rows if a["半径mm"] == 10 and a["控点位移mm"] == 1],
    )
