"""Offline reference fitting. Only reviewed, pinned tools are executable."""
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

from file_lock import check_path
from morpheion_core.core import check

LAB = Path(__file__).resolve().parent / "face_lab"
EXAMPLES = ("front", "guided", "pair", "lines", "ear")
SCRIPTS = {"portrait.cjs", "expressions.cjs", "body_job.cjs", "Engine/agent.cjs", "Wrap/fit.cjs"}
MAX_INPUT = 2 * 1024 * 1024


def run_node(script, args, cwd):
    """Jobs are plain data. Run only shipped entrypoints, confined to the job and toolkit."""
    check(script in SCRIPTS and (LAB/script).is_file(), "缺少 portrait 运行文件 " + script)
    cwd = Path(cwd).resolve(strict=True)
    binary = shutil.which("node")
    check(binary, "原画拟合需要 Node.js 20 或更高版本，请安装后重试")
    env = {k:v for k,v in os.environ.items() if k in
           ("PATH", "LANG", "LC_ALL", "SystemRoot", "SYSTEMROOT", "WINDIR", "TMP", "TEMP")}
    try:
        version = subprocess.check_output([binary, "-v"], cwd=cwd, env=env, timeout=10, text=True)
        major, minor = map(int, version.strip().lstrip("v").split(".")[:2])
        check(major >= 20, "原画拟合需要 Node.js 20 或更高版本")
        perm = "--permission" if (major,minor) >= (22,13) else "--experimental-permission"
        cmd = [binary, perm, "--allow-fs-read=" + str(LAB), "--allow-fs-read=" + str(cwd),
               "--allow-fs-write=" + str(cwd), str(LAB/script), *map(str,args)]
        result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, cwd=cwd, env=env,
                                encoding="utf8", errors="replace", timeout=180)
    except subprocess.TimeoutExpired as exc:
        raise ValueError("原画拟合求解超时，请分别检查标点、轮廓和姿势") from exc
    check(not result.returncode, script + " 拟合失败 " + result.stderr.strip()[-550:])
    return result.stdout


def load_json(source):
    def unique(items):
        data = dict(items)
        check(len(data)==len(items), "配方字段重复")
        check(not ({"__proto__", "constructor", "prototype"} & data.keys()), "配方含保留属性")
        return data
    if source == "-":
        text = sys.stdin.read(MAX_INPUT+1)
    elif source.lstrip().startswith("{"):
        text = source
    else:
        path = Path(source).absolute()
        for part in (*path.parents, path):
            check_path(part)
        check(path.suffix.lower()==".json" and path.is_file() and path.stat().st_size<=MAX_INPUT,
              "拟合输入需要 2 MiB 以内的 JSON 文件或对象")
        text = path.read_text(encoding="utf-8-sig")
    check(len(text.encode("utf-8"))<=MAX_INPUT, "拟合输入超过 2 MiB")
    try:
        data = json.loads(text, object_pairs_hook=unique)
        check(type(data) is dict, "拟合参数需要 JSON 对象")
        json.dumps(data, allow_nan=False)
    except RecursionError as exc:
        raise ValueError("拟合参数层级太深") from exc
    return data


