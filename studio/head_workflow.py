"""Compose validated head commands without parsing shell text or rerunning user code."""
import json
import math
from pathlib import Path

# Also used by the bridge before Blender Python starts.
def check(ok, message):
    if not ok:
        raise ValueError(message)

# Public JSON subkeys. Heights on eyes and mouth are positions. The existing
# nose-height command controls projection, so give both meanings explicit names.
FACE = {
    "eyes": {"width": "eye_width", "gap": "eye_gap", "tip": "eye_tip", "height": "eye_height",
             "position": "eye_height"},
    "nose": {"width": "nose_width", "position": "nose_position", "projection": "nose_height",
             "height": "nose_height"},
    "mouth": {"width": "mouth_width", "height": "mouth_height", "position": "mouth_height",
              "corner": "mouth_corner"},
    "brows": {},
}
ALIASES = {"nose_projection": "nose_height", "eye_position": "eye_height", "mouth_position": "mouth_height"}


def flatten(data):
    """Map typed groups to the same flat options as CLI edits, rejecting duplicate assignments."""
    from head_options import EAR_KEYS, SIDES

    result, ops = {}, []

    def put(key, value):
        key = ALIASES.get(key, key)
        check(key not in result, "重复头面参数 " + key)
        result[key] = value

    for group, settings in data.items():
        if group not in (*FACE, "ears") or type(settings) is not dict:
            put(group, settings)
            continue
        check(settings, group + " 参数组不能为空")
        for sub, value in settings.items():
            if sub == "enabled":
                put(group, value)
            elif group == "ears":
                key = "ear_" + sub
                check(key in (*EAR_KEYS, *SIDES, "ear_preset", "ear_outline"), "未知耳型参数 " + sub)
                if key in SIDES and type(value) is dict:
                    side = {}
                    for k, v in value.items():
                        field = k if k.startswith("ear_") else "ear_" + k
                        check(field not in side, "单侧耳型参数重复 " + field)
                        side[field] = v
                    value = side
                put(key, value)
            elif sub == "strength":
                from morpheion_core.sculpt import FEATURE_GROUPS
                check(type(value) in (int, float) and 0 <= value <= 3, group + ".strength 需要 0–3")
                for label in sorted(FEATURE_GROUPS[group]):
                    ops.extend(["--强度", label, str(value)])
            else:
                check(sub in FACE[group], "未知五官参数 " + group + "." + sub)
                put(FACE[group][sub], value)
    return result, ops


def adjust_flags(args):
    """JSON edit mode is limited to head controls, never arbitrary command flags."""
    from cpp_cli import parameters
    from head_options import generation_details
    from morpheion_core import json_io as wire

    keys = [k for k in ("--adjust", "--参数") if k in args]
    if not keys:
        return args
    flag = keys[0]
    i = args.index(flag)
    check(len(keys) == args.count(flag) == 1 and i + 1 < len(args), "雕刻只接受一组 --adjust JSON 或文件")
    data = parameters(args[i+1])
    check(type(data) is dict and data, "--adjust 需要非空对象")
    values, ops = flatten(wire.external(data))
    lower = values.pop("lower_face_height", 0)
    check(type(lower) in (float, int) and math.isfinite(lower), "lower_face_height 需要毫米数")
    if lower:
        ops.extend(["--下脸高度", str(lower)])
    params = {wire.FIELDS.get(k, k): v for k, v in values.items()}
    flags = []
    generation_details(flags, params, extract_only=True)
    check(not params, "未知或仅生成时可用的调整项 " + "、".join(wire.external(params)))
    return [*args[:i], *ops, *flags, *args[i+2:]]


def request_argv(request):
    """Turn an explicit DSH head request into one auditable CLI invocation."""
    data = dict(request)
    check(data.pop("type", "head") == "head", "结构化造型目前支持 type=head")
    model = data.pop("model_id", None)
    mode = data.pop("action", "adjust" if model else "generate")
    check(mode in ("generate", "adjust", "sculpt"), "action 可用 generate 或 adjust")
    creating = mode == "generate"
    if creating:
        check(model is None, "生成不指定 model_id，续雕请用 adjust")
        args = ["generate", "head"]
        if "preset" in data:
            name = data.pop("preset")
            check(name in ("oval", "round", "long", "square", "heart", "chibi"), "未知脸型预设")
            args.extend(["--preset", name])
        if "multiplier" in data:
            density = data.pop("multiplier")
            check(type(density) is int and density in (1, 2), "multiplier 需要 1 或 2")
            args.extend(["--multiplier", str(density)])
    else:
        check(type(model) is str and model.strip() and not model.startswith("-"), "调整请提供 model_id 或配方")
        args = ["sculpt", model]
        add = data.pop("add_features", False)
        check(type(add) is bool, "add_features 需要布尔值")
        if add:
            args.append("head")
    if creating:
        if "fit" in data:
            targets = data.pop("fit")
            check(type(targets) is dict and targets, "fit 需要非空毫米目标对象")
            args.extend(["--fit", json.dumps(targets, allow_nan=False, separators=(",", ":"))])
        for name in ("fit_view","fit_tolerance","fit_steps"):
            if name in data:
                value = data.pop(name)
                check(type(value) is str and not value.startswith("-") if name=="fit_view" else
                      type(value) in (int,float) and math.isfinite(value), "无效拟合选项 " + name)
                args.extend(["--"+name.replace("_","-"),str(value)])
    key = "params" if creating else "adjust"
    if key in data:
        options = data.pop(key)
        check(type(options) is dict and options, key + " 需要非空对象")
        args.extend(["--" + key, json.dumps(options, ensure_ascii=False, allow_nan=False, separators=(",", ":"))])
    for name, values in (("style", ("stylized",)), ("inspect", ("head", "head-blank", "ear", "jaw"))):
        if name in data:
            v = data.pop(name)
            check(v in values, name + " 可用 " + "、".join(values))
            args.extend(["--" + name, v])
    for name in ("validate", "sample", "verbose"):
        if name in data:
            v = data.pop(name)
            check(type(v) is bool, name + " 需要布尔值")
            if v:
                args.append("--" + name)
    if "preview" in data:
        v = data.pop("preview")
        check(type(v) is bool or v in ("gray", "quick"), "preview 可用 true、gray 或 quick")
        if v:
            args.extend(["--quick"] if v == "quick" else ["--quick", "--gray"])
    if "export" in data:
        target = data.pop("export")
        check(type(target) is str and target.lower().endswith(".blend") and not target.startswith("-"),
              "export 需要新的 .blend 路径")
        args.extend(["--export", target])
    check(not data, "未知头面工作流参数 " + "、".join(data))
    return args


