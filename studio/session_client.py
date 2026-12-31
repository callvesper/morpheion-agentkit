"""Lazy empty-scene workers, reusable inside one compatible runtime."""
from contextlib import contextmanager, ExitStack
from contextvars import ContextVar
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
def locked(*, wait=False):
    CACHE.mkdir(exist_ok=True)
    check(not CACHE.is_symlink(),'缓存目录不可为链接')
    with exclusive(CACHE/'worker.lock', wait=wait):
        yield


def isolated():
    return not sys.platform.startswith("linux") or os.getenv("MORPHEION_AGENTKIT_ISOLATED") == "1"


_current = ContextVar("blender_command", default=None)


class PrivateWorker:
    """A single CLI operation can need several evaluations in the same process.

    stdin carries one-byte wakeups and EOF. The inherited pipe has no public
    address. Each bounded JSON response is published by atomic rename.
    """
    def __init__(self, resources):
        self.resources = resources
        self.proc = None

    def start(self):
        self.folder = Path(self.resources.enter_context(tempfile.TemporaryDirectory(dir=CACHE)))
        log = self.resources.enter_context((self.folder / "run.log").open("wb"))
        argv = [os.environ["BLENDER"], "--factory-startup", "-b", "-Y", "-t", "8",
                "--python-exit-code", "1", "-P", str(ROOT / "worker.py"), "--", str(self.folder)]
        self.proc = subprocess.Popen(argv, cwd=ROOT, stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT)
        self.resources.callback(self.close)

    def close(self):
        try:
            self.proc.stdin.close()
        except BrokenPipeError:
            pass
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        if self.proc.returncode and sys.exc_info()[0] is None:
            raise bridge.WorkerError("WORKER_EXITED", f"独立求值进程未正常退出 {self.proc.returncode}")

    def request(self, message):
        data = json.dumps(message, ensure_ascii=False, allow_nan=False).encode()
        check(len(data) <= bridge.MAX_PACKET, "请求超出 12 MiB")
        if self.proc is None:
            self.start()
        (self.folder / "request.json").write_bytes(data)
        reply = self.folder / "reply.json"
        try:
            self.proc.stdin.write(b"R")
            self.proc.stdin.flush()
        except BrokenPipeError as exc:
            raise bridge.WorkerError("WORKER_EXITED", "独立求值进程已退出，未重放") from exc
        deadline = time.monotonic() + 900
        while not reply.exists():
            if self.proc.poll() is not None:
                with (self.folder / "run.log").open("rb") as log:
                    log.seek(max(0, log.seek(0, os.SEEK_END) - 1200))
                    tail = log.read().decode(errors="replace")
                raise bridge.WorkerError("WORKER_EXITED", f"独立求值进程退出 {self.proc.returncode} {tail}")
            if time.monotonic() >= deadline:
                raise bridge.WorkerError("WORKER_TIMEOUT", "独立求值超时，未重放")
            time.sleep(0.01)
        check(reply.stat().st_size <= bridge.MAX_PACKET, "报告超出 12 MiB")
        result = json.loads(reply.read_bytes())
        reply.unlink()
        check(result["pid"] == self.proc.pid and result["v"] == bridge.VERSION and
              result["code"] == message["code"] and result["mode"] == "空场景" and
              not result["loads"] and not result["blocked"], "独立求值身份或回位异常")
        return result


@contextmanager
def command_scope():
    """Allocate no Blender process until the first study request."""
    if not isolated() or _current.get() is not None:
        yield
        return
    with ExitStack() as resources:
        token = _current.set(PrivateWorker(resources))
        try:
            yield
        finally:
            _current.reset(token)


def run_once(message):
    with ExitStack() as resources:
        return PrivateWorker(resources).request(message)


def discover():
    addr=bridge.address(ROOT,False)
    try:
        r = bridge.request(addr, "status", timeout=5)
    except (ConnectionRefusedError, FileNotFoundError):
        return None
    check(r['mode']=='空场景' and r['v']==bridge.VERSION and r['loads']==0,'后台身份不符')
    return r


def display(r):
    return dict(进程=r['pid'],方式=r['mode'],已开档=r['loads'],累计请求=r['calls'],Blender=r['blender'],需要恢复=r['blocked'])


