"""Native character generation. Use only the current head chart and explicit inputs."""
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
from time import perf_counter

import numpy as np

from character_lids import LID_KEYS, PUPIL_KEYS
from cpp_cli import SAMPLES, generate, head_presets, load_source
from file_lock import check_path
from morpheion_core import json_io as wire
from morpheion_core.atelier import component
from morpheion_core.core import check
from morpheion_core.loft import build
from storage import sha

FORMAT = "morpheion/character/1"
KEYS = ("Blink_L","Blink_R","Smile","Mouth_Open","Mouth_Corner_L","Mouth_Corner_R")
GROUPS = {
    "eyes":"eye_x eye_z eye_width eye_height eye_tip iris_radius brow_z brow_tilt blink recess lash iris_blue iris_red roundness".split()+list(LID_KEYS+PUPIL_KEYS),
    "mouth":"x z width corner gap smile lift".split(),
    "nose":"nose_position nose_width nose_gain".split(),
    "pose":list(KEYS),
}


def description():
    return dict(
        usage=["generate character --output head-01",
               "generate character --style portrait --front face.png --side profile.png --output fitted",
               "generate character --front face.png --observations points.json --output marked",
               "generate character --style anime --output anime",
               "generate character --front face.png --body-front standing.png --body-side side.png --height 1650 --output actor --glb",
               "generate character --reuse actor --params edits.json --output actor-02",
               "generate character --base D_ID --params '{\"pose\":{\"Smile\":0.6}}' --output posed"],
        reference="正面头像配可选侧面。--roi 和 --side-roi 按 X Y 宽 高裁框。全身图用 --body-front / --body-side，单人近正交 A 或 T 姿、透明或纯色底。--body 按参数生成全身。",
        native="--style neutral / portrait / anime 提供起始参数。--base 接收原生裸坯或同源雕刻 D 码/配方；雕刻稿锁定头形、采样、鼻耳，不与头像重拟合或 --fit 合用。可调眼口及表情。--multiplier 1 或 2。",
        edit="--params 支持 head、eyes、mouth、nose、ears、body、pose。--reuse 给上次输出目录。--schema 查键。",
        observations="--observations 接收相对原始裁框的像素标注，替代头像自动识别。contour.target 默认 outline；仅对整带独立的前环用 front、排除独立耳廓环用 face。先看分环与位移下界。--reuse 时用 --drop-contour 单独撤回。独立验收标注不能作为拟合输入。",
        delivery="输出为可编辑素体初稿。另用 inspect --projection 做独立投影验收。默认给 Blender 工程、参数、测量和表情预览。--draft 只求解预览，--glb 另存 GLB，--strict 将待复核项标为退出码 2。详见 character.md。")


def schema():
    from recipes import HEAD_OPTIONS
    from head_options import EAR_KEYS,EAR_DATA
    from character_body import OPTIONS,EDITABLE
    from head_fit import AXES
    return dict(**GROUPS,styles=["neutral","portrait","anime"],head=list(HEAD_OPTIONS.values()),targets=list(AXES),
                ears=["enabled","ear_preset",*EAR_KEYS,*EAR_DATA],
                body=sorted(OPTIONS),body_reuse=sorted(EDITABLE),
                contour=dict(required=['bounds_y_px','rows_px'], optional=['limit_mm','tolerance_mm','pins','target'],
                             target=['outline','front','face'], default_target='outline'),
                observations=dict(format='morpheion/observations/1',
                    front=dict(size_px=[400,500],center_x=200,crown_y=30,chin_y=470,
                               eyes=[[100,245,168,277],[232,245,300,277]],mouth=[170,390,230],nose_y=338)),
                units="原生头坯坐标为 mm，X 横向，−Y 前，Z 上。eye_x 半眼距，z 为唇中。接身体后头按身高等比缩放。pose 各项 0–1。睑缘偏移 ±8 mm，正 Z 向上。瞳宽高相对虹膜直径为 0.15–0.65，高光角度为 −180° 到 180°。")


