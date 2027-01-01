"""Resolve one explicit model reference. Never follow a path supplied by an envelope."""

import hashlib
import re

from loft_payload import published_key, read
from morpheion_core.core import check
from storage import canonical


_ID = re.compile(r"D[0-9a-f]{20}")
_HANDLES = {"标识", "雕刻码", "函数生成", "配方文件"}
_FAILED = ("错误", "error_code", "未过", "回装未过", "回装提示", "保留原件", "保留原稿",
           "resume_sculpt_id", "replay_failure", "output_failure", "clipped", "issues_found")
_RETRY = "回执失败或被拦截。请改用上次成功的 model_id、sculpt_id 或配方文件"


def is_id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _success(row):
    code = row.get("退出码", 0)
    check(type(code) is int and code == 0 and row.get("拦截", False) is False
          and row.get("通过", True) is True and row.get("verified", True) is True
          and not any(row.get(k) for k in _FAILED), _RETRY)


def _passive(raw):
    check(type(raw) is dict and not (_HANDLES | {"结果", "退出码", "复测码", "复查码"}).intersection(raw)
          and ("部件" in raw or "函数面" in raw), "缓存未指向独立模型，不能从配方继续引用回执，请重新生成")
    return raw


def registered(key):
    from sculpt_cli import recall

    check(is_id(key), "无效 model_id 或 sculpt_id，请提供本安装返回的完整 D 码")
    raw, parent = recall(key)
    return _passive(raw), key, parent


def resolve(data):
    """Return the passive model, optional history key and parent. Accept one DSH wrapper."""
    check(type(data) is dict, "需要 JSON 配方、成功回执或本安装的 D 码")
    envelope = "结果" in data
    if not envelope and {"复查码", "复测码"}.intersection(data):
        # Keep region reports on the versioned region registry, including
        # reports which also expose the file used to render the region.
        check(not {"雕刻码", "标识", "函数生成"}.intersection(data), "区域码和模型编号不可混用")
        _success(data)
        return data, None, None
    if not envelope and "退出码" not in data and not _HANDLES.intersection(data) and not any(k in data for k in _FAILED):
        return data, None, None
    _success(data)
    rows = [data]
    if envelope:
        inner = data.get("结果")
        check("退出码" in data and type(inner) is dict and "结果" not in inner,
              "需要成功的 DSH 回执及 model_results，或直接给 model_id")
        _success(inner)
        rows.append(inner)
    # A successful --recipe may be returned directly in a non-truncated DSH envelope.
    if not any(_HANDLES.intersection(row) for row in rows):
        if envelope and (type(inner.get("部件")) is list or "函数面" in inner):
            return _passive(inner), None, None
        raise ValueError("回执缺少 model_id、sculpt_id 或 function_generation.recipe_file，请给原始配方")
    ids, recipes = set(), set()
    for row in rows:
        for field in ("雕刻码", "标识"):
            if field in row:
                check(is_id(row[field]), "无效 model_id 或 sculpt_id，请提供本安装返回的完整 D 码")
                ids.add(row[field])
        if "配方文件" in row:
            recipes.add(published_key(row["配方文件"]))
        if "函数生成" in row:
            info = row["函数生成"]
            check(type(info) is dict, "函数结果缺少有效的 function_generation")
            _success(info)
            check(not info.get("提示"), _RETRY)
            if "配方文件" in info:
                recipes.add(published_key(info["配方文件"]))
    check(not rows[-1].get("提示"), _RETRY)
    check(len(ids) <= 1 and len(recipes) <= 1, "回执中的模型引用不一致，请提供单个成功的 D 码")
    if ids:
        raw, key, parent = registered(ids.pop())
        if recipes:
            check(hashlib.sha256(canonical(raw).encode()).hexdigest() in recipes,
                  "回执中的模型编号与配方不匹配，请提供单个成功的 D 码")
        return raw, key, parent
    check(recipes, "函数结果缺少配方，请使用成功回执的 function_generation.recipe_file")
    return _passive(read(recipes.pop())), None, None


def _load(arg):
    from station import read_recipe

    return registered(arg) if is_id(arg) else resolve(read_recipe(arg))


def read_model(arg):
    """Keep regular loft, assembly and specialty recipes untouched."""
    return _load(arg)[0]


def read_sculpt(arg):
    from region_cli import independent

    raw, key, parent = _load(arg)
    return (raw if key else independent(raw)), key, parent