def write_json(path, data):
    path.write_text(json.dumps(data, allow_nan=False, indent=2, ensure_ascii=False)+"\n", encoding="utf8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def description():
    return dict(usage=[
        "generate portrait --example front --output face-01 --blend",
        "generate portrait --front front.png --roi 100 80 300 260 --output draft",
        "generate portrait Job.json --body body.json --output actor-01 --blend",
        "generate portrait face-01/face/Edit.json --stage low --output revision-01 --blend",
        "generate portrait --editor --output curves-01", "generate portrait --schema",
        "generate portrait --schema curve", "generate portrait --schema classic"],
        examples=list(EXAMPLES), inputs="正面特征点 face-landmarks/v1、正侧 face-pair/v1、六段曲线 face-lines/v1 或已求解 face-lab/v1。图像识别需显式眼眉至下巴裁框，需人工复核遮挡。",
        outputs="在新目录查看 index.html、face/Report.json、适配后的 portrait.glb 和两档中间网格，--blend 另建带表情的 portrait.blend。以 review_required 判断仍需复核的项目。",
        edit="编辑器支持本地贴图标定、拖动轮廓、眼唇和侧面、导出 Job.json。保存参数后用新目录再求解。",
        expression_controls={"blink":[0,.98], "smile":[0,.08], "mouthGap":[0,.28], "corner":[0,.08]},
        body="--body 支持 classic 比例和 curve 站姿轮廓，选项及许可见 portrait.md。",
        requires="Node.js 20+，读图需系统 Python 与 Pillow，--blend 需要 Blender 4.5。",
        attribution="使用 toyxyz Face Lab。模板及数据 CC BY 4.0，发布含模板的模型时保留 CREDITS.txt。")


def parse(args):
    options = {}
    args = list(args)
    if args and not args[0].startswith("--"):
        options["job"] = args.pop(0)
    widths = dict(output=1, example=1, body=1, expressions=1, blend=0, stage=1, topology=1,
                  editor=0, front=1, roi=4, strict=0, no_expressions=0)
    while args:
        flag = args.pop(0)
        name = flag[2:].replace("-", "_")
        check(flag.startswith("--") and name in widths and name not in options, "未知或重复的 portrait 选项 " + flag)
        count = widths[name]
        check(len(args)>=count and not any(x.startswith("--") for x in args[:count]), "缺值 " + flag)
        options[name] = True if count==0 else args[0] if count==1 else list(map(int,args[:count]))
        del args[:count]
    check(options.get("output"), "请用 --output 指定一个新目录")
    check(sum(k in options for k in ("job","front","example","editor")) == 1,
          "请给一份标点 JSON、--front 图片、--example 名称或 --editor")
    check("editor" not in options or len(options)==2, "--editor 只配合 --output。拟合目录也自动附编辑器")
    check(("front" in options)==("roi" in options), "--front 需要 --roi x y w h，包含眉毛、双眼和下巴")
    check(options.get("example","front") in EXAMPLES, "示例可选 " + ", ".join(EXAMPLES))
    check(options.get("stage","final") in ("low","final"), "--stage 可选 low 或 final")
    check(options.get("topology","adaptive") in ("adaptive","fixed"), "--topology 可选 adaptive 或 fixed")
    check(not ("expressions" in options and "no_expressions" in options), "表情选项冲突")
    check(list(options.values()).count("-")<=1, "只允许一项读取标准输入")
    return options


def relocate(value, before, after):
    if isinstance(value, str) and value.startswith(str(before)+os.sep):
        return str(after / Path(value).relative_to(before))
    if isinstance(value, list):
        return [relocate(x,before,after) for x in value]
    if isinstance(value, dict):
        return {k:relocate(v,before,after) for k,v in value.items()}
    return value


def editor(folder, job, overlay, report, geometry=None):
    """Self-contained editor. Never embed the user's source image or an arbitrary path."""
    template = (LAB/"editor.html").read_text(encoding="utf8")
    data = dict(job=job, overlay=overlay, report=report,
                prior=json.loads((LAB/"Engine/prior.json").read_bytes()))
    if geometry:
        # The editor displays the fitted, fixed point order; it never writes back to a mesh.
        data["objects"] = [{k:o[k] for k in ("name","v","f","c","shapes") if k in o}
                           for o in geometry["objects"]]
        data["keys"] = geometry["shapes"]
    if (folder/"face/Preview.png").exists():
        from base64 import b64encode
        data["preview"] = b64encode((folder/"face/Preview.png").read_bytes()).decode()
    for tag,filename in (("MODEL","model.js"),("FIT","fit.js")):
        source = (LAB/"Engine"/filename).read_text(encoding="utf8")
        check("</script" not in source.lower(), "编辑器代码包含保留标签")
        template = template.replace("/*"+tag+"*/",source)
    text = json.dumps(data, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    template = template.replace("/*DATA*/",text.replace("<",r"\u003c").replace(">",r"\u003e").replace("&",r"\u0026"))
    (folder/"index.html").write_text(template,encoding="utf8")


def fit_face(opts, folder):
    config = dict(topology=opts.get("topology","adaptive"))
    if "front" in opts:
        from portrait_body import _image
        roi = opts["roi"]
        check(roi[2]>=64 and roi[3]>=42 and roi[2]*roi[3]<=8_000_000, "面部裁框至少 64×42 且不超过 8 MP")
        _, info = _image(opts["front"], roi, folder/"face.rgba")
        config["roi"] = roi
        write_json(folder/"ImageSource.json",info)
    else:
        src = str(LAB/"Engine"/(opts["example"].capitalize()+"Example.json")) if "example" in opts else opts["job"]
        config["job"] = load_json(src)
        job = config["job"]
        if job.get("format") == "face-lab/v1":
            check(not set(job)-{"format","parameters","palette"} and type(job.get("parameters")) is dict,
                  "已求解输入只接受 format、parameters、palette，请用 face/Fit.json")
        if "palette" in job:
            check(type(job["palette"]) is int and 0<=job["palette"]<=13, "palette 需要 0..13 整数")
        check("body" not in config["job"], "身体参数请单独给 --body，面部输入请用 face/Fit.json")
    write_json(folder/"input.json",config)
    summary = json.loads(run_node("portrait.cjs",[],folder))
    (folder/"face.rgba").unlink(missing_ok=True)
    (folder/"input.json").unlink()
    job = config.get("job") or load_json(str(folder/"Draft.json"))
    write_json(folder/"Job.json",job)
    return summary


def build(opts, folder):
    from portrait_body import fit
    from portrait_blender import export

    # Use the same cage topology for the face diagnostics and the assembled body.
    body = load_json(opts["body"]) if "body" in opts else None
    if body and "topology" in body:
        check(body["topology"] in ("fixed","adaptive") and body["topology"]==opts.get("topology",body["topology"]),
              "两处 topology 不同或取值无效")
        opts = {**opts, "topology":body["topology"]}
    info = fit_face(opts,folder)
    face = folder/"face"
    observation = load_json(str(folder/"Job.json"))
    report = load_json(str(face/"Report.json"))
    stage = opts.get("stage","final")
    scope = "body" if "body" in opts else "head"
    face_path = face/"Fit.json"
    data = load_json(str(face_path))
    checks = list(info["warnings"])
    metrics = {k:v for k,v in report.get("after",{}).items() if k.endswith("Px") and type(v) in (float,int)}
    for group, lines in report.get("lines",{}).items():
        if lines.get("segments"):
            metrics[group+"WorstSegmentPx"] = max(x["maxPx"] for x in lines["segments"])
    ear = [x["maxPx"] for x in report.get("ear",{}).get("segments",[]) if x]
    if ear:
        metrics["earWorstSegmentPx"] = max(ear)
    result = dict(face_settings=str(face_path), portrait_report=str(face/"Report.json"),
                  topology_report=str(face/"Topology.json"), observations=str(folder/"Job.json"),
                  portrait_preview=str(face/"Preview.png"), fit_metrics=metrics, estimated=report.get("estimated",[]),
                  stage=stage, scope=scope, fit_warnings=checks, head_meshes=info["stats"])
    if report.get("profileMode"):
        result["profile_mode"] = report["profileMode"]
    if (face/"Edit.json").is_file():
        result["edit_file"] = str(face/"Edit.json")
    if scope == "body":
        if body.get("method", "curve" if "front" in body or "observations" in body else "classic")=="curve":
            if "topology" in opts:
                body["topology"] = opts["topology"]
        else:
            check("topology" not in opts, "Classic 仅支持默认拓扑，曲线模式可另设 --topology")
        result["body_fit"] = fit(face_path,folder/"body",body,run_node)
        data = load_json(result["body_fit"]["fit_file"])
        if result["body_fit"]["stages"][stage].get("rest_needs_review"):
            checks.append("body_rest")
        if result["body_fit"].get("review") or result["body_fit"].get("pose_needs_review"):
            checks.append("body_guides")
    else:
        data["topology"] = opts.get("topology","adaptive")
    settings = load_json(opts["expressions"]) if "expressions" in opts else {}
    if opts.get("no_expressions"):
        settings["expressions"] = False
    write_json(folder/"Fitted.json", data)
    options = json.dumps(settings,allow_nan=False)
    check(len(options)<4096, "表情参数过长")
    file = folder/"geometry.json"
    rigged = result.get("body_fit",{}).get("rigged",False)
    obj = folder/"portrait.glb"
    args = ["Fitted.json", file.name, stage, scope, options, obj.name]
    run_node("expressions.cjs", args if rigged else [*args, "static"], folder)
    with obj.open("rb") as stream:
        check(stream.read(8)==b"glTF\x02\x00\x00\x00" and int.from_bytes(stream.read(4),"little")==obj.stat().st_size,
              "portrait.glb 长度或版本不正确")
    result.update(portrait_glb=str(obj),glb_sha256=digest(obj))
    check(0<file.stat().st_size<=128*1024**2, "表情网格大小异常")
    mesh = json.loads(file.read_bytes())
    check(bool(mesh.get("rig")) == rigged, "骨架与所选输出不一致")
    check(mesh["stage"]==stage and mesh["scope"]==scope, "表情和主体不一致")
    write_json(folder/"Expressions.json", dict(settings=settings, shapes=mesh["shapes"], report=mesh["expression_report"]))
    result.update(expression_keys=mesh["shapes"],expression_report=str(folder/"Expressions.json"),
                  fitted_mesh=str(file), fitted_settings=str(folder/"Fitted.json"))
    if opts.get("blend"):
        snap = export(mesh, folder/"portrait.blend")
        write_json(folder/"Blender.json",snap)
        result.update(project=snap["project"], verified=snap["verified"], sha256=snap["sha256"],
                      blender_report=str(folder/"Blender.json"))
        checks.extend(snap.get("review_reasons",[]))
        if snap.get("review_required") and not checks:
            checks.append("blender_geometry")
    edit = load_json(str(face/"Edit.json")) if (face/"Edit.json").exists() else observation
    editor(folder,edit,load_json(str(face/"Overlay.json")),{**report,"warnings":checks},mesh)
    return result


def command(args):
    from morpheion_core.json_io import RawReport
    if args in ([],["--help"]):
        return description(),0
    if args in (["--schema","classic"],["--schema","curve"]):
        with tempfile.TemporaryDirectory() as tmp:
            flag = "--body-ranges" if args[1]=="classic" else "--surface-ranges"
            return RawReport(json.loads(run_node("Wrap/fit.cjs",[flag],Path(tmp)))),0
    if args == ["--schema"]:
        with tempfile.TemporaryDirectory() as tmp:
            data = json.loads(run_node("Engine/agent.cjs",["--schema"],Path(tmp)))
        return RawReport(data["result"]),0
    opts = parse(args)
    dest = Path(os.path.abspath(opts["output"]))
    for path in (*dest.parents,dest):
        check_path(path)
    check(dest.parent.is_dir() and not dest.exists(), "--output 需要已有父目录下的新目录")
    with tempfile.TemporaryDirectory(prefix=".portrait-", dir=dest.parent) as tmp:
        folder = Path(tmp)/"work"
        folder.mkdir()
        for name in ("CREDITS.txt","LICENSE","LICENSING.md","upstream.json"):
            shutil.copyfile(LAB/name,folder/name)
        shutil.copyfile(LAB.parent/"LICENSE",folder/"MORPHEION-LICENSE.txt")
        if opts.get("editor"):
            editor(folder,load_json(str(LAB/"Engine/FrontExample.json")),{}, {})
            result = dict(fit_warnings=[])
        else:
            result = build(opts,folder)
        result.update(portrait_dir=str(dest), editor_file=str(dest/"index.html"),
                      credits=str(dest/"CREDITS.txt"), review_required=bool(result["fit_warnings"]))
        report = folder/"Blender.json"
        if report.exists():
            write_json(report,relocate(json.loads(report.read_bytes()),folder,dest))
        result = relocate(result,folder,dest)
        write_json(folder/"Result.json",result)
        files = {path.relative_to(folder).as_posix():digest(path) for path in folder.rglob("*") if path.is_file()}
        write_json(folder/"STATIC_ACCEPTANCE_STATUS.json",dict(pixel_provenance="FITTED",files=files,
                  source="toyxyz Face Lab a235c57 / explicit observations",review_required=result["review_required"]))
        check(not dest.exists() and not dest.is_symlink(), "输出目录已被占用")
        folder.rename(dest)
    brief = {k:v for k,v in result.items() if k not in {"head_meshes","body_fit"}}
    brief.update(result_file=str(dest/"Result.json"))
    if "head_meshes" in result:
        brief.update(head_quads={k:result["head_meshes"][k]["quads"] for k in ("low","final")})
    if "body_fit" in result:
        body=result["body_fit"]
        brief.update(body_method=body["method"],body_report=body["report_file"],body_rigged=body["rigged"])
        if body["method"]=="curve":
            brief.update(standing_report=body["standing_report_file"],
                         contour_iou={view:item["silhouette_iou"] for view,item in body["views"].items()},
                         body_review=[dict(view=x["view"],fields=x.get("fields",[])) for x in body["review"]])
    return RawReport(brief), 2 if opts.get("strict") and result["review_required"] else 0
