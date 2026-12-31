"""Start a neutral project explicitly. No scanning or selecting an existing model."""

from pathlib import Path
from morpheion_core import json_io as json
from morpheion_core.core import check
from morpheion_core.workflow import GROUPS, STAGES, guide
from station import read_recipe

USAGE = "init [general | character] [--new project-dir | --manifest progress.json | --done STAGE ...] [--verbose]"
LEGACY_NOTE = "使用座舱起稿列出的阶段名。头壳不含眼球、口腔。"


def help_init():
    return dict(用法=USAGE, stages=STAGES, 角色="init character --verbose", **guide(verbose=True))


def command(args, verbose=False):
    workflow = None
    if args and args[0] in GROUPS:
        workflow, *args = args
    if not args:
        return guide(verbose=verbose, workflow=workflow), 0
    flag, *values = args
    if flag == "--已有" and values:
        return guide(values, verbose, workflow), 0
    if flag == "--清单" and len(values) == 1:
        doc = read_recipe(values[0])
        check(type(doc) is dict and type(doc.get("已有")) is list, "清单需给已有数组")
        saved = doc.get("workflow")
        if "workflow" in doc:
            check(type(saved) is str and saved in GROUPS, "清单 workflow 需为 general 或 character")
        elif doc.get("说明") == LEGACY_NOTE:
            saved = "character"
        check(not workflow or not saved or workflow == saved, "指定流程与清单不符")
        return guide(doc["已有"], verbose, saved or workflow), 0
    if flag == "--新建" and len(values) == 1:
        folder = Path(values[0]).absolute()
        check(
            not folder.exists() and not folder.is_symlink(), "只新建空目录，已有项目请用 --manifest 或 --done"
        )
        workflow = workflow or "general"
        result = guide(verbose=verbose, workflow=workflow)
        folder.mkdir()
        for name in ("references", "body" if workflow == "character" else "models", "reviews", "records"):
            (folder / name).mkdir()
        p = folder / "progress.json"
        p.write_text(
            json.dumps(
                dict(workflow=workflow, 已有=[], 说明="用 init " + workflow + " --verbose 查看阶段名。"),
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        return dict(目录=str(folder), 进度清单=str(p), **result), 0
    raise ValueError(USAGE)