def parse(args):
    opts = {}
    sizes = dict(output=1,front=1,side=1,roi=4,side_roi=4,body=0,body_front=1,body_side=1,
                 body_roi=4,body_side_roi=4,height=1,head_mm=1,preset=1,params=1,multiplier=1,
                 style=1,base=1,reuse=1,fit=1,draft=0,blend=0,glb=0,strict=0,
                 observations=1,drop_contour=0)
    rest = list(args)
    while rest:
        flag = rest.pop(0)
        name = flag[2:].replace("-","_")
        check(flag.startswith("--") and name in sizes and name not in opts,"未知或重复的 character 选项 "+flag)
        n = sizes[name]
        check(len(rest)>=n and all(not x.startswith("--") for x in rest[:n]),flag+" 缺值")
        opts[name] = True if not n else rest[0] if n==1 else list(map(int,rest[:n]))
        del rest[:n]
    check(opts.get("output"),"请给 --output 新目录")
    check(not ("draft" in opts and {"blend","glb"}.intersection(opts)),"--draft 与 --blend、--glb 互斥")
    for crop,image in (("roi","front"),("side_roi","side"),("body_roi","body_front"),
                       ("body_side_roi","body_side"),("body_side","body_front"),("head_mm","front")):
        check(crop not in opts or image in opts,"--"+crop.replace("_","-")+" 需要对应的 --"+image.replace("_","-"))
    check("side" not in opts or "front" in opts,"--side 需要 --front")
    check("observations" not in opts or "front" in opts,"--observations 需要单独的 --front")
    check("drop_contour" not in opts or "reuse" in opts,"--drop-contour 需要 --reuse")
    check(len({"base","reuse","preset"}.intersection(opts))<=1,"--base、--reuse、--preset 请选择一项")
    check(opts.get("preset","oval") in head_presets(),"未知头坯预设")
    check(opts.get("multiplier","1") in ("1","2"),"--multiplier 需要 1 或 2")
    check("head_mm" not in opts or 100<=float(opts["head_mm"])<=350,"--head-mm 需为 100–350 mm")
    check("height" not in opts or 400<=float(opts["height"])<=2800,"--height 用毫米，范围 400–2800")
    check(opts.get("style","neutral") in ("neutral","portrait","anime"),"未知风格，请选 neutral / portrait / anime")
    check(not ("reuse" in opts and "style" in opts),"--reuse 已带上次风格，切换风格请从原图生成")
    return opts


def payload(source,limit=128*1024):
    def pairs(items):
        values = dict(items)
        check(len(values)==len(items),"JSON 键不能重复")
        return values
    if isinstance(source,str) and source.lstrip().startswith("{"):
        data = source.encode("utf-8")
    else:
        path = Path(source).absolute()
        for f in (*path.parents,path):
            check_path(f)
        check(path.suffix.lower()==".json" and path.is_file() and path.stat().st_size<=limit,"请提供有效的 JSON 文件")
        data = path.read_bytes()
    check(len(data)<=limit,"参数文件过大")
    values = json.loads(data,object_pairs_hook=pairs)
    check(type(values) is dict,"需要 JSON 对象")
    json.dumps(values,allow_nan=False)
    return values


def dump(path, value):
    def scalar(v):
        if isinstance(v,np.generic):
            return v.item()
        if isinstance(v,np.ndarray):
            return v.tolist()
        raise TypeError(type(v).__name__)
    path.write_text(json.dumps(value,allow_nan=False,ensure_ascii=False,indent=2,default=scalar)+"\n",encoding="utf-8")


