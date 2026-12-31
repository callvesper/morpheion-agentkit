"""Cold-open a new portable study inside isolated Blender processes only."""

from morpheion_core import json_io as json
import os
import subprocess
import tempfile
from pathlib import Path

from morpheion_core.core import check
from addon_reference import verified
from storage import CACHE, ROOT, canonical, digest, sha


def export_study(kind, recipe, script, verify):
    from session_client import locked, worker_key

    verified()
    key = digest(dict(程序=worker_key(), 类型=kind, 输入=recipe))
    slug = Path(script).stem.removesuffix("_study")
    root = CACHE / (slug + "-study")
    dest = root / key[:20]
    payload = canonical(recipe)

    def inspect(d):
        files = [d / (slug + ext) for ext in (".json", ".blend")] + [d / "readback.json"]
        check(all(p.is_file() and not p.is_symlink() for p in files), "工程文件不完整")
        rec = json.loads(files[2].read_bytes())
        check(
            files[0].read_text() == payload and rec["标识"] == key and sha(files[1]) == rec["sha256"],
            "工程或输入不同，保留已有文件",
        )
        verify(rec)
        return rec

    with locked():
        check(not root.is_symlink() and not dest.is_symlink(), "工程路径异常")
        root.mkdir(exist_ok=True)
        reused = dest.exists()
        if not reused:
            with tempfile.TemporaryDirectory(dir=root) as temp:
                paths = Path(temp)
                folder = paths / "samples"
                folder.mkdir()
                data = folder / (slug + ".json")
                data.write_text(payload)
                model = data.with_suffix(".blend")
                for step in ("构建", "复开"):
                    command = [
                        os.environ["BLENDER"],
                        "--factory-startup",
                        "-b",
                        "-Y",
                        "-t",
                        "4",
                        "--python-exit-code",
                        "1",
                    ]
                    if step == "复开":
                        check(model.is_file() and not model.is_symlink(), "缺少新建工程")
                        command.append(str(model))
                    command.extend(["-P", str(Path(script).resolve()), "--", str(data), step, key])
                    env = dict(
                        os.environ,
                        HOME=temp,
                        XDG_CONFIG_HOME=str(paths / "config"),
                        XDG_CACHE_HOME=str(paths / "cache"),
                        TMPDIR=temp,
                        OPENBLAS_NUM_THREADS="1",
                    )
                    proc = subprocess.run(
                        command,
                        env=env,
                        cwd=ROOT,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        timeout=900,
                        text=True,
                    )
                    check(not proc.returncode, kind + step + "失败 " + proc.stdout[-1300:])
                inspect(folder)
                folder.rename(dest)
        result = inspect(dest)
    return dict(
        工程=str(dest / (slug + ".blend")), 回读记录=str(dest / "readback.json"), 复用=reused, 冷开=result
    )


def run_study(create, cold, *, draw=None):
    """Build or re-open the named study. Each caller owns its checks."""
    import sys
    import bpy
    from plugin_test import installed
    from storage import atomic

    arg, mode, key = sys.argv[sys.argv.index("--") + 1:]
    src = Path(arg)
    doc = json.loads(src.read_bytes())
    model = src.with_suffix(".blend")
    modes = ("构建", "复开", "出图") if draw else ("构建", "复开")
    check(bpy.app.background and mode in modes, "请从座舱调用复验")
    if mode == "构建":
        bpy.ops.wm.read_factory_settings(use_empty=True)
    else:
        check(model.samefile(bpy.data.filepath), "复开工程不同")
    with installed() as kit:
        if mode == "构建":
            create(bpy.context, kit, doc, model)
        elif mode == "出图":
            draw(bpy.context, kit, doc, model, Path(key))
        else:
            atomic(src.parent / "readback.json", dict(cold(bpy.context, kit, doc, model), 标识=key))
