"""Build a scene-local shelf from explicit passive stock and audit the installed plug-in."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from morpheion_core import json_io as json
from morpheion_core.core import check
from morpheion_core.stock import decode, flip, pack, unpack_library, uv_of
from addon_reference import verified
from storage import CACHE, ROOT, atomic, canonical, digest, sha


def build_library(data):
    from session_client import locked, worker_key
    from station import read_recipe

    check(len(data) >= 1 and data.count("-") <= 1, "建库需要至少一份候选 JSON")
    parts = [part for name in data for part in unpack_library(read_recipe(name))]
    payload = pack(parts)
    verified()
    spec = dict(工具=worker_key(), 摘要=payload["摘要"])
    key = digest(spec)
    root = CACHE / "stock"
    folder = root / key[:16]

    def inspect(where):
        record = where / "readback.json"
        source = where / "library.json"
        model = where / "library.blend"
        check(all(f.is_file() and not f.is_symlink() for f in (record, model, source)), "候选库不完整")
        result = json.loads(record.read_bytes())
        check(
            result["标识"] == key
            and result["sha256"] == sha(model)
            and json.loads(source.read_bytes()) == payload
            and result["清单摘要"] == payload["摘要"]
            and result["候选数"] == len(parts)
            and [v["摘要"] for v in result["逐件"]] == [v["摘要"] for v in parts],
            "留样库与输入不符，保留已有工程",
        )
        return result

    with locked():
        check(not root.is_symlink() and not folder.is_symlink(), "候选库路径不能是链接")
        root.mkdir(exist_ok=True)
        if not folder.exists():
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                output = Path(tmp) / "out"
                output.mkdir()
                (output / "library.json").write_text(canonical(payload))
                model = output / "library.blend"
                for stage in ("构建", "回读"):
                    args = [
                        os.environ["BLENDER"],
                        "--factory-startup",
                        "-b",
                        "-Y",
                        "-t",
                        "4",
                        "--python-exit-code",
                        "1",
                    ]
                    if stage == "回读":
                        check(model.is_file() and not model.is_symlink(), "缺少候选工程")
                        args.append(str(model))
                    proc = subprocess.run(
                        [*args, "-P", str(Path(__file__).resolve()), "--", str(output), key, stage],
                        cwd=ROOT,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        timeout=900,
                        text=True,
                    )
                    if proc.returncode:
                        lines = [v[6:] for v in proc.stdout.splitlines() if v.startswith("Error:")]
                        raise ValueError(
                            "候选库" + stage + "失败 " + (lines[0] if lines else proc.stdout[-940:])
                        )
                inspect(output)
                output.rename(folder)
        result = inspect(folder)
    return dict(
        **result,
        工程=str(folder / "library.blend"),
        整库=str(folder / "library.json"),
        回读记录=str(folder / "readback.json"),
    )


def geometry(c, obj, part, side):
    from morpheion_core.continuity import self_crossings
    from morpheion_core.live import Frame, array

    mesh = decode(part)
    f = mesh["faces"]
    uv = uv_of(mesh)
    p = mesh["v"].copy()
    if side == "右":
        f, uv = flip(f, uv)
        p[:, 0] *= -1
    m = obj.data
    factor = 1000.0 * c.scene.unit_settings.scale_length
    err = np.linalg.norm(array(m.vertices, "co", 3).astype(float) * factor - p, axis=1).max()
    check(
        err < 0.001
        and [list(row.vertices) for row in m.polygons] == f
        and not obj.modifiers
        and obj["通用件摘要"] == part["摘要"],
        "点、绕序或来源改变 " + part["名称"],
    )
    ring = obj.vertex_groups.get("接口环")
    check(
        ring is not None
        and sorted(part["接口"])
        == [
            v.index for v in m.vertices if any(g.group == ring.index and g.weight == 1.0 for g in v.groups)
        ],
        "接口环改变",
    )
    if uv is not None:
        check(
            m.uv_layers.active and np.array_equal(uv, array(m.uv_layers.active.uv, "vector", 2)),
            "活动 UV 改变",
        )
    live = Frame(c)
    evaluated = live.surface(obj.name)
    hits = self_crossings(evaluated, limit=1)
    check(not hits["严格相穿对"], part["名称"] + " 在" + side + "侧的实际剖分发生相穿")
    mat = np.asarray(obj.matrix_world)
    peak = float(np.linalg.norm(evaluated["v"] - (p @ mat[:3, :3].T + factor * mat[:3, 3]), axis=1).max())
    check(peak < 0.001, "预览实际位置不同")
    return dict(
        点数=len(p),
        面数=len(f),
        接口点数=len(part["接口"]),
        活动UV=uv is not None,
        求值峰差mm=peak,
        严格相穿对=hits["严格相穿对"],
        未证实对=hits["未证实对"],
    )


def arrange(c, parts, panel, path):
    import bpy
    from mathutils import Euler

    shelf = c.scene.morpheion_agentkit_stock
    c.scene.name = "通用件 · 独立候选"
    c.scene.unit_settings.system = "METRIC"
    c.scene.unit_settings.length_unit = "MILLIMETERS"
    c.scene.unit_settings.scale_length = 1.0
    check(
        "FINISHED"
        in bpy.ops.view3d.morpheion_agentkit_stock_file(action="ADD", filepath=str(path.with_suffix(".json")))
        and len(shelf.parts) == len(parts),
        "整库导入失败",
    )
    obs = []
    size = []
    for i, part in enumerate(parts):
        shelf.index = i
        shelf.side = "左"
        check("FINISHED" in bpy.ops.view3d.morpheion_agentkit_stock(action="VIEW"), "预览失败")
        obj = c.active_object
        if part["类别"] == "足":
            obj.rotation_euler[0] = np.pi / 2
        c.view_layer.update()
        # Tilt displayed objects only. Local stock stays in the supplied coordinate system.
        p = decode(part)["v"] @ np.array(obj.matrix_world)[:3, :3].T / 1000.0
        size.append(np.ptp(p, axis=0))
        obj.location = -(p.min(0) + p.max(0)) * 0.5
        obs.append(obj)
    dx, dy, dz = np.max(size, axis=0)
    col = min(len(parts), max(1, int(np.ceil(np.sqrt(len(parts) * 1.4 * dz / max(dx, 0.0001))))))
    rows = int(np.ceil(len(parts) / col))
    step = max(dx, dz) * 0.14
    width = (dx + step) * col
    height = (dz + step) * rows
    for i, obj in enumerate(obs):
        row, j = divmod(i, col)
        obj.location.x += (j - (min(col, len(parts) - row * col) - 1) / 2) * (dx + step)
        obj.location.z += ((rows - 1) / 2 - row) * (dz + step)
    shelf.index = 0
    panel.select(c, obs[0])
    c.view_layer.update()
    for area in c.screen.areas:
        if area.type != "VIEW_3D":
            continue
        sp = area.spaces.active
        sp.overlay.show_overlays = False
        sp.shading.type = "SOLID"
        sp.shading.color_type = "SINGLE"
        sp.shading.single_color = (0.57, 0.6, 0.65)
        sp.shading.studio_light = "paint.sl"
        sp.clip_start = 0.0001
        sp.clip_end = max(20.0, width * 6.0, height * 6.0, dy * 6.0)
        view = sp.region_3d
        view.view_perspective = "ORTHO"
        view.view_rotation = Euler((np.pi / 2, 0.0, 0.0)).to_quaternion()
        view.view_location = (0.0, 0.0, 0.0)
        view.view_distance = max(width * 0.73, height * 1.44, dy, 0.01)
    c.preferences.filepaths.save_version = 0
    check(
        not path.exists() and "FINISHED" in bpy.ops.wm.save_as_mainfile(filepath=str(path), compress=True),
        "未保存候选工程",
    )


def audit(c, parts, panel, path):
    import bpy

    saved = sha(path)
    seen = {o.get("通用件摘要"): o for o in c.scene.objects}
    check(
        path.samefile(bpy.data.filepath)
        and not bpy.data.texts
        and not bpy.data.libraries
        and len(c.scene.objects) == len(seen) == len(parts)
        and len(bpy.data.scenes) == 1,
        "独立库对象、文本或外链异常",
    )
    shelf = c.scene.morpheion_agentkit_stock
    check(len(shelf.parts) == len(parts), "冷开时缺候选")
    check(
        "FINISHED"
        in bpy.ops.view3d.morpheion_agentkit_stock_file(action="ADD", filepath=str(path.with_suffix(".json")))
        and len(shelf.parts) == len(parts),
        "重复读入改变数量",
    )
    records = []
    for i, part in enumerate(parts):
        shelf.index = i
        check(panel.current(shelf) == part and shelf.kind == part["类别"], "冷开后候选不符")
        ob = seen[part["摘要"]]
        left = geometry(c, ob, part, "左")
        shelf.side = "右"
        check("FINISHED" in bpy.ops.view3d.morpheion_agentkit_stock(action="VIEW"), "右侧镜像预览失败")
        mirror = c.active_object
        right = geometry(c, mirror, part, "右")
        records.append(dict(名称=part["名称"], 类别=part["类别"], 摘要=part["摘要"], 左=left, 右=right))
        bpy.data.objects.remove(mirror, do_unlink=True)
    check(len(c.scene.objects) == len(parts) and sha(path) == saved, "冷开原件改变")
    return records


def worker():
    import bpy

    from plugin_test import installed

    start, key, stage = sys.argv[sys.argv.index("--") + 1 :]
    root = Path(start)
    source = root / "library.json"
    model = root / "library.blend"
    data = json.loads(source.read_bytes())
    parts = unpack_library(data)
    check(bpy.app.background and stage in ("构建", "回读"), "仅接受独立库复查")
    if stage == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    with installed() as kit:
        if stage == "构建":
            arrange(bpy.context, parts, kit.stock_panel, model)
        else:
            result = audit(bpy.context, parts, kit.stock_panel, model)
            atomic(
                root / "readback.json",
                dict(
                    标识=key,
                    sha256=sha(model),
                    清单摘要=data["摘要"],
                    候选数=len(parts),
                    逐件=result,
                    原件未改=True,
                    整库重读稳定=True,
                    范围="左右静止实物。严格相穿排除共顶点、擦边与共面接触。",
                ),
            )


if __name__ == "__main__":
    worker()
