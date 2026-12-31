"""Optional integration checks against a separately acquired, pinned Blender add-on."""
import hashlib
import io
import os
from pathlib import Path
import zipfile

from morpheion_core.core import check

REPO = "https://github.com/callvesper/morpheion-blender-addon"
RELEASE = REPO + "/releases/tag/4.5-0.0.1"
ENV = "MORPHEION_AGENTKIT_ADDON"
SHA256 = "2f5031b1e74a9669ad98b4deaf004002f229e1dcbd80910abc54218f14459a32"


# Locally verified source build with ASCII JSON support, separate from the published ZIP.
SOURCE_SHA256 = "6fdb0c3cc95e09d0e33f9b0e6b4e8b43065f06f9888806a1ea8f50de1cfcc17f"


def info():
    return dict(插件仓库=REPO, 下载=RELEASE, 侧栏联测=f"英文键联测请从插件仓库源码构建，设置 {ENV} 为主插件 ZIP 的绝对路径")


def archive():
    path = Path(os.environ.get(ENV, ""))
    check(path.is_absolute() and path.is_file() and not path.is_symlink(),
          f"此项包含 Blender 插件联测。请从 {RELEASE} 下载主插件，并设置 {ENV} 为 ZIP 的绝对路径")
    return path


def verified():
    raw = archive().read_bytes()
    check(hashlib.sha256(raw).hexdigest() in (SHA256, SOURCE_SHA256),
          f"请使用 {RELEASE} 原版或已核验的英文键源码构建包")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return {name: z.read(name) for name in z.namelist()}
