"""Keep big passive recipes off the socket. Requests never name a file on the host."""

import hashlib
from morpheion_core import json_io as json
import os
import re
import tempfile
from pathlib import Path

from storage import canonical
from session_client import CACHE
from morpheion_core.core import check

MAX_BYTES = 24 * 1024 * 1024
TAG = "函数配方摘要"


def path_for(key):
    check(type(key) is str and re.fullmatch("[a-f0-9]{64}", key), "函数配方摘要无效")
    folder = CACHE / "recipes"
    check(not CACHE.is_symlink() and not folder.is_symlink(), "函数件目录不能是链接")
    return folder / (key + ".json")


def published_key(value):
    """A receipt may name only the exact content address issued by this installation."""
    check(type(value) is str, "回执需要本安装生成的 recipe_file 字符串")
    key = Path(value).stem
    check(re.fullmatch("[a-f0-9]{64}", key) and str(path_for(key)) == value,
          "仅接受本安装发布的配方路径，请用本工作区的 D 码或直接给自足配方文件")
    return key


def read(key):
    path = path_for(key)
    check(not path.is_symlink() and path.is_file(), "函数配方缺失或路径无效")
    with path.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    check(
        len(data) <= MAX_BYTES and hashlib.sha256(data).hexdigest() == key,
        "函数配方内容已改变，请另存编辑稿后重新生成",
    )
    raw = json.loads(data)
    check(type(raw) is dict and "求值头模" not in raw and TAG not in raw, "不是独立试样")
    return raw


def publish(raw):
    data = canonical(raw).encode()
    check(len(data) <= MAX_BYTES, "独立试样超过 24 MiB，请拆件")
    key = hashlib.sha256(data).hexdigest()
    path = path_for(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        read(key)
        return path
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staging = Path(tmp) / "recipe.json"
        staging.write_bytes(data)
        try:
            os.link(staging, path)
        except FileExistsError:
            read(key)
    return path


def wire(recipe):
    if not isinstance(recipe, dict):
        return recipe
    check(TAG not in recipe, "配方不能包含传输字段")
    if "求值头模" not in recipe and len(canonical(recipe).encode()) > 1536 * 1024:
        return {TAG: publish(recipe).stem}
    return recipe


def restore(recipe):
    if isinstance(recipe, dict) and set(recipe) == {TAG}:
        return read(recipe[TAG])
    return recipe


def report_inputs(report, *, baseline=False, task=None):
    """A report may reference only immutable published recipes from this installation."""
    check(type(report) is dict, "需要 JSON 报告")
    if not baseline:
        check(not report.get("未过"), "报告未通过，只能复查原始输入")
    prefix = "原" if baseline else ""
    keys = ["原配方" if baseline and "原配方" in report else "配方", prefix + "控制", prefix + "绑定"]
    if task:
        keys.append(task)
    items = []
    for field in keys:
        value = report.get(field)
        check(isinstance(value, str), f"报告缺少{field}")
        items.append(read(published_key(value)))
    return items
