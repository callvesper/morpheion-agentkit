"""Optional integration checks against a separately acquired, pinned Blender add-on."""
import hashlib
import io
import os
from pathlib import Path
import zipfile

from morpheion_agentkit.core import check

REPO = "https://github.com/callvesper/morpheion-blender-addon"
RELEASE = REPO + "/releases/tag/4.5-0.0.1"
ENV = "MORPHEION_AGENTKIT_ADDON"
SHA256 = "2f5031b1e74a9669ad98b4deaf004002f229e1dcbd80910abc54218f14459a32"


def info():
    return dict(插件仓库=REPO, 下载=RELEASE, 侧栏联测=f"设置 {ENV} 为主插件 ZIP 的绝对路径")


def archive():
    path = Path(os.environ.get(ENV, ""))
    check(path.is_absolute() and path.is_file() and not path.is_symlink(),
          f"此项包含 Blender 插件联测。请从 {RELEASE} 下载主插件，并设置 {ENV} 为 ZIP 的绝对路径")
    return path


def verified():
    raw = archive().read_bytes()
    check(hashlib.sha256(raw).hexdigest() == SHA256, f"请使用 {RELEASE} 的原版主插件 ZIP")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        return {name: z.read(name) for name in z.namelist()}
