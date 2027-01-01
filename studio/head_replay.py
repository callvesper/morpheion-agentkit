"""Prepare recorded brush locations on a newly proportioned portrait.

The old 1 mm witness remains mandatory unless the caller explicitly asks us
to follow the same material vertex. Even then the old stroke must first be
valid on its own predecessor. All strokes still go through replay_tail.
"""
import copy

import numpy as np

from morpheion_core import surface_brush as brush
from morpheion_core.atelier import component
from morpheion_core.core import check, risk
from morpheion_core.loft import build


class AnchorFailure(ValueError):
    def __init__(self, info, reason):
        self.info = info
        super().__init__(f"第 {info['layer']} 层重放失败，{reason}")


def _local_check(before, after, k, radius):
    """Reject a changed chart, a collapsed patch or a reversed contact."""
    p, q = before["v"], after["v"]
    faces = before["f"]
    check(p.shape == q.shape and np.array_equal(faces, after["f"]), "三角连接已变，请重新选点")
    zone = (np.linalg.norm(p - p[k], axis=1) <= radius) | (np.linalg.norm(q - q[k], axis=1) <= radius)
    patch = faces[zone[faces].any(axis=1)]
    check(len(patch) > 0, "原锚点没有可复核的邻面")
    stats = risk(p, q, patch)
    lo, hi = stats["面积倍率"]
    check(not stats["翻面或垂直"] and lo >= .4 and hi <= 2.5, "落点邻面翻转或伸缩过大，请重新选点")


def prepare(original, edited, active, reanchor):
    """Return independently validated candidate pens, never mutate either input."""
    from sculpt_cli import current
    source = component(original)["形体"]
    target = component(edited)["形体"]
    old = source["修形"]
    new = target["修形"]
    check(old[active+1:] == new[active+1:], "重放层与原件不一致")
    if reanchor:
        check(source["函数面"] == target["函数面"] and source.get("立耳") == target.get("立耳")
              and old[:active] == new[:active], "重定位仅适用于原头坯、原采样与原耳廓")
    moved = []
    receipts = []
    for index, saved in enumerate(old[active+1:], active + 1):
        info = dict(layer=index + 1)
        try:
            pen = copy.deepcopy(saved)
            mesh = build(dict(target, 修形=new[:active+1]+moved))[0]
            if reanchor:
                prev = build(dict(source, 修形=old[:index]))[0]
                k, _ = brush.resolve(prev, saved)
                check(type(pen["定位"]) is int and pen["定位"] == k and
                      pen["拓扑"] == brush.topology(mesh), "重定位需要相同头面点序和三角连接")
                check(pen["约束笔"] in ("平滑", "重塑") and not pen.get("对称"),
                      "仅可重定位单侧平滑或重塑笔，其余笔请撤回后重新定位")
                _local_check(prev, mesh, k, pen["半径"])
                if "face_guard" in pen:
                    from repair_cli import face_focus
                    pen["face_guard"] = face_focus(current(edited), pen["face_region"])[1]
                pen["锚点mm"] = mesh["v"][k].round(8).tolist()
            pos = saved["定位"]
            if type(pos) is int and 0 <= pos < len(mesh["v"]):
                gap = float(np.linalg.norm(mesh["v"][pos] - np.asarray(saved["锚点mm"])))
                info.update(vertex_index=pos, prior_anchor_gap_mm=round(gap, 7),
                            anchor_limit_mm=min(1., .15 * saved["半径"]))
            brush.resolve(mesh, pen)
            moved.append(pen)
            info.pop("layer")  # replay_tail reports this index as model_layer.
            receipts.append(dict(**info, reanchored=reanchor))
        except ValueError as exc:
            raise AnchorFailure(info, exc) from exc
    return moved, receipts


def refusal(exc, parent):
    note = "请先调整比例，再在新表面定位。"
    if isinstance(exc, AnchorFailure):
        if exc.info.get("prior_anchor_gap_mm", 0) > exc.info.get("anchor_limit_mm", 0):
            note += "同头坯改比例后可用 --reanchor 复核并跟随原材料点。"
        details = dict(replay_failure=exc.info)
    else:
        details = exc.rejection(parent)
    return {**details, "保留原件": True, "resume_sculpt_id": parent, "提示": [str(exc)],
            "error_code": "STROKE_REPLAY_REJECTED", "recovery": note}
