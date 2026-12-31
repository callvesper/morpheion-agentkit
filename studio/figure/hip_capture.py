"""Read an explicitly named material patch in a cold Blender process."""

import sys, math
from pathlib import Path
import bpy, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from local_capture import select, positions, topology
from morpheion_agentkit.bend_scene import transforms
from morpheion_agentkit.live import array
from figure.figure_guide import hip
from figure.figure_guide.guide import require, number
from storage import sha

spec, out = map(Path, sys.argv[-2:])
p = hip.read(spec)
require(
    type(p) == dict
    and set(p) == set("网格 骨架 骨盆 控制 左右属性 区域 时刻 单位毫米".split()),
    "采样配方字段错误",
)
times = p["时刻"]
scale = p["单位毫米"]
props = p["左右属性"]
require(
    type(times) == list
    and 0 < len(times) <= 4096
    and all(map(number, times))
    and all(x < y for x, y in zip(times, times[1:])),
    "须给递增时刻",
)
require(
    type(props) == list
    and len(props) == 2
    and props[0] != props[1]
    and number(scale)
    and scale > 0,
    "左右屈髋属性或单位错误",
)
c = bpy.context
mesh, rig, ctrl = [c.scene.objects[p[k]] for k in ["网格", "骨架", "控制"]]
bone = p["骨盆"]
ids = select(mesh, p["区域"])
require(len(ids) * len(times) < 4_000_000, "请缩小选区或拆段采样")
top = topology(mesh.data)
v = []
angles = []
for i, t in enumerate(times):
    c.scene.frame_set(math.floor(t), subframe=t % 1)
    xyz = positions(c, mesh, scale, top)
    dg = c.evaluated_depsgraph_get()
    if not i:
        tri = array(mesh.evaluated_get(dg).data.loop_triangles, "vertices", 3, "i")
        selected = tri[np.isin(tri, ids).all(1)]
        require(len(selected) > 0, "区域没有完整三角面")
        ids, inv = np.unique(selected, return_inverse=True)
        faces = inv.reshape(-1, 3)
    inv = np.linalg.inv(transforms(rig.evaluated_get(dg), [bone], scale)[bone])
    v.append(xyz[ids] @ inv[:3, :3].T + inv[:3, 3])
    angles.append([float(ctrl.evaluated_get(dg)[key]) for key in props])
np.savez(
    out,
    v=v,
    ids=ids,
    f=faces,
    t=times,
    angle=angles,
    model=sha(Path(bpy.data.filepath)),
)
