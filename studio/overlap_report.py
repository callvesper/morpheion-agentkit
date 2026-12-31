"""Offline summary and the existing multi-sample section viewer. No mesh retained."""

from pathlib import Path
import tempfile
import numpy as np
from morpheion_agentkit.core import check
from storage import canonical, sha
from joint_sections import run
from overlap_section import cuts


def write(target, cfg, report, tracks):
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        folder = Path(tmp)
        out = folder / "report"
        out.mkdir()
        # The audit transforms all tracks to [lateral, axial, inside] and
        # normalizes once. Preserve that registration across the straight pose.
        compare = {
            k: cfg[k]
            for k in ("名称", "姿势", "起始姿势", "偏移mm", "半径mm", "站位mm", "内褶框mm")
            if k in cfg
        }
        specs = []
        for i, ((v, f, j), s) in enumerate(zip(tracks, report["样本"], strict=True)):
            name = f"plane-{i}.npz"
            np.savez(folder / name, v=v, f=f, j=j)
            specs.append(dict(名=s["名"], 数据=name))
        compare.update(取向="固定", 横向=[0, 1, 0], 纵向=[0, 0, 1], 样本=specs)
        path = folder / "planes.json"
        path.write_text(canonical(compare))
        plates = run(path, out / "sections")
        for frame, record in enumerate(plates["逐姿"]):
            for sample, row in zip(report["样本"], record["样本"], strict=True):
                a = sample["逐姿"][frame]["各刀"]
                check(
                    [x["交点mm"] for x in a] == [x["交点mm"] for x in row["各刀"]],
                    "剖面与交段图未对齐",
                )
        raw = canonical(report)
        (out / "audit.json").write_text(raw + "\n")
        # Render only the 2D sections in the page, never ship point/weight arrays.
        radius = cfg["半径mm"]
        paths = []
        for v, faces, _ in tracks:
            frames = []
            for frame in v:
                rows = cuts(
                    frame,
                    faces,
                    dict(半径=radius, 偏移=cfg["偏移mm"]),
                    (np.zeros(3), np.eye(3), np.eye(3)),
                )
                frames.append(
                    [
                        "".join(
                            "M%.3f %.3fL%.3f %.3f" % tuple(seg.ravel()) for seg in line * [1.0, -1.0]
                        )
                        for line, _ in rows
                    ]
                )
            paths.append(frames)
        display = canonical(dict(report, 剖线=paths, 半径=radius, 内褶框=cfg.get("内褶框mm")))
        payload = display.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
        page = Path(__file__).with_name("overlap.html").read_text()
        (out / "index.html").write_text(page.replace("<!--AUDIT_DATA-->", payload))
        keys = [
            "index.html",
            "audit.json",
            "sections/STATIC_ACCEPTANCE_STATUS.json",
            "sections/sections.json",
        ]
        status = dict(
            pixel_provenance="FITTED",
            文件={key: sha(out / key) for key in keys},
            配方=report["配方摘要"],
        )
        (out / "STATIC_ACCEPTANCE_STATUS.json").write_text(canonical(status) + "\n")
        check(not target.is_symlink() and not target.exists(), "输出已存在")
        out.rename(target)
