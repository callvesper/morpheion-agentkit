"""Standalone Blender geometry check, run in an empty scene by blend_job."""

from morpheion_core import json_io as json
import sys
from pathlib import Path

import numpy as np
from mathutils.bvhtree import BVHTree


def differences(positions, faces, reduced, zones, parents):
    """Compare changed neighborhoods rather than individual retriangulated faces.

    Nonnegative labels are original face IDs. Negative labels encode an
    entire replacement disk, -(removed vertex + 1). Exclude pairs sharing
    an original corner, including adjacent disks.
    """
    vertices = {}
    for zone, face in zip(zones, faces):
        if zone < 0:
            vertices.setdefault(int(zone), set()).update(face.tolist())

    def prepare(tri, labels):
        changed = np.flatnonzero(labels < 0)
        all_faces = tri.tolist()
        patch = tri[changed].tolist()

        def pairs(points):
            tree = BVHTree.FromPolygons(points, all_faces, all_triangles=True)
            sub = BVHTree.FromPolygons(points, patch, all_triangles=True)
            result = set()
            for a, b in sub.overlap(tree):
                i, j = int(labels[changed[a]]), int(labels[b])
                if i != j and vertices[i].isdisjoint(vertices[j] if j < 0 else faces[j]):
                    result.add((min(i, j), max(i, j)))
            return result

        return pairs

    before = prepare(faces, zones)
    after = prepare(reduced, zones[parents])
    events = {}
    gained = lost = 0
    for sample, xyz in enumerate(positions):
        points = xyz.tolist()
        old, new = before(points), after(points)
        gained += len(new - old)
        lost += len(old - new)
        for pair in sorted(old ^ new):
            for zone in pair:
                if zone < 0:
                    v = -1 - zone
                    peer = pair[1] if pair[0] == zone else pair[0]
                    other = {"对方改线原点": -1 - peer} if peer < 0 else {"对方面": peer}
                    events.setdefault(
                        v, dict(原点=v, 样本=sample, 原因="新增接触" if pair in new else "失去接触", **other)
                    )
    return dict(撤回=[events[v] for v in sorted(events)], 增加=gained, 失去=lost)


def main(folder, mode):
    with np.load(folder / "triangles.npz", allow_pickle=False) as data:
        faces = data["triangles"]
        positions = data["positions"]
        if mode == "delta":
            result = differences(positions, faces, data["reduced"], data["zones"], data["parents"])
            (folder / "delta.json").write_text(json.dumps(result))
            return
    packed = faces.tolist()
    for i, p in enumerate(positions):
        tree = BVHTree.FromPolygons(p.tolist(), packed, all_triangles=True)
        for a, b in tree.overlap(tree):
            if a < b and set(packed[a]).isdisjoint(packed[b]):
                (folder / (mode + ".json")).write_text(
                    json.dumps(dict(异常=f"样本 {i} 出现非邻接三角相交 {a}, {b}"))
                )
                return
    (folder / (mode + ".json")).write_text(json.dumps(dict(自交抽检姿势=len(positions))))


if __name__ == "__main__":
    main(Path(sys.argv[-2]), sys.argv[-1])
