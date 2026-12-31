"""Blender subprocess entry for one read-only geometry preview."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fast_capture import collect
from morpheion_core.core import check


def main():
    model, target = map(Path, sys.argv[sys.argv.index("--") + 1:])
    check(bpy.app.background and not bpy.context.preferences.filepaths.use_scripts_auto_execute
          and bpy.data.filepath and model.samefile(bpy.data.filepath) and not target.exists(),
          "Expected a fresh, read-only Blender process")
    meshes, meta = collect(bpy.context.scene)
    from environment_probe import device_probe
    meta["runtime_devices"] = device_probe()
    meta["autoexec_blocked"] = bool(bpy.app.autoexec_fail)
    meta["colors"] = [color for _, _, color in meshes]
    arrays = {}
    for i, (vertices, triangles, _) in enumerate(meshes):
        arrays[f"v{i}"] = vertices
        arrays[f"f{i}"] = triangles
    with target.open("xb") as stream:
        np.savez(stream, meta=json.dumps(meta, allow_nan=False), **arrays)


if __name__ == "__main__":
    main()