def options(opts):
    patch = payload(opts["params"]) if "params" in opts else {}
    contract = schema()
    allowed = set(GROUPS)|{"body","head","ears"}
    check(not patch.keys()-allowed,"未知角色参数组 "+str(sorted(patch.keys()-allowed)))
    for k,row in patch.items():
        check(type(row) is dict,k+" 需要参数对象")
        extra = row.keys()-set(contract[k])
        check(not extra,"未知 "+k+" 参数 "+", ".join(sorted(extra)))
        if k in GROUPS or k=="head":
            check(all(type(v) in (float,int) and abs(v)<=1e5 for v in row.values()),k+" 参数需要有限数值")
    check(all(0<=v<=1 for v in patch.get("pose",{}).values()),"表情强度应在 0–1")
    base = {}
    if "reuse" in opts:
        base = payload(Path(opts["reuse"])/"Character.json")
        check(base.get("format")==FORMAT,"--reuse 需要上次 generate character 输出目录")
        check(not base.keys()-(allowed|{"format","style","study_suit","reference_review","multiplier","preset",
                                        "cache_key","blank_sha256","contour","body_provenance","sculpt_base"}),"角色配方含未知字段")
        check(isinstance(base.get('cache_key', ''), str) and
              base.get('cache_key', '').startswith('sculpt/') == ('sculpt_base' in base),
              '雕刻底稿的来源记录与缓存不符')
        if 'sculpt_base' in base:
            from character_sculpt import validate_record
            validate_record(base['sculpt_base'])
            check({'nose','ears','blank_sha256'} <= base.keys(), '雕刻底稿复用信息缺失')
        check('body_provenance' not in base or ('body' in base and type(base['body_provenance']) is dict),
              '测站来源必须对应身体配方')
        check('drop_contour' not in opts or 'contour' in base, '上次配方没有可撤回的轮廓修订')
        check('contour' not in base or type(base['contour']) is dict, '无效的轮廓修订')
        check('contour' not in base or 'front' not in opts or 'drop_contour' in opts,
              '更换原画前请先用 --drop-contour 撤回旧轮廓')
        check(type(base.get("multiplier")) is int and base["multiplier"] in (1,2)
              and type(base.get("preset")) is str and base["preset"] in head_presets()
              and type(base.get("head")) is dict and type(base.get("body",{})) is dict,"角色配方基底或倍率异常")
        check(base.get("style","neutral") in contract["styles"] and isinstance(base.get("cache_key"),str),"配方风格或摘要无效")
        notes = base.get("reference_review",{})
        check(type(notes) is dict and set(notes)<={"head","body"} and
              all(type(rows) is list and all(type(k) is str and len(k)<120 for k in rows)
                  for rows in notes.values()),"配方的原画复核记录无效")
        for group in allowed-{"body"}:
            row = base.get(group,{})
            check(type(row) is dict and not row.keys()-set(contract[group]),"配方组无效 "+group)
            if group!="ears":
                check(all(type(v) in (float,int) and abs(v)<=1e5 for v in row.values()),"配方数值无效")
    return patch,base


def _images(opts):
    from character_image import image,head_crop
    pics = {}
    for name,crop in (("front","roi"),("side","side_roi"),("body_front","body_roi"),("body_side","body_side_roi")):
        if name in opts:
            explicit = 'observations' in opts and name in ('front','side')
            pics[name] = image(opts[name],opts.get(crop),segment=not explicit)
    if "front" not in pics and "body_front" in pics and "reuse" not in opts:
        rgb,mask,record = pics["body_front"]
        try:
            end = head_crop(mask)
            if end>=48:
                pics["front"] = rgb[:end],mask[:end],dict(record,from_standing=True,crop_bottom=int(end))
        except ValueError:
            pass
    return pics


