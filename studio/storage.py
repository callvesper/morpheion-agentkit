"""File formats and cache owned by the generic workbench, independent of any project."""
from pathlib import Path
import hashlib, os, tempfile
from morpheion_core import json_io as json

ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'.work'


def sha(p):
    with p.open("rb") as fp:
        return hashlib.file_digest(fp,"sha256").hexdigest()


def view_page(template, marker, obj):
    """Embed the same ASCII keys as on disk. Restore view labels only in JS."""
    import json as stdlib

    names = {}

    def collect(x):
        if isinstance(x, dict):
            for key, value in x.items():
                wire = json.field(key)
                if wire is not None and wire != key:
                    names[wire] = key
                collect(value)
        elif isinstance(x, (tuple, list)):
            for value in x:
                collect(value)

    collect(obj)
    def safe(text):
        return text.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")

    # Use a Map, not property assignment, for user-provided object names.
    mapping = safe(stdlib.dumps(sorted(names.items()), ensure_ascii=False))
    js = """const viewNames = new Map(%s);
function restoreFields(x) {
    if (Array.isArray(x)) return x.map(restoreFields);
    if (x === null || typeof x !== 'object') return x;
    return Object.fromEntries(Object.entries(x).flatMap(([k,v]) => k === "$named"
        ? v.map(([name, value]) => [name, restoreFields(value)])
        : [[viewNames.get(k) ?? k, restoreFields(v)]]));
}""" % mapping
    if template.count(marker) != 1 or template.count("/*VIEW_FIELDS*/") != 1:
        raise ValueError("Unexpected view template")
    # One substitution pass so text values cannot introduce template markers.
    import re
    values = {marker: safe(canonical(obj)), "/*VIEW_FIELDS*/": js}
    return re.sub("|".join(map(re.escape, values)), lambda m: values[m[0]], template)


def canonical(obj):
    return json.public_dumps(obj,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(',',':'))


def digest(obj):
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def atomic(path,obj):
    if path.is_symlink() or path.parent.is_symlink():raise ValueError("拒绝写入链接")
    with tempfile.TemporaryDirectory(dir=path.parent) as d:
        tmp=Path(d)/path.name
        with tmp.open("w") as f:
            f.write(json.public_dumps(obj,ensure_ascii=False,allow_nan=False,indent=2)+"\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
