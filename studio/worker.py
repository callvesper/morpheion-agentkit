"""Headless, in-memory sample worker. No project loader or arbitrary script requests."""
import os,socket,sys,traceback,importlib,stat
from pathlib import Path
import bpy

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
os.environ["BLENDER"]=bpy.app.binary_path
from morpheion_core import bridge
from morpheion_core.core import check
from session_client import worker_key
from storage import sha

check(bpy.app.background and not bpy.data.filepath,'只接受无文件启动的后台')
bpy.ops.wm.read_factory_settings(use_empty=True)

# Probe before accepting the first operation, even if that operation fails.
from environment_probe import attach_environment
runtime_environment = attach_environment({})["runtime_environment"]
code=worker_key()
fixed=[Path(__file__),ROOT/'morpheion_core/bridge.py',ROOT/'session_client.py',ROOT/'storage.py']
signature=list(map(sha,fixed))
broken=False
calls=0
stopped=False


def is_empty():
    return bool(bpy.app.background and not bpy.data.filepath and len(bpy.data.scenes)==1 and not bpy.data.objects)


def status():
    return dict(pid=os.getpid(),v=bridge.VERSION,blender=bpy.app.version_string,mode='空场景',loads=0,
                calls=calls,blocked=broken or not is_empty(),code=code,runtime_environment=runtime_environment)


def dispatch(msg,progress):
    global code,broken,calls,stopped,runtime_environment
    check(type(msg) is dict and msg.get("v")==bridge.VERSION,"协议错误")
    op=msg.get("op")
    if op=='status':return status()
    if op=='stop':
        stopped=True
        return status()
    check(msg.get('code')==worker_key(),'请求期间工具变化')
    if op=='refresh':
        check(signature==list(map(sha,fixed)),'后台通信组件已更新，请结束这一轮再启动')
        importlib.invalidate_caches()
        for name,module in list(sys.modules.items()):
            if name in ('__main__','morpheion_core.bridge','storage','session_client'): continue
            file=getattr(module,'__file__',None)
            if file and Path(file).resolve().parent in (ROOT,ROOT/'morpheion_core'):
                sys.modules.pop(name,None)
        from environment_probe import attach_environment
        runtime_environment = attach_environment({}, refresh=True)["runtime_environment"]
        code=worker_key()
        return status()
    check(op=='study' and msg['code']==code and set(msg)=={'v','op','code','recipe','previous','mode'},'仅接受独立配方')
    check(is_empty() and not broken,'当前后台不是空场景')
    from loft_studio import study
    calls+=1
    try:
        report=study(msg["recipe"],msg["previous"],msg["mode"],progress)
        check(is_empty() and report["回位"],"独立试样未回位")
        return dict(**status(),report=report)
    except Exception as exc:
        if '回位' in str(exc) or not is_empty():broken=True
        raise


def idle_timeout():
    value = int(os.environ.get("MORPHEION_AGENTKIT_IDLE_SECONDS", "1800"))
    check(value >= 0, "空闲时限必须为非负秒数，0 表示保持运行")
    return value or None


def serve():
    address=bridge.address(ROOT,False)
    idle = idle_timeout()
    if os.path.lexists(address):
        info = os.lstat(address)
        check(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid(), "会话路径不是本人的套接字")
        try: bridge.request(address,'status',timeout=1)
        except (ConnectionRefusedError, FileNotFoundError):
            unlink_bound(address, info)
        else:raise ValueError("已有独立后台")
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(address)
        os.chmod(address,0o600)
        listener.listen(4)
        listener.settimeout(idle)
        bound = os.lstat(address)
        try:
            while not stopped:
                try:
                    conn,_=listener.accept()
                except socket.timeout:
                    # Hold the same lock as discover/start. Never retire during
                    # the gap between a client's status check and its study.
                    from session_client import locked
                    try:
                        with locked():
                            unlink_bound(address, bound)
                            return
                    except BlockingIOError:
                        continue
                with conn:
                    def notify(*args):
                        try:bridge.put(conn,dict(progress=args))
                        except OSError:pass
                    try:
                        bridge.peer(conn)
                        conn.settimeout(900)
                        reply=dispatch(bridge.get(conn),notify)
                        if stopped:
                            unlink_bound(address, bound)
                        bridge.put(conn,reply)
                    except Exception as e:
                        traceback.print_exc()
                        try:bridge.put(conn,dict(error=str(e) or type(e).__name__))
                        except OSError:pass
        finally:
            unlink_bound(address, bound)


def unlink_bound(address, bound):
    try:
        if os.path.samestat(os.lstat(address), bound):
            os.unlink(address)
    except FileNotFoundError:
        pass


def once(folder):
    from morpheion_core import json_io as json
    request = folder / "request.json"
    check(request.stat().st_size <= bridge.MAX_PACKET, "请求超出限制")
    msg = json.loads(request.read_bytes())
    check(msg["op"] in ("study", "status"), "不支持该独立请求")
    result = dispatch(msg, lambda *args: None)
    data = json.dumps(result, ensure_ascii=False, allow_nan=False).encode()
    check(len(data) <= bridge.MAX_PACKET, "报告超出限制")
    # Existence is the reader's ready signal. Never expose a partially written packet.
    pending = folder / "reply.pending"
    reply = folder / "reply.json"
    check(not reply.exists() and not reply.is_symlink(), "上次回执尚未读取")
    with pending.open("xb") as f:
        f.write(data)
    pending.replace(reply)


if "--" in sys.argv:
    folder = Path(sys.argv[sys.argv.index("--")+1])
    while os.read(0, 1) == b"R":
        once(folder)
else:
    serve()
