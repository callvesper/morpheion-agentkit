"""One empty Blender worker per workbench install. No model path in the protocol."""
from contextlib import contextmanager
import os, subprocess, sys, tempfile, time
from morpheion_core import json_io as json
from file_lock import exclusive
from pathlib import Path
from storage import ROOT,CACHE,sha,digest
from morpheion_core import bridge
from morpheion_core.core import check


def worker_key():
    files=sorted(ROOT.glob('*.py'))+sorted((ROOT/'morpheion_core').glob('*.py'))
    return digest([(str(x.relative_to(ROOT)),sha(x)) for x in files])


@contextmanager
def locked():
    CACHE.mkdir(exist_ok=True)
    check(not CACHE.is_symlink(),'缓存目录不可为链接')
    with exclusive(CACHE/'worker.lock'):
        yield


def isolated():
    return not sys.platform.startswith("linux") or os.getenv("MORPHEION_AGENTKIT_ISOLATED") == "1"


def run_once(message):
    """One bounded request, no persistent process, no local socket."""
    with tempfile.TemporaryDirectory(dir=CACHE) as td:
        folder = Path(td)
        data = json.dumps(message, ensure_ascii=False, allow_nan=False).encode()
        check(len(data) <= bridge.MAX_PACKET, "请求超出 12 MiB")
        (folder/"request.json").write_bytes(data)
        argv = [os.environ["BLENDER"], "--factory-startup", "-b", "-Y", "-t", "8",
                "--python-exit-code", "1", "-P", str(ROOT/"worker.py"), "--", str(folder)]
        with (folder/"run.log").open("wb") as log:
            proc = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
            try:
                proc.wait(timeout=900)
            except BaseException:
                proc.kill()
                proc.wait()
                raise
        if proc.returncode:
            raise ValueError(f"Blender 独立求值失败，退出码 {proc.returncode} " + (folder/"run.log").read_bytes()[-1200:].decode(errors="replace"))
        reply = folder/"reply.json"
        check(reply.stat().st_size <= bridge.MAX_PACKET, "报告超出 12 MiB")
        result = json.loads(reply.read_bytes())
        check(result["pid"] == proc.pid and result["v"] == bridge.VERSION and
              result["code"] == message["code"] and result["mode"] == "空场景" and
              not result["loads"] and not result["blocked"], "独立求值身份或回位异常")
        return result


def discover():
    addr=bridge.address(ROOT,False)
    try:r=bridge.request(addr,'status',timeout=5)
    except (ConnectionRefusedError,FileNotFoundError):return None
    check(r['mode']=='空场景' and r['v']==bridge.VERSION and r['loads']==0,'后台身份不符')
    return r


def display(r):
    return dict(进程=r['pid'],方式=r['mode'],已开档=r['loads'],累计请求=r['calls'],Blender=r['blender'],需要恢复=r['blocked'])


def start():
    log=CACHE/'blender.log'
    check(not log.is_symlink(),'日志不可为链接')
    binary=Path(os.environ['BLENDER']).resolve()
    check(binary.is_file(),'请用 BLENDER 指定 Blender 可执行文件')
    argv=[str(binary),'--factory-startup','-b','-Y','-t','8','--python-exit-code','1','-P',str(ROOT/'worker.py')]
    with log.open('wb') as f:
        process=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,cwd=ROOT)
    deadline=time.monotonic()+100
    while process.poll() is None:
        r=discover()
        if r:
            check(r['pid']==process.pid,'后台身份改变')
            return r
        if time.monotonic()>deadline:
            process.terminate()
            process.wait(timeout=10)
            raise ValueError('独立后台启动超时，见 '+str(log))
        time.sleep(.1)
    raise ValueError('独立后台启动失败 '+log.read_text(errors='replace')[-600:])


def lifecycle(action):
    with locked():
        if isolated():
            if action == "开始":
                r = run_once(dict(v=bridge.VERSION, op="status", code=worker_key()))
                return dict(后台=None, 状态="独立进程自检完成，已退出", Blender=r["blender"], 启动次数=1)
            return dict(后台=None, 状态="按次启动，无常驻后台", 启动次数=0)
        r=discover()
        if action=="状态":return dict(后台=display(r) if r else None,启动次数=0)
        if action=="开始":return dict(**display(r or start()),启动次数=int(not r))
        if action=="结束" and not r:return dict(状态="未启动",启动次数=0)
        check(r is not None,'尚未启动独立后台')
        op={'结束':'stop','刷新工具':'refresh'}[action]
        a=bridge.request(bridge.address(ROOT,False),op,code=worker_key())
        check(a['pid']==r['pid'] and not a['loads'],'后台身份改变')
        return dict(状态='已结束独立后台' if op=='stop' else '已刷新',**display(a))


def progress(*args):print("MORPHEION_AGENTKIT",*args,file=sys.stderr,flush=True)


def study(recipe,mode,quiet=False,previous=None):
    from loft_payload import wire
    with locked():
        then=time.monotonic()
        if isolated():
            result = run_once(dict(v=bridge.VERSION, op="study", recipe=wire(recipe),
                                   previous=wire(previous), mode=mode, code=worker_key()))
            check(result["report"]["回位"], "空场景验证失败")
            return result["report"], dict(**display(result), 启动次数=1, 本次开档=0, 独立进程已退出=True,
                                          请求秒=round(time.monotonic()-then,3))
        active=discover()
        r=active or start()
        setup=time.monotonic()-then
        check(not r['blocked'],'独立场景未回位，请结束后台后复验')
        check(r['code']==worker_key(),'工具已更新，请先运行 ./cli refresh')
        t=time.monotonic()
        result=bridge.request(bridge.address(ROOT,False),'study',progress=None if quiet else progress,
                              recipe=wire(recipe),previous=wire(previous),mode=mode,code=r['code'])
        check(result['pid']==r['pid'] and result['loads']==0 and result['report']['回位'] and not result['blocked'],'空场景验证失败')
        return result['report'],dict(**display(result),启动次数=int(not active),本次开档=0,请求秒=round(time.monotonic()-t,3),启动含开档秒=round(setup,3))