def _native(opts,patch,old,pics,out,report):
    import head_fit
    from head_sections import measure
    from head_surface import inspect_blank
    from character_image import observe
    from cpp_cli import resume,check_blank
    code = load_source(SAMPLES/"head.cpp")
    current = sha256(code).hexdigest()
    density = int(opts.get("multiplier",old.get("multiplier",1)))
    preset = opts.get("preset",old.get("preset","oval"))
    params = dict(head_presets()[preset],jaw_follow=1.)
    if not old and "base" not in opts:
        if opts["style"]=="portrait" and "preset" not in opts:
            params.update(face_width_scale=.944,asymmetry=0.,chin_forward=-3.0)
        if opts["style"]=="anime" and preset=="chibi":
            params.update(face_height_scale=.96,face_width_scale=1.04,chin_width_offset=0.,
                          jaw_offset=0.,chin_arc=0.,cheek_offset=0.,asymmetry=0.)
        params = {wire.FIELDS.get(k,k):v for k,v in params.items()}
    source = None
    if "base" in opts:
        params,parts,sampling = resume(opts["base"],code)
        check_blank(params)
        density = int(opts.get("multiplier",sampling[0]))
        from character_sculpt import sculpt_source
        source = sculpt_source(parts, density, sampling)
    if source is not None or 'sculpt_base' in old:
        check(not {'front','fit'}.intersection(opts) and not set(patch).intersection({'head','nose','ears'}),
              '雕刻底稿锁定头形、鼻耳和材料点，不与头像、--fit 或 head/nose/ears 重设合用；请先改原雕刻稿')
        check(density == old.get('multiplier',density), '雕刻底稿不能更换采样倍率')
        pics.pop('front', None)  # A standing-image crop must not refit a frozen head.
    if old:
        params["试验"] = 0
        params.update({wire.FIELDS.get(k,k):v for k,v in old["head"].items()})
    fixed = {wire.FIELDS.get(k,k):v for k,v in patch.get("head",{}).items()}
    params.update(fixed)
    check(density in (1,2),"头坯需采用 1 或 2 倍采样")
    check_blank(params)
    first = None
    calls = 0
    if old and not fixed and density==old["multiplier"]:
        file = Path(opts["reuse"]).absolute()/"Blank.json"
        check_path(file)
        if file.is_file() and file.stat().st_size<8*1024**2 and sha(file)==old.get("blank_sha256"):
            raw = wire.loads(file.read_bytes())
            form = component(raw)["形体"]["函数面"]
            if (form["源摘要"]==current and form["参数"]==params and form["采样"]==[density,0.]):
                from morpheion_core.function_mesh import unpack
                unpack(form)
                first = (raw,dict(参数=params,求值秒=0.),{})
    check(first is not None or 'sculpt_base' not in old, '雕刻底稿的原生头坯缓存缺失或不符，请重新指定 --base')
    if first is None or "front" in pics or "fit" in opts:
        first = generate(code,params,density)
        calls += 1
    def sample(raw):
        mesh = build(component(raw)["形体"])[0]
        return mesh,measure(mesh["v"],mesh["f"])
    mesh,measures = sample(first[0])
    report["before_mm"] = measures
    image_fit = None
    if 'observations' in opts:
        from character_observations import observe_explicit
        marks = payload(opts['observations'])
        digest = sha256(json.dumps(marks,sort_keys=True).encode()).hexdigest()
        has_contour = 'contour' in marks
        contour = marks.pop('contour', None)
        image_fit = observe_explicit(marks, pics['front'][2], pics['side'][2] if 'side' in pics else None,
                                     measures, float(opts['head_mm']) if 'head_mm' in opts else None)
        image_fit['observations_sha256'] = digest
        if has_contour:
            from character_contour import calibrated_request
            report['contour_request'] = calibrated_request(contour, image_fit, measures['crown_z'])
    elif "front" in pics:
        try:
            image_fit = observe(pics["front"],pics.get("side"),measures,
                                float(opts["head_mm"]) if "head_mm" in opts else None)
        except ValueError:
            if "from_standing" not in pics["front"][2]:
                raise
            report["warnings"].append("standing_face_unobserved")
    requested = {}
    if image_fit:
        report["reference"] = image_fit
        requested = dict(image_fit["targets"])
    if "fit" in opts:
        explicit = head_fit.parse({"--fit"},lambda name,default,parse:opts["fit"] if name=="--fit" else default)[0]
        requested.update(explicit)

    def candidate(edits):
        nonlocal calls
        if not edits:
            return first
        calls += 1
        return generate(code,{**params,**edits},density)
    chosen = first
    if requested:
        fitted,detail = head_fit.solve(candidate,set(fixed),(requested,.35,5,None))
        report["fit"] = wire.external(detail["head_fit"])
        if fitted is not None:
            chosen = fitted
            mesh,measures = sample(chosen[0])
        else:
            check("fit" not in opts,"指定尺寸未达标，请用 generate head --fit 单独复查 "+str(detail["head_fit"]["outside_tolerance"] or detail["head_fit"]["surface_failures"]))
            report["warnings"].append("outline_rejected_base_retained")
    inspection = inspect_blank(mesh["v"],mesh["f"],chosen[1]["参数"])
    report["blank"] = wire.external(inspection)
    report["measurements_mm"] = measures
    report["generator_calls"] = calls
    report["warnings"].extend("blank/"+k for k in inspection["failed"])
    (out/"Blank.json").write_text(wire.public_dumps(chosen[0],ensure_ascii=False),encoding="utf-8")
    if source is not None:
        from character_sculpt import restore
        source = restore(chosen[0], source)
    return chosen[0],measures,density,preset,source


