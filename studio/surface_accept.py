"""Real command round trip. Runs outside the Blender worker and reuses its one scene."""
import resource
from time import perf_counter
from pathlib import Path
from morpheion_agentkit.core import check
from storage import atomic,digest
from session_client import CACHE,study

from loft_payload import publish
from cpp_runner import generate
from morpheion_agentkit.routes import canonical
from sculpt_cli import recall,record
from region_cli import evaluate
from cli import main


def plugin(raw):
    a,b=study(raw,"安装包试修",True)
    return a,b["进程"]


def verify():
    t=perf_counter()

    source=(Path(__file__).parent/"samples/crease.cpp").read_bytes()
    raw=generate(source,{})[0]
    dense=generate(source,{},2)[0]
    key=record(raw)
    log=[]
    def run(*args,expect=0):
        result,code=main(list(args))
        check(code==expect,f"返回 {code}，预期 {expect}。{str(result)[:220]}")
        log.append(["./cli "+" ".join(args),canonical(result)+"\n"])
        return result
    r=run("诊断",key,"--回装",expect=2)
    check(r["候选数"]==1 and r["峰"][0][1]==1399,"移位试片定位错误")
    name=r["版本"]+"/J1"
    opts=("--保持轮廓","--保持体量")
    result=run("试修",key,name,*opts)
    target=result['雕刻码']
    proof=run("复核",target,"--邻区")
    compact=log[:]
    fast=run("试修",key,"--唯一",*opts)
    pair=log[-1]
    check(fast["雕刻码"]==target and fast["覆盖"]==r["覆盖"],"短命令改变覆盖或试修结果")
    check(proof["全窗峰度"][1]<2 and proof["保护偏差mm"]==0 and abs(proof["等效厚度mm"])<5.e-5 and proof["轮廓差mm"]<5.e-5 and proof["邻区新增"]==0,"全窗或约束偏差")
    detail=run("复核",target,"--明细")
    check(detail["通过"] and detail["新增缺测"]==0,"新增缺测")
    rejected=run("试修",key,name,"--限移","0.01",expect=2)
    check(rejected["保留原件"] and not rejected['初筛合格'] and '雕刻码' not in rejected,"超限不应生成候选")
    undo=run("雕刻",target,"--撤")
    check(undo["雕刻码"]==key,"未回到原始试片")
    check(run("分层",target,"--重放")["求值逐点和三角划分一致"],"重放不一致")
    edited=run("笔刷",target,"推拉","900","2.5",".018","--保持轮廓","--保护球","1.5","-2","0","1")
    layer=edited['雕刻码']
    partial=run("分层",layer,"--撤层","1")
    check(partial["层"]==1 and partial["重放"][0]["保护点数"]>0,"局部撤回未重放其余层")
    undo2=run("雕刻",partial['雕刻码'],"--撤")
    check(undo2['雕刻码']==layer,"局部撤回后不能恢复")
    moved=run("分层",layer,"--迁移",str(publish(dense)))
    check(moved['层']==2 and all(u['保护偏差mm']==0 and u['锚偏差mm']<1.e-5 for u in moved['重放']),"换密度后锚点或保护片偏移")
    check(moved["重放"][1]["保护点数"]>partial["重放"][0]["保护点数"],"细档保护区域未重新计算")
    try:main(["试修",target,name,*opts])
    except ValueError as exc:check("版本" in str(exc),"过期原因不符")
    else:raise ValueError("过期编号未拦截")
    p,f,out=evaluate(recall(target)[0],True)
    installed,pid=plugin(raw)
    cross=installed['试修']
    check(pid==out['进程'] and digest(p.tolist())==cross['试修后点摘要'] and detail==cross["复核"],"插件与座舱试修对测不一致")
    check(cross['过期拦截'] and cross['预览只读'] and cross['撤回一致'],"插件试修、保护或撤回异常")
    check(not out["已开档"],"复验意外开档")
    report=dict(已开档=out["已开档"],进程=pid,原版=key,试修=target,两层=layer,迁移=moved,局部撤回=partial,
                限移拒绝=rejected,插件=installed,交互=compact,短命令=pair,全命令=log,秒=round(perf_counter()-t,3),
                座舱峰值MiB=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2))
    folder=CACHE/'checks'
    folder.mkdir(exist_ok=True,parents=True)
    path=folder/(digest(report)[:16]+'.json')
    atomic(path,report)
    return dict(候选=result['候选'],初筛合格=result['初筛合格'],插件试修逐点一致=True,撤回与重放=True,
                迁移层数=moved['层'],进程=pid,已开档=out['已开档'],全窗峰度=proof['全窗峰度'],证据=str(path),秒=report["秒"])
