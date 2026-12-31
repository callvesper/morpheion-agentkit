from morpheion_agentkit.core import check
from station import read_recipe
from loft_payload import wire
from region_cli import independent
from session_client import study

def command(args,verbose,quiet):
    check(args,"组检 独立配方 [--对照 另一配方] [--部件 名] [--邻件 名] [--层距 mm]")
    src,*flags=args
    datasets=[wire(independent(read_recipe(src)))]
    name=None
    neighbours=[]
    balls=[]
    depth=view=token=None
    sharp=False
    while flags:
        opt=flags.pop(0)
        if opt=="--对照" and flags:
            datasets.append(wire(independent(read_recipe(flags.pop(0)))))
        elif opt=='--部件' and flags and name is None:name=flags.pop(0)
        elif opt=='--邻件' and flags:neighbours.append(flags.pop(0))
        elif opt=='--层距' and flags and depth is None:depth=float(flags.pop(0))
        elif opt=='--视向' and flags and view is None:view=flags.pop(0)
        elif opt=='--查' and flags and token is None:token=flags.pop(0)
        elif opt=='--护硬边' and not sharp:sharp=True
        elif opt=='--保护球' and len(flags)>=4:balls.append([float(flags.pop(0)) for _ in range(4)])
        else:raise ValueError("无效、重复或缺值组检选项 "+opt)
    settings=dict(对象=name,邻件=neighbours,护硬边=sharp,保护球=balls,层距=depth,视向=view,查=token,明细=verbose)
    out,info=study(dict(组检配方=datasets),dict(组检=settings),quiet)
    rows=out['组检']
    risk=any(r['候选数'] or r['自交面对'] or r['覆盖']['采样不足'] or any(r.get('拓扑',{}).values()) or any(pair['交叉面对'] for pair in r.get('接触',{}).values()) or (depth and r['反向层距']['命中']<r['反向层距']['采样']) for r in rows)
    return dict(进程=info["进程"],已开档=info["已开档"],**out),2 if risk else 0