def _head(raw,nose,ears,opts,old,out,report,source):
    from head_options import generation_details
    from character_sculpt import describe, frozen
    inherited = old.get('sculpt_base')
    if source is not None:
        inherited = describe(source)
    identity = [sha(out/"Blank.json"),nose,ears,opts["style"]]
    if inherited:
        identity.append({k:inherited[k] for k in ('source_sha256','mode','strokes')})
    key = sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
    if inherited:
        key = 'sculpt/' + key
    cache = out/"Head.json"
    old_cache = Path(opts.get("reuse","."))/"Head.json"
    hit = False
    if old and old.get("cache_key","").startswith(key+"/"):
        check_path(old_cache)
        if (old_cache.is_file() and old_cache.stat().st_size<8*1024**2 and
                old["cache_key"]==key+"/"+sha(old_cache)):
            candidate = wire.loads(old_cache.read_bytes())
            form = component(candidate)["形体"]["函数面"]
            check(form==component(raw)["形体"]["函数面"],"复用底稿与头坯不符")
            hit = True
    check(hit or 'sculpt_base' not in old, '雕刻底稿缓存缺失或不符，拒绝退回未雕刻的头坯，请重新指定 --base')
    if not hit and source is not None and frozen(source):
        candidate = source  # Already sculpted: do not superimpose a second nose or ear patch.
    elif not hit:
        gain = nose.get("nose_gain",.48)
        check(type(gain) in (int,float) and 0<=gain<=1.6,"nose_gain 需要 0–1.6")
        values = {k:v for k,v in ears.items() if k!="enabled"}
        check(type(ears.get("enabled",True)) is bool,"耳开关需为布尔值")
        check(not values or ears.get("enabled",True),"关耳时请省略耳型控制")
        values.update(ears=ears.get("enabled",True),eyes=False,mouth=False,brows=False,nose=True)
        values.update({k:v for k,v in nose.items() if k!="nose_gain"})
        controls = {wire.FIELDS.get(k,k):v for k,v in values.items()}
        flags = []
        for label in ("鼻梁","鼻翼","鼻尖"):
            flags.extend(["--强度",label,str(gain)])
        if source is not None:
            # A UV-brushed blank still needs the nose and ears, not another
            # stylistic cheek/chin pass over the user's existing strokes.
            flags.extend(['--强度','颧颊','0','--强度','下巴','0'])
        elif opts["style"]=="portrait":
            for label,strength in (("颧颊",.44),("下巴",.34)):
                flags.extend(["--强度",label,str(strength)])
        decorate = generation_details(flags,controls)
        check(not controls and not flags,"未识别的鼻部或耳型参数 "+str(list(controls)))
        candidate = decorate(source if source is not None else raw)
    mesh,notes = build(component(candidate)["形体"])
    check(not notes["提示"],"母体检查存在未解决问题 "+str(notes["提示"])[:280])
    if inherited:
        from character_contour import _digest
        record = dict(inherited, mesh_sha256=_digest(mesh))
        check(not old or old['sculpt_base'] == record, '雕刻底稿的求值几何或点序已经变化，拒绝输出')
        report['sculpt_base'] = record
        report['warnings'].append('sculpt_base_eye_mouth_cut')
        strokes = component(candidate)['形体'].get('修形', [])
        if any('form_profile' in s for s in (strokes if isinstance(strokes, list) else [strokes])):
            report['warnings'].append('sculpt_form_review')
    cache.write_text(wire.public_dumps(candidate,ensure_ascii=False),encoding="utf8")
    report["reused_head"] = hit
    return mesh,key+"/"+sha(cache)


