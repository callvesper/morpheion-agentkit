"""Shared recipe and evidence handling. No search path or character defaults."""

import json
import tempfile
from contextlib import contextmanager
from pathlib import Path

import numpy as np
from morpheion_agentkit.core import check
from storage import canonical, sha

JOINTS = "肩 肘 腕 髋 膝 踝 指尖 食指根 中指根 小指根"


def number(x):
    return (
        isinstance(x, (int, float, np.integer, np.floating))
        and not isinstance(x, bool)
        and np.isfinite(float(x))
    )


def label(x):
    check(
        isinstance(x, str) and 0 < len(x.strip()) <= 64 and x == x.strip() and x.isprintable(),
        "名称或分组须为非空短文本",
    )
    return x


def keys(row, allowed):
    check(isinstance(row, dict), "需要 JSON 对象")
    check(
        not set(row).difference(allowed.split()),
        "参数未识别 " + str(sorted(set(row).difference(allowed.split()))),
    )


def parse(path):
    """Decode with unique keys. Callers must still canonicalize or digest the payload."""
    def pairs(items):
        values = dict(items)
        check(len(values) == len(items), "JSON 字段重复")
        return values

    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=pairs)


def read(path):
    obj = parse(path)
    canonical(obj)
    return obj


def save(path, content):
    path.write_text(canonical(content) + "\n", encoding="utf-8")


@contextmanager
def output(dest):
    check(
        dest.parent.is_dir() and not dest.exists() and not dest.is_symlink(),
        "请在已有路径下指定新目录",
    )
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        work = Path(td)
        yield work
        check(not dest.exists() and not dest.is_symlink(), "输出位置已占用")
        work.rename(dest)


def publish(dest, result, template, extra=None):
    save(dest / "result.json", result)
    file = Path(__file__).with_name({"全身对标":"body", "曲线对标":"curves", "局部保护":"protect"}[template] + ".html")
    html = file.read_text(encoding="utf-8")
    html = html.replace("/*STYLE*/", file.with_name("figure.css").read_text("utf-8"))
    check(html.count("<!--DATA-->") == 1, "缺少报告模板")
    payload = canonical(result).replace("<", r"\u003c").replace("&", r"\u0026")
    (dest / "index.html").write_text(html.replace("<!--DATA-->", payload), encoding="utf-8")
    files = {x.name: sha(x) for x in dest.iterdir() if x.is_file()}
    save(
        dest / "STATIC_ACCEPTANCE_STATUS.json",
        dict(pixel_provenance="FITTED", 文件=files, **(extra or {})),
    )


def samples(path, options="", row_options=""):
    cfg = read(path)
    keys(cfg, "当前 参照 " + options)
    check(type(cfg["参照"]) is list and 1 <= len(cfg["参照"]) <= 80, "给出 1 至 80 份参照")
    names = set()
    result = []
    for i, spec in enumerate([cfg["当前"], *cfg["参照"]]):
        if isinstance(spec, str):
            q = path.parent / spec
            row = read(q)
            base = q.parent
            source = sha(q)
        else:
            row, base, source = spec, path.parent, None
        keys(
            row,
            "名称 分组 类别 说明 关节 标高 数据 数据摘要 单位 锚高 中线 量形 来源 "
            + row_options,
        )
        name = label(row["名称"])
        check(name not in names, "重名样本 " + name)
        names.add(name)
        info = dict(
            名称=name,
            分组=label(row.get("分组", name)),
            类别=label(row.get("类别", "当前" if not i else "参照")),
            单位=label(row.get("单位", "mm")),
        )
        if row.get("说明"):
            check(isinstance(row["说明"], str) and len(row["说明"]) <= 400, "样本说明过长")
            info["说明"] = row["说明"]
        if source:
            info["配方摘要"] = source
        if "来源" in row:
            info["来源"] = row["来源"]
        check(
            not ("量形" in row and ("锚高" in row or "数据" in row)),
            "已有量形与网格输入不可混用",
        )
        if "关节" in row:
            check(
                isinstance(row["关节"], dict) and 0 < len(row["关节"]) <= 2, "每份样本至多两侧"
            )
            for side, pts in row["关节"].items():
                check(side in ("左", "右"), "侧别须为左或右")
                keys(pts, JOINTS)
                for v in pts.values():
                    check(
                        isinstance(v, list) and len(v) == 3 and all(map(number, v)),
                        "关节必须为有限三维点",
                    )
        if "中线" in row:
            check(number(row["中线"]), "中线须为数值")
        if "锚高" in row:
            a = row["锚高"]
            check(
                "数据" in row
                and type(a) is list
                and len(a) == 3
                and all(map(number, a))
                and a[0] > a[1] > a[2],
                "胸腰臀锚高错误",
            )
        if "数据" in row:
            origin = base / row["数据"]
            mark = sha(origin)
            check("数据摘要" not in row or mark == row["数据摘要"], "数据摘要不同 " + name)
            info["数据摘要"] = mark
        result.append((row, base, info))
    return cfg, result


def mesh(row, base, info):
    path = base / row["数据"]
    with np.load(path, allow_pickle=False) as z:
        v, f = np.asarray(z["v"]), np.asarray(z["f"])
    check(
        v.ndim == 2 and v.shape[1] == 3 and v.dtype.kind in "fiu" and np.isfinite(v).all(),
        "需要有限点阵",
    )
    check(
        f.ndim == 2
        and f.shape[1] == 3
        and f.size
        and f.dtype.kind in "iu"
        and f.min() >= 0
        and f.max() < len(v),
        "三角面无效",
    )
    check(sha(path) == info["数据摘要"], "读取期间面数据已变化")
    return v.astype(float), f.astype(np.int64)
