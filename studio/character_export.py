"""Passive numerical transfer into two isolated Blender processes."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import numpy as np

from morpheion_core.core import check
from storage import sha


def _write(parts, measurements, pose, path):
    # Store only the moving part of each key. No pickles or executable objects.
    meta = dict(parts=[], pose=pose, rings={})
    data = {}
    for side in ("L","R"):
        meta["rings"]["eye_"+side] = measurements["eyes"][side]["seam_ids"]
    meta["rings"]["mouth"] = measurements["mouth"]["seam_ids"]
    for i,p in enumerate(parts):
        prefix = f"p{i}_"
        colors = np.asarray(p["colors"],float)
        check(colors.ndim==2 and colors.shape[1]==3 and np.isfinite(colors).all(),"无效颜色")
        keys = list(p["shapes"])
        meta["parts"].append(dict(name=p["name"],colors=colors.tolist(),keys=keys))
        data[prefix+"p"] = np.asarray(p["v"],np.float32)*.001
        data[prefix+"s"] = np.asarray([len(f) for f in p["f"]],np.int32)
        data[prefix+"f"] = np.fromiter((v for f in p["f"] for v in f),np.int32)
        data[prefix+"m"] = np.asarray(p["materials"],np.int32)
        for k,name in enumerate(keys):
            v = np.asarray(p["shapes"][name],np.float32)*.001
            ids = np.flatnonzero((v!=data[prefix+"p"]).any(1))
            data[prefix+str(k)+"i"] = ids
            data[prefix+str(k)+"v"] = v[ids]
    np.savez(path,manifest=json.dumps(meta,allow_nan=False),**data)


def _call(work, phase, glb):
    from runtime_paths import resolve
    env = dict(os.environ, HOME=str(work), XDG_CACHE_HOME=str(work), XDG_CONFIG_HOME=str(work),
               BLENDER_USER_SCRIPTS=str(work/"scripts"), BLENDER_USER_CONFIG=str(work/"settings"),
               PYTHONDONTWRITEBYTECODE="1", TMPDIR=str(work), OPENBLAS_NUM_THREADS="1")
    driver = Path(__file__).resolve().with_name("character_blender.py")
    args = [env.get("BLENDER") or resolve()[0],"--factory-startup","-b","--disable-autoexec","-t","4",
            "--python-exit-code","1","-P",str(driver),"--",phase,str(work),str(int(glb))]
    path = work/(phase+".json")
    log = work/(phase+".log")
    with log.open("xb") as stream, subprocess.Popen(args,cwd=work,env=env,stdin=subprocess.DEVNULL,
                                                    stdout=stream,stderr=subprocess.STDOUT) as proc:
        try:
            proc.wait(timeout=300)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            raise ValueError("角色回装超时，未发布工程") from exc
    if proc.returncode or not path.is_file():
        raise ValueError("角色回装失败 "+phase+" "+log.read_bytes()[-900:].decode("utf8","replace"))
    receipt = json.loads(path.read_bytes())
    check(receipt["pid"]==proc.pid and receipt["phase"]==phase, "Blender 冷开进程记录不符")
    return receipt["result"]


def export(parts, measurements, pose, folder, glb=False):
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        work = Path(tmp)
        _write(parts,measurements,pose,work/"geometry.npz")
        before = _call(work,"write",glb)
        digest = sha(work/"character.blend")
        after = _call(work,"read",False)
        check(before["geometry"]==after["geometry"] and before["pose"]==after["pose"]
              and sha(work/"character.blend")==digest, "冷开前后几何、形态键或工程摘要不符")
        files = {"character.blend":digest}
        if glb:
            obj = work/"character.glb"
            with obj.open("rb") as stream:
                check(stream.read(8)==b"glTF\x02\x00\x00\x00" and
                      int.from_bytes(stream.read(4),"little")==obj.stat().st_size,"GLB 交付不完整")
            files[obj.name] = sha(obj)
        for name in files:
            os.link(work/name,folder/name)
    return dict(cold_processes=2,files=files,verified=True,**after)