def _body(opts,patch,old,pics,report):
    import character_body as body
    if "body" in old:
        body._validate(old["body"])
    if "body" not in old and "body" not in patch and not {"height","body","body_front"}.intersection(opts):
        return None,None,None
    edits = patch.get("body",{})
    if "body" in old and "body_front" not in pics and "height" not in opts:
        report["reused_body"] = True
        # The reused section arrays alone cannot tell us which inputs were
        # observed. Older recipes have explicit unknowns, not invented readings.
        revised, source = body.revise_with_provenance(old['body'], edits, old.get('body_provenance'))
        report['standing'] = dict(provenance=source, images={}, reused=True,
                                  warnings=old.get('reference_review',{}).get('body',[]))
        return revised,None,None
    check("height" not in opts or "body" not in old or "body_front" in pics,
          "重新定身高请提供全身原画，以避免覆盖已反求的身体截面")
    front = pics["body_front"][1] if "body_front" in pics else None
    side = pics["body_side"][1] if "body_side" in pics else None
    settings,reading = body.solve(front,side,float(opts.get("height",old.get("body",{}).get("height_mm",1650))),edits)
    report["standing"] = dict(**reading,images={k:pics[k][2] for k in ("body_front","body_side") if k in pics})
    if front is not None:
        report["warnings"].extend(reading["warnings"])
    report["reused_body"] = False
    return settings,front,side