def start():
    address = bridge.address(ROOT, False)
    log = CACHE / (Path(address).stem + ".log")
    check(not log.is_symlink(),'日志不可为链接')
    binary=Path(os.environ['BLENDER']).resolve()
    check(binary.is_file(),'请用 BLENDER 指定 Blender 可执行文件')
    argv=[str(binary),'--factory-startup','-b','-Y','-t','8','--python-exit-code','1','-P',str(ROOT/'worker.py')]
    with log.open('wb') as f:
        process=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,start_new_session=True,cwd=ROOT)
    deadline=time.monotonic()+100
    try:
        return wait_started(process, deadline, log)
    except BaseException:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        raise


def wait_started(process, deadline, log):
    while process.poll() is None:
        r=discover()
        if r:
            check(r['pid']==process.pid,'后台身份改变')
            return r
        if time.monotonic()>deadline:
            raise bridge.WorkerError("WORKER_START_TIMEOUT", '独立后台启动超时，见 '+str(log))
        time.sleep(.1)
    raise bridge.WorkerError("WORKER_START_FAILED", '独立后台启动失败 '+log.read_text(errors='replace')[-600:])


def _environment(info, worker=None):
    from environment_probe import cached_environment, userns_preflight

    recent = (worker or {}).get("runtime_environment") or cached_environment()
    if recent:
        info["runtime_environment"] = recent
        info["probe_state"] = "active" if worker is not None else "cached"
    else:
        mount = userns_preflight()
        risk = "--disable-userns 所需的 sysctl 为只读，隔离可能不可用。" if mount == "read_only" else ""
        info.update(probe_state="not_probed", next_argv=["start"], disable_userns_mount=mount,
                    probe_hint=risk + "尚未取得环境报告。首次求值自动检测，也可运行 start。")
    return info


def lifecycle(action):
    with locked(wait=True):
        if isolated():
            if action == "开始":
                r = run_once(dict(v=bridge.VERSION, op="status", code=worker_key()))
                return _environment(dict(后台=None, 状态="独立进程自检完成，已退出",
                                         Blender=r["blender"], 启动次数=1), r)
            info = dict(后台=None, 状态="按命令启动，无常驻后台", 启动次数=0)
            return _environment(info) if action == "状态" else info
        r=discover()
        if action=="状态":return _environment(dict(后台=display(r) if r else None,启动次数=0), r)
        if action=="开始":
            worker = r or start()
            return _environment(dict(**display(worker), 启动次数=int(not r)), worker)
        if action=="结束" and not r:return dict(状态="未启动",启动次数=0)
        check(r is not None,'尚未启动独立后台')
        op={'结束':'stop','刷新工具':'refresh'}[action]
        a=bridge.request(bridge.address(ROOT,False),op,code=worker_key(),expected_pid=r['pid'])
        check(a['pid']==r['pid'] and not a['loads'],'后台身份改变')
        info = dict(状态='已结束独立后台' if op=='stop' else '已刷新',**display(a))
        return _environment(info, a) if op == "refresh" else info


def progress(*args):print("MORPHEION_AGENTKIT",*args,file=sys.stderr,flush=True)


def study(recipe,mode,quiet=False,previous=None):
    from loft_payload import wire
    # Serialize writes to shared sample caches even across namespaces.
    with locked(wait=True):
        then=time.monotonic()
        if isolated():
            worker = _current.get()
            launched = worker is None or worker.proc is None
            request = worker.request if worker is not None else run_once
            result = request(dict(v=bridge.VERSION, op="study", recipe=wire(recipe),
                                  previous=wire(previous), mode=mode, code=worker_key()))
            check(result["report"]["回位"], "空场景验证失败")
            info = dict(**display(result), 启动次数=int(launched), 本次开档=0, 独立进程已退出=True,
                        请求秒=round(time.monotonic()-then,3))
            return result["report"], _environment(info, result) if launched else info
        active=discover()
        r=active or start()
        setup=time.monotonic()-then
        check(not r['blocked'],'独立场景未回位，请结束后台后复验')
        check(r['code']==worker_key(),'工具已更新，请先运行 ./cli refresh')
        t=time.monotonic()
        result=bridge.request(bridge.address(ROOT,False),'study',expected_pid=r['pid'],progress=None if quiet else progress,
                              recipe=wire(recipe),previous=wire(previous),mode=mode,code=r['code'])
        check(result['pid']==r['pid'] and result['loads']==0 and result['report']['回位'] and not result['blocked'],'空场景验证失败')
        info = dict(**display(result), 启动次数=int(not active), 本次开档=0,
                    请求秒=round(time.monotonic()-t,3), 启动含开档秒=round(setup,3))
        return result['report'], info if active else _environment(info, result)
