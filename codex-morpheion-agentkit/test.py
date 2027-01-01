"""Test native Codex plugin discovery and the installed stdio transport in an empty home."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import shutil
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ID = "morpheion-agentkit@morpheion-agentkit-local"
NAMES = {"morpheion_agentkit_" + key for key in ("plan","search","execute","status","review","diagnose")}
VERSION = json.loads((HERE/"plugin.json").read_bytes())["version"]


def rpc(proc, method, params, number):
    proc.stdin.write(json.dumps(dict(id=number, method=method, params=params, jsonrpc="2.0"))+"\n")
    proc.stdin.flush()
    for line in proc.stdout:
        msg = json.loads(line)
        if msg.get("id") == number:
            assert "error" not in msg, msg["error"]
            return msg["result"]
    raise RuntimeError("server closed")


def check_market(root):
    home, work, market = root/"用户 home", root/"项目 empty project", root/"插件 catalog"
    for directory in (home,work,market):
        directory.mkdir()
    env = {k:os.environ[k] for k in ("PATH","LANG","BLENDER","MORPHEION_AGENTKIT_PYTHON") if k in os.environ}
    if os.name == "nt":
        for key in ("SYSTEMROOT","WINDIR","TEMP","TMP","COMSPEC","PATHEXT","PROGRAMFILES"):
            if key in os.environ:
                env[key]=os.environ[key]
        env.update(USERPROFILE=str(home), APPDATA=str(home/"Roaming"), LOCALAPPDATA=str(home/"Local"))
    env.update(HOME=str(home),CODEX_HOME=str(root/"自定 Codex home"),XDG_CONFIG_HOME=str(root/"other config"),
               XDG_DATA_HOME=str(root/"other data"))
    Path(env["CODEX_HOME"]).mkdir()
    with zipfile.ZipFile(HERE/f"dist/morpheion-agentkit-codex-{VERSION}.zip") as bundle:
        bundle.extractall(market)

    def codex(*args):
        return subprocess.check_output([shutil.which("codex"),*args],cwd=work,env=env,timeout=30,encoding="utf-8")

    def open_proc(argv):
        return subprocess.Popen(argv,cwd=home,env=env,encoding="utf-8",stdin=subprocess.PIPE,stdout=subprocess.PIPE)

    def check_status(enabled):
        with open_proc([shutil.which("codex"),"app-server"]) as proc:
            rpc(proc,"initialize",{"clientInfo":{"name":"morpheion_agentkit_test","version":"1"}},1)
            proc.stdin.write('{"method":"initialized"}\n')
            rows = rpc(proc,"mcpServerStatus/list",{},2)["data"]
            tools = [r for r in rows if r.get("pluginId")==ID]
            assert bool(tools)==enabled, tools
            if enabled:
                assert set(tools[0]["tools"])==NAMES,tools[0].get("toolsError")
            skills=rpc(proc,"skills/list",{"cwds":[str(work)]},3)["data"]
            matched=[s for row in skills for s in row["skills"] if "morpheion-agentkit-studio" in s["name"]]
            assert bool(matched)==enabled, matched
            proc.stdin.close()
            proc.wait(timeout=10)

    def register():
        subprocess.run([sys.executable,"-I","-X","utf8","-B",str(market/"register.py")],cwd=work,env=env,check=True)
        if os.name == "nt":
            shortcut=next(Path(env["APPDATA"]).rglob("morpheion-agentkit Codex.url")).read_text()
        elif sys.platform == "darwin":
            shortcut=next(Path(env["XDG_DATA_HOME"]).rglob("*.webloc")).read_text()
        else:
            shortcut=(Path(env["XDG_DATA_HOME"])/"applications/morpheion-agentkit-codex.desktop").read_text()
        assert "path=" not in shortcut and str(root) not in shortcut and str(HERE) not in shortcut

    register()
    check_status(False)
    codex("plugin","marketplace","remove","morpheion-agentkit-local")
    market=market.rename(root/"另外一个位置 moved")
    register()
    register()
    check_status(False)
    result = json.loads(codex("plugin","add",ID,"--json"))
    installed = Path(result["installedPath"])
    assert installed.is_relative_to(Path(env["CODEX_HOME"]))
    for doc in (installed/"skills").rglob("*.md"):
        for ref in re.findall(r"\]\(([^)]+)\)",doc.read_text()):
            assert (doc.parent/ref.split("#")[0]).is_file(),ref
    check_status(True)
    assert not (work/".work").exists()
    transport = next(r["transport"] for r in json.loads(codex("mcp","list","--json")) if r["name"]=="morpheion-agentkit")
    check_tools([transport["command"],*transport["args"]],home,work,root,env)
    cfg=Path(env["CODEX_HOME"])/"config.toml"
    cfg.write_text(cfg.read_text().replace("enabled = true","enabled = false"))
    check_status(False)
    codex("plugin","remove",ID)
    check_status(False)
    assert (work/".work/morpheion-agentkit-dsh/knob/task.json").is_file()
    print("PASS · catalogue only / install / skill / six tools / Blender / disable / remove / retained evidence")


def check_tools(argv,home,work,root,env):
    with subprocess.Popen(argv,cwd=home,env=env,encoding="utf-8",stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
        rpc(proc,"initialize",{"protocolVersion":"2025-06-18"},1)
        proc.stdin.write('{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
        assert {t["name"] for t in rpc(proc,"tools/list",{},2)["tools"]}==NAMES

        def call(name,fail=False,**params):
            args={"workspace":str(work),"task":"knob",**params}
            if name=="search":
                args.pop("task")
            r=rpc(proc,"tools/call",{"name":"morpheion_agentkit_"+name,"arguments":args},3)
            text=r["content"][0]["text"]
            assert r["isError"]==fail,text[:350]
            if not fail:
                return json.loads(text)
        call("status",workspace=".",fail=True)
        assert "mesh --lod" in call("search",query="减面")["model_tools"]
        assert call("search",query="blender",help=True)["topic"]=="blender"
        assert call("search",query="inspect --delivery",help=True)["tool"]=="inspect --delivery"
        call("search",query="inspect --delivery --list",help=True,fail=True)
        item=call("plan",query="旋钮放样")["current_items"][0]["id"]
        try:
            call("execute",argv=["example","knob"],output="knob.json")
            r=call("execute",item=item,argv=["loft","knob.json","--validate","--next"],output="mesh.json")
            assert r["exit_code"]==0 and r["model_results"]["model_reset"]
            assert call("diagnose",reports=["mesh.json"])["model_results"]==r["model_results"]["measurement_diagnosis"]
            call("review",item=item,state="已复测",note="旋钮样件求值与回位",evidence=["mesh.json"])
            assert call("status")["item_name"][0]["model_status"]=="已复测"
            call("execute",argv=["inspect","--delivery","--example"],output="checks.json")
            saved=call("execute",argv=["export","knob.json","knob.blend","--verify"])["model_results"]
            inventory=call("execute",argv=["inspect","--delivery","knob.blend","--list"])["model_results"]
            assert inventory["mesh_count"] == 1 and "passed" not in inventory
            assert "cpp" in inventory["runtime_environment"]
            inspected=call("execute",argv=["inspect","--delivery","knob.blend","--spec","checks.json"])["model_results"]
            assert saved["verified"] and inspected["passed"] and inspected["model_sha256"]==saved["sha256"]
            if sys.platform.startswith("linux") and shutil.which("g++"):
                snap = call("execute", argv=["views", "--quick", "knob.blend", "--output", "qa-views",
                                            "--size", "128", "160"])
                assert snap["model_results"]["preview_only"] and len(snap["model_results"]["images"]) == 3
                assert (work/"qa-views/result.json").is_file()
            guided = call("plan", preview=True, object_type="ornament", stage="create")["entries"][0]
            assert guided["tool"] == "ornaments"
            example = guided["starter"]
            call("execute", argv=[*example["example_argv"], "--pretty"], output=example["file_name"])
            follow = call("execute", argv=["plan", "--recipe", example["file_name"], "--stage", "refine"])
            assert follow["model_results"]["entries"][0]["argv_template"] == example["run_argv"]
            menu = call("search", capabilities=True, category="topology", input="blend", verbose=True)
            assert menu["entries"][0]["tool"] == "inspect --delivery"
            call("plan", fail=True, checks=[{"category":"delivery", "extra":1}])
            call("plan", fail=True, checks=[{"category":"topology", "region":False}])
            categories = ["surface_quality","dimensional_accuracy","topology","deformation","delivery"]
            intent = {"checks":[{"category":k} for k in categories], "inputs":["input.blend","spec.json"]}
            assert len(call("plan", preview=True, intent=intent)["entries"]) == 5
            planned = call("plan", task="qa", **intent)
            assert [r["category"] for r in planned["current_items"]] == categories
            selection = ["F2","F3","F5"]
            receipt = call("execute", task="qa", items=selection, summary=True, output="proof.json",
                           argv=["inspect","--delivery","knob.blend","--spec","checks.json","--next"])
            assert receipt["exit_code"] == 0 and receipt["model_results"]["summary"]["items"]
            assert all(r["eligible"] for r in receipt["bindings"]), receipt["bindings"]
            assert call("execute", argv=receipt["report_argv"])["model_results"]["level"] == "detail"
            pair = dict(a="Base", b="Cover", min_gap_mm=1, max_gap_mm=1.6, max_intersections=0)
            info = call("plan", preview=True, checks=[dict(category="assembly_relation", target=pair)])
            assert info["entries"][0]["target"] == pair
            call("plan", fail=True, checks=[dict(category="assembly_relation",target=dict(pair,min_gap_mm=True))])
            obj = {"object":"part","dimensions":{"base_diameter":{"target":20,"tolerance":.1,"z_mm":[0,3.2]}}}
            assert call("plan", preview=True, checks=[dict(category="dimensional_accuracy",target=obj)])["entries"][0]["target"]==obj
            tasks = call("plan", task="qa", from_spec="checks.json")["current_items"]
            reused = call("execute", task="qa", items=[i["id"] for i in tasks], reuse_report="proof.json")
            assert reused["reused"] and len(reused["bindings"]) == 3 and all(i["eligible"] for i in reused["bindings"])
            whole = call("execute",task="qa",bind_spec=True,reuse_report="proof.json")
            assert whole["binding_summary"]["eligible_count"]==3
            call("execute",task="qa",bind_spec=True,items=selection,reuse_report="proof.json",fail=True)
            point = call("execute", argv=["report",receipt["full_result"],"--level","raw",
                                         "--pointer","/dimensions/height/target_mm"])
            assert point["model_results"]["data"] == 34
            call("review", task="qa", item="F1", state="已复测", note="无独立曲面报告", evidence=["proof.json"], fail=True)
            for fid in selection:
                call("review", task="qa", item=fid, state="已复测", note="仅限冷开规格", evidence=["proof.json"])
            rows = call("status", task="qa")["item_name"]
            assert {r["id"] for r in rows if r["model_status"]=="已复测"} == set(selection)
            (work/"checks.json").write_text("{}", encoding="utf-8")
            rows = call("status", task="qa")["item_name"]
            assert {r["id"] for r in rows if r["model_status"]=="需复核"} == {*selection,tasks[0]["id"]}
            large = call("execute", argv=["help","--capabilities","--limit","100","--verbose"])
            assert large["model_results"]["truncated"] and (work / large["full_result"]).is_file()
            assert len(json.loads((work / large["full_result"]).read_bytes())["entries"]) >= 90
            if env.get("MORPHEION_AGENTKIT_LOG") != "0":
                assert call("execute", argv=["audit","--sessions"])["model_results"]["sessions"]
            other = root/"第二个工程"
            other.mkdir()
            assert call("status",workspace=str(other))["task_exists"] is False
        finally:
            call("execute",argv=["stop"])
        proc.stdin.close()
        proc.wait(timeout=5)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=Path.home(),prefix=".morpheion-agentkit-test-") as temp:
        root=Path(temp)
        if len(sys.argv)==2:
            work=root/"项目 sample"
            work.mkdir()
            check_tools([sys.executable,"-I","-X","utf8","-B",str(Path(sys.argv[1]).resolve())],
                        root,work,root,dict(os.environ))
            print("PASS standalone MCP · six tools / evidence / separate projects")
        else:
            check_market(root)