def _work(opts,out):
    from character_mesh import anchors,assemble
    from character_image import locate
    from character_preview import compare,preview
    from character_export import export
    from recipes import HEAD_OPTIONS
    started = perf_counter()
    patch,old = options(opts)
    style = opts.get("style",old.get("style","neutral"))
    opts["style"] = style
    if style=="anime" and not {"base","reuse","preset"}.intersection(opts):
        opts["preset"] = "chibi"
    pics = _images(opts)
    report = dict(deliverable="editable_blockout",independent_acceptance=False,warnings=[],timing_ms={})
    body,front,side = _body(opts,patch,old,pics,report)
    raw,metrics,density,preset,source = _native(opts,patch,old,pics,out,report)
    form = component(raw)["形体"]["函数面"]
    params = form["参数"]
    ez,mz,nz = anchors(metrics,params)
    eyes,mouth,nose = {},{},{}
    ref = report.get("reference")
    if ref:
        eyes,mouth,nose = locate(ref,metrics,ez,mz,nz)
        report["warnings"].extend(ref["review"])
    elif "body_front" in pics and not old:
        report["warnings"].append("standing_face_unobserved")

    style_defaults = {}
    if style=="anime":
        style_defaults = dict(eyes=dict(eye_x=30.4,eye_z=141,eye_width=40,eye_height=26,
            iris_radius=13.,eye_tip=2,brow_z=164,brow_tilt=-1,lash=.97,roundness=1.,iris_blue=1.),
            mouth=dict(z=max(98.,metrics["chin_z"]+25),width=26,corner=-.42,gap=8.7,smile=2.5),
            nose=dict(nose_gain=.23,nose_position=-3))
    elif style=="portrait":
        style_defaults = dict(eyes=dict(eye_height=14,eye_width=34,iris_radius=7.6,lash=.67,roundness=.08,
            brow_tilt=1.),mouth=dict(width=30),nose=dict(nose_gain=.78))
    def values(k,defaults):
        row = dict(style_defaults.get(k,{}))
        for layer in (defaults,patch.get(k,{})):
            if k=="eyes" and {"iris_blue","iris_red"}.intersection(layer):
                row.pop("iris_red",None)
                row.pop("iris_blue",None)
            row.update(layer)
        return row
    # A new reference replaces old landmark estimates. Explicit edits always win.
    eyes = values("eyes",eyes if ref else old.get("eyes",{}))
    manual = patch.get("eyes",{})
    if style=="portrait" and ref and ref.get("method")=="paired_iris":
        from character_lids import estimate
        from character_eye import validate_aperture
        inferred, evidence, review = estimate(pics["front"][0],ref,eyes,manual)
        if set(inferred).intersection(LID_KEYS):
            try:
                validate_aperture({**eyes,**inferred})
            except ValueError:
                for k in LID_KEYS:
                    inferred.pop(k,None)
                review.append("lids_rejected")
        ref["review"].extend(review)
        eyes.update(inferred)
        report["eye_fit"] = dict(evidence,applied=inferred)
    if "brow_z" not in manual and ({"eye_height","eye_z"}.intersection(manual) or
                                    (ref and "brow_y" not in ref["features_px"])):
        if "brow_z" in eyes:
            eyes["brow_z"] = min(193.,max(138.,eyes.get("eye_z",ez)+eyes.get("eye_height",17)*.5+10))
    mouth = values("mouth",mouth if ref else old.get("mouth",{}))
    nose = values("nose",nose if ref else old.get("nose",{}))
    ears = values("ears",old.get("ears",{}))
    if source is not None or 'sculpt_base' in old:
        from character_sculpt import frozen
        if source is not None and frozen(source):
            nose, ears = {}, {'enabled': '立耳' in component(source)['形体']}
        elif old:
            nose, ears = old['nose'], old['ears']
    if ears.get("enabled") is False:
        check(set(patch.get("ears",{}))<={"enabled"},"开启耳朵后再给耳型参数")
        ears = {"enabled":False}
    pose = patch.get("pose",old.get("pose",{}))
    check(all(0<=x<=1 for x in pose.values()),"形态键权重需要 0–1")
    mesh,key = _head(raw,nose,ears,opts,old,out,report,source)
    # Estimate on the unedited base so dropping a stroke cannot retain its
    # influence on orbital depth. A side iris alone is not a frontal eye chart.
    if ref and 'eye_center' in ref['features_px'] and "recess" not in patch.get("eyes",{}):
        from character_portrait import eye_depth
        eye_depth(ref,mesh,eyes,metrics)
    revision = None
    if 'contour_request' in report or ('contour' in old and 'drop_contour' not in opts):
        from character_contour import revise
        mesh, revision, report['contour'] = revise(mesh, report.pop('contour_request', None),
                                                   None if 'drop_contour' in opts else old.get('contour'))
        if report['contour']['status'] in ('blocked', 'missing'):
            return dict(contour=report['contour'], verified=False, review_required=True, independent_acceptance=False)
    report["eye_recess_mm"] = eyes.get("recess",0.)
    recipe = dict(format=FORMAT,style=style,preset=preset,multiplier=density,cache_key=key,
                  blank_sha256=sha(out/"Blank.json"),pose=pose,eyes=eyes,mouth=mouth,nose=nose,ears=ears,
                  head={k:v for k,v in wire.external(params).items() if k in HEAD_OPTIONS.values()})
    if revision is not None:
        recipe['contour'] = revision
    if 'sculpt_base' in report:
        recipe['sculpt_base'] = report['sculpt_base']
    # Retain visibility limitations during local edits. Geometry is always
    # remeasured; a cached fit must never imply that an occlusion disappeared.
    notes = dict(old.get("reference_review",{}))
    if "front" in pics:
        notes["head"] = list((ref or {}).get("review",["standing_face_unobserved"]))
        if "outline_rejected_base_retained" in report["warnings"]:
            notes["head"].append("outline_rejected_base_retained")
    if "body_front" in pics:
        notes["body"] = report["standing"]["warnings"]
    recipe["reference_review"] = notes
    for entries in notes.values():
        report["warnings"].extend(entries)
    if body is not None:
        recipe["body"] = body
        recipe['body_provenance'] = report['standing']['provenance']
    suit = None
    if body:
        suit = old.get("study_suit",[.34,.37,.49])
        if front is not None:
            rgb = pics["body_front"][0]
            y = np.flatnonzero(front.any(1))
            start,end = np.rint(y[0]+np.ptp(y)*np.array([.30,.44])).astype(int)
            fabric = rgb[start:end][front[start:end]]
            if len(fabric)>100:
                suit = (np.median(fabric,axis=0)/255).round(4).tolist()
        check(type(suit) is list and len(suit)==3 and all(type(a) in (float,int) and 0<=a<=1 for a in suit),
              "无效的素体材质颜色")
        recipe["study_suit"] = suit
    dump(out/"Character.json",recipe)
    eye_options = {"eye_z":ez,**eyes}
    mouth_options = {"z":min(mz,111),**mouth}
    t = perf_counter()
    report["timing_ms"]["solve"] = round((t-started)*1000,2)
    parts,measured = assemble(mesh,form["格数"],metrics,eye_options,mouth_options,body,front,side,style,suit)
    check(set(parts[0]["shapes"])==set(KEYS),"缺少角色表情键")
    report.update(measured)
    if 'sculpt_base' in report:
        from character_sculpt import transfer_report
        report['sculpt_transfer'] = transfer_report(mesh, parts[0], report)
    if revision is not None:
        from character_contour import verify_assembly
        if not verify_assembly(parts, report, revision, mesh, eye_options):
            return dict(contour=report['contour'], verified=False, review_required=True, independent_acceptance=False)
        if report['contour']['target'] != 'outline':
            report['warnings'].append('contour_partial_target')
    if body is not None:
        report["warnings"].extend(measured["body"]["warnings"])
    if ref:
        report["observed_error"] = compare(ref,metrics,parts,report,out)
    report["timing_ms"]["topology"] = round((perf_counter()-t)*1000,2)
    t = perf_counter()
    preview(parts,report,pose,out)
    report["timing_ms"]["preview"] = round((perf_counter()-t)*1000,2)
    result = dict(deliverable="editable_blockout",independent_acceptance=False,generator_calls=report["generator_calls"],reused_head=report["reused_head"],
                  vertices=sum(len(p["v"]) for p in parts),objects=[p["name"] for p in parts],
                  expression_keys=list(parts[0]["shapes"]),full_body=body is not None,
                  draft=bool(opts.get("draft")),verified=False)
    if revision is not None:
        result['contour'] = {k:report['contour'][k] for k in ('status','target','assembled_peak_mm','replayed','budget')}
    if 'sculpt_base' in report:
        result['sculpt_base'] = report['sculpt_base']
    if body is not None:
        result.update(body_metrics=measured["body"],reused_body=report["reused_body"])
    if not opts.get("draft"):
        t = perf_counter()
        checks = export(parts,measured,pose,out,opts.get("glb",False))
        report["timing_ms"]["export"] = round((perf_counter()-t)*1000,2)
        dump(out/"Blender.json",checks)
        report["warnings"].extend(checks["issues"])
        result.update(verified=checks["verified"] and not checks["issues"],geometry_issues=checks["issues"],
                      sha256=checks["files"]["character.blend"],cold_processes=checks["cold_processes"])
    report["warnings"] = list(dict.fromkeys(report["warnings"]))
    result.update(review_required=bool(report["warnings"]),warnings=report["warnings"],timing_ms=report["timing_ms"])
    from character_view import write
    write(out,parts,report,pose)
    dump(out/"Measurements.json",report)
    return result


