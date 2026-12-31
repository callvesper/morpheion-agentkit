"""Live cloth allowance on an explicit moving surface."""


from morpheion_agentkit.allowance import Plan
from morpheion_agentkit.allowance_case import example
from morpheion_agentkit.core import check
from interpose_cli import file_run, verify_copy
from loft_payload import publish
from station import read_recipe


def guide():
    return dict(
        用法="适衣 --示例 [--联片] [--工程]，适衣 table.json，适衣 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="适衣自测、适衣复验 [--联片] [--桌面]",
        联片="给出主片以外同行缝合的裁片名列表，沿面传递作用。空列表允许单管沿自身合缝传递。未选片和固定行仍锁定。",
        定义="在原有裁片的保护行外，对受压的采样点增加穿着余量。半径由静止材料距离确定，时间半窗以帧计。",
        支撑="指定承载网格，表面朝外。可指定其他邻件，放量后与其相交会拦截。邻件本身不移动。",
        保护="仅限本地静止裁片或线性绝对键，可保留间帧补样、改摆和之前的动作。另存、冷开实测再单撤。",
        限制="点距测量限定在探距和采样时刻内，另查实际三角面相交。未覆盖任意时刻、整面最小净距或完全包埋。",
    )


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        return file_run(args, family="allowance"), 0
    joined = "--联片" in args
    if joined:
        check(
            args in (["--示例", "--联片"], ["--示例", "--联片", "--工程"], ["--示例", "--工程", "--联片"]),
            "联片示例请用 适衣 --示例 --联片 [--工程]",
        )
        args = [a for a in args if a != "--联片"]
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 适衣")
    doc = example(joined=joined) if args[0] == "--示例" else read_recipe(args[0])
    check(
        type(doc) is dict and set(doc) == {"对象", "配方"} and type(doc["对象"]) is str and doc["对象"],
        "请指定对象和配方",
    )
    p = Plan(doc["配方"])
    info = dict(
        适衣表=str(publish(doc)),
        目标=doc["对象"],
        裁片=p.panel,
        保护行=p.template.keep,
        时刻=len(p.times) if p.times else 1,
        输入=p.digest,
    )
    if p.joined is not None:
        info["联片"] = [p.panel, *p.joined]
    if detail:
        info["配方"] = doc
    if len(args) > 1:
        if joined:
            from allowance_join_study import export
        else:
            from allowance_study import export

        info.update(export(doc))
    return info, 0


def verify(joined=False):
    return verify_copy(command, "适衣", *(["--联片"] if joined else []))


def desktop(joined=False):
    from adaptive_desktop import run

    return run(
        review=(
            "联片" if joined else "适衣",
            example(joined=joined),
            ("原片", "试算", "装入", "复测", "峰帧", "单撤", "手调"),
        )
    )