def outputs(args, *, sculpt):
    """Split optional final steps; a plain generate --quick still uses loft's native path."""
    flags = list(args)
    if sculpt:
        flags = adjust_flags(flags)
    preview, sample, target = [], False, None

    def take(option, count):
        i = flags.index(option)
        values = flags[i+1:i+1+count]
        check(flags.count(option) == 1 and len(values) == count and all(not x.startswith("--") for x in values),
              "缺值或重复 " + option)
        del flags[i:i+count+1]
        return values

    if "--export" in flags:
        target, = take("--export", 1)
        path = Path(target)
        check(path.suffix.lower() == ".blend" and path.parent.is_dir() and not path.exists() and not path.is_symlink(),
              "--export 请指定现有目录中的新 .blend 文件")
    split = sculpt or target or "--preview-size" in flags or "--形检" in flags or "--风格" in flags or (
        set(flags) & {"--快览", "--样件"} and ("--回装" in flags or {"--快览", "--样件"} <= set(flags)))
    if split and "--样件" in flags:
        take("--样件", 0)
        sample = True
    if split and "--快览" in flags:
        take("--快览", 0)
        preview = ["--快览"]
        for option, count in (("--灰模", 0), ("--输出", 1), ("--视角", 1), ("--对照", 1), ("--preview-size", 2)):
            if option in flags:
                preview.extend(["--定尺寸" if option == "--preview-size" else option, *take(option, count)])
    if preview or target or sample:
        check(not set(flags) & {"--配方", "--网格", "--list-ears", "--出图"} and (sculpt or "--列" not in flags),
              "预览、样件或导出需要可编辑的模型结果")
    if "--preview-size" in flags:
        raise ValueError("--preview-size 需配合 --quick 宽 高")
    return flags, (preview, sample, target)


def keep_generation_options(result, argv):
    """Retain direct edits on a suggested retry. Do not repeat file output."""
    retry = result.get("generation_retry_argv")
    if not retry or "--try-params" in argv or "--reuse" in argv or "head_fit" in result:
        return
    flags = list(argv)
    params = {}
    if "--params" in flags:
        value = flags[flags.index("--params")+1]
        if not value.lstrip().startswith("{"):
            return
        params = json.loads(value)
    for option, count in (("--export", 1), ("--output", 1), ("--preview-size", 2), ("--reference", 1),
                          ("--angles", 1), ("--sample", 0), ("--quick", 0), ("--gray", 0)):
        if option in flags:
            i = flags.index(option)
            del flags[i:i+count+1]
    for flag in ("--skull-arc", "--contour-blend"):
        if flag not in retry:
            continue
        value = retry[retry.index(flag)+1]
        key = flag[2:].replace("-", "_")
        if key in params:
            params[key] = float(value)
        elif flag in flags:
            flags[flags.index(flag)+1] = value
        else:
            flags.extend([flag, value])
    if params:
        flags[flags.index("--params")+1] = json.dumps(params, ensure_ascii=False, separators=(",", ":"))
    result["generation_retry_argv"] = flags
    result.pop("generation_retry_scope", None)


def finish(result, code, tasks, run):
    """Only deliver successful results. Export is last and always verified."""
    if not isinstance(result, dict) or code:
        return result, code
    model = result.get("雕刻码") or result.get("标识")
    if not model:
        check(not any(tasks), "本次没有可供预览或导出的模型")
        return result, code
    result["标识"] = model
    preview, sample, target = tasks
    completed = []
    ref = model
    for name, args in (("preview", preview), ("sample", ["--样件"] if sample else []), ("export", target)):
        if not args:
            continue
        try:
            if name == "export":
                row, rc = run(["交付导出", ref, target, "--verify"])
                result.update({k: row[k] for k in ("project", "工程", "verified", "sha256", "issues_found") if k in row})
            else:
                row, rc = run(["放样", model, *args])
                if name == "preview":
                    result.update({k: row[k] for k in ("images", "preview_sheet", "sheet_columns", "sheet_usage",
                                                      "clipped", "output_dir", "图像") if k in row})
                elif not rc:
                    ref = row["样件"]
                    result["样件"] = ref
            if rc:
                raise ValueError(str(row.get("提示") or row.get("issues_found") or row.get("error_code") or
                                     ("快览裁切" if row.get("clipped") else "复验未通过")))
            completed.append(name)
        except (ValueError, OSError, RuntimeError) as exc:
            # The edit itself was accepted. Do not ask the caller to reapply a delta.
            result.update(output_failure=name, completed_outputs=completed, 错误=str(exc)[:480],
                          resume_sculpt_id=model, edit_committed=True)
            return result, 2
    if completed:
        result["completed_outputs"] = completed
    return result, 0
