"""CLI for deterministic signal response and the independent cold-open bench."""

from morpheion_agentkit.core import check
from morpheion_agentkit.response import Response
from morpheion_agentkit.response_case import example
from loft_payload import publish
from station import read_recipe


def guide():
    return dict(
        用法="联动 --示例 或 联动 recipe.json。可加 --明细。--工程 生成独立挡片试架。",
        输入="骨架静止空间的毫米数。信号每帧一个标量。旋转按表中次序右乘，支点平移随后相加。",
        预览="在指定骨架上用联动面板打开响应表，试算后装入副本。原动作内的其余曲线逐项核对。",
        限制="独立根骨，线性密键。延迟后插值门限，弹簧输出限幅。需另验相交、遮挡与动作观感。",
        示例=example(),
    )


def command(args, detail=False):
    args = list(args)
    build = "--工程" in args
    if build:
        args.remove("--工程")
    check(len(args) == 1, "联动需要 --示例 或本地响应表。可选 --明细、--工程")
    spec = example() if args == ["--示例"] else read_recipe(args[0])
    r = Response(spec)
    out = r.summary(detail)
    if build:
        from response_study import export

        check(
            r.start == 1 and len(r.x) == 49 and r.fps == 24 and set(r.delta) == {"FKO_左片", "FKO_右片"},
            "--工程 只生成滞后挡片试架。指定骨架请用插件或 Python 接口",
        )
        out.update(export(spec))
    out["配方"] = str(publish(spec))
    if detail:
        out["响应表"] = spec
    return out, 0


def verify():
    a, _ = command(["--示例", "--工程"])
    b, _ = command([a["配方"], "--工程"])
    check(b["复用"] and a["冷开"] == b["冷开"] and a["响应"] == b["响应"], "挡片试架或复用不同")
    return dict(a, 复用一致=True)


def desktop():
    from adaptive_desktop import run

    return run(review=("联动", example(), ("原动作", "试算", "装入", "峰帧", "撤回")))
