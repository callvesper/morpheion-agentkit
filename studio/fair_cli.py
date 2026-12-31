"""Explicit inputs only. Keep model registration and pose controls outside the solver."""

from pathlib import Path

import figure_io as io
import numpy as np
from morpheion_agentkit.core import check
from morpheion_agentkit.fair_patch import fair
from storage import sha

USAGE = "detail --surface recipe.json [--trial] [--output new-dir] | --check"


def command(args):
    if args == ["--核对"]:
        import unittest

        import fair_test

        suite = unittest.defaultTestLoader.loadTestsFromModule(fair_test)
        test = unittest.TextTestRunner(verbosity=0).run(suite)
        check(test.wasSuccessful(), "曲面试片复验失败")
        return {"用例": test.testsRun}, 0
    check(args, USAGE)
    path = Path(args[0])
    flags = args[1:]
    trial = flags[:1] == ["--试算"]
    if trial:
        flags = flags[1:]
    check(not flags or len(flags) == 2 and flags[0] == "--输出", USAGE)
    spec = io.read(path)
    io.keys(
        spec,
        "当前 参照 横窗 纵窗 深度窗 视向 步距mm 控点距mm 差分步数 保护点 限移mm 保形 参照权重",
    )
    check({"当前", "参照", "横窗", "纵窗", "深度窗", "限移mm"} <= spec.keys(), USAGE)
    source = {}

    def load(key):
        file = spec[key]
        check(
            type(file) is str and file.endswith(".npz"),
            "当前及参照应为已配准的毫米 NPZ",
        )
        source[key] = sha(path.parent / file)
        return io.mesh({"数据": file}, path.parent, {"数据摘要": source[key]})

    v, f = load("当前")
    ref, rf = load("参照")
    w, status = fair(v, f, ref, rf, spec)
    result = {
        "来源": source,
        "指标": ["三阶差分均方根mm", "与参照平滑二阶差分差值均方根mm"],
        **status,
    }
    if flags:
        with io.output(Path(flags[1])) as folder:
            if trial:
                np.savez_compressed(folder / "trial.npz", v=w, f=f)
                result["试形摘要"] = sha(folder / "trial.npz")
            io.save(folder / "result.json", result)
            io.save(folder / "recipe.json", spec)
    return result, 0