def command(args):
    if not args or args==["--help"]:
        return wire.RawReport(description()),0
    if args==["--schema"]:
        return wire.RawReport(schema()),0
    opts = parse(args)
    dest = Path(os.path.abspath(opts["output"]))
    for p in (*dest.parents,dest):
        check_path(p)
    check(dest.parent.is_dir() and not dest.exists(),"--output 需要已有父目录下未使用的新目录")
    with tempfile.TemporaryDirectory(dir=dest.parent,prefix=".character-") as tmp:
        out = Path(tmp)/"result"
        out.mkdir()
        result = _work(opts,out)
        if 'contour' in result and result['contour']['status'] in ('blocked', 'missing'):
            return wire.RawReport(result),2
        paths = dict(viewer_file="index.html",project="character.blend",glb_file="character.glb",character_recipe="Character.json",
                     head_blank_file="Blank.json",measurements="Measurements.json",preview_sheet="expressions.png",
                     blender_report="Blender.json",figure_sheet="figure.png",fit_chart="fit.svg")
        result.update({k:str(dest/name) for k,name in paths.items() if (out/name).exists()})
        result.update(character_dir=str(dest), result_file=str(dest/"Result.json"))
        dump(out/"Result.json",result)
        files = {f.name:sha(f) for f in out.iterdir() if f.is_file()}
        dump(out/"STATIC_ACCEPTANCE_STATUS.json",dict(pixel_provenance="FITTED",files=files,
             source="explicit inputs and native geometry",review_required=result["review_required"]))
        check(not dest.exists() and not dest.is_symlink(),"输出目录已被占用")
        out.rename(dest)
    blocked = result.get("geometry_issues") or opts.get("strict") and result["review_required"]
    return wire.RawReport(result),2 if blocked else 0
