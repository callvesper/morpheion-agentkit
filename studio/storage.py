"""File formats and cache owned by the generic workbench, independent of any project."""
from pathlib import Path
import hashlib,json,os,tempfile

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'.work'


def sha(p):
    with p.open("rb") as fp:
        return hashlib.file_digest(fp,"sha256").hexdigest()


def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':'))


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


def atomic(path,obj):
    if path.is_symlink() or path.parent.is_symlink():raise ValueError("拒绝写入链接")
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        tmp=Path(d)/path.name
        with tmp.open("w") as f:
            f.write(json.dumps(obj,ensure_ascii=False,allow_nan=False,indent=2)+"\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
