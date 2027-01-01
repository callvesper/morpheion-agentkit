"""Expand text hints into an ordered checklist. Never infer permission or acceptance."""

import re

from command_catalog import COMMANDS
from tool_index import MODES, TOOLS, spec_for, template

LABELS = {label: op for op, label in COMMANDS.items()}
# The same labels and templates serve search, free-text planning and structured checks.
USES = {spec_for(k).use: k for k in (*TOOLS, *MODES)}
CATEGORY_LABELS = dict(曲面质量="surface_quality", 尺寸精度="dimensional_accuracy",
                       拓扑完整性="topology", 运动变形="deformation", 交付检查="delivery")
PROTECTION = (("轮廓", "preserve_silhouette"), ("UV", "preserve_uv"), ("权重", "preserve_weights"))

# Specific modes have different input contracts even within the same command.
RANKING = r"候选.{0,16}(?:排序|排名|预筛|排队)|(?:排序|预筛).{0,8}候选"
SIGNALS = (
    ("surface-scan", r"曲面扫描|表面折痕|曲面折痕|光顺检查|曲率图|斑马纹|反射条纹|inspect_surface\.scan|\b(?:curvature|zebra|crease)\b"),
    ("sections", r"(?:肩部|肩峰|关节|肘部|膝部).{0,5}(?:尖角|台阶|突折)"),
    ("protect", r"未回位|未复位|不能回位|归零残差|恢复.{0,8}残留"),
    ("outline", r"轮廓.{0,6}(?:偏差|误差|偏离)"),
    ("inspect --delivery", r"尺寸(?:精度|偏差|误差|验收)|冷开.{0,12}(?:依赖|工程|尺寸)|交付.{0,10}(?:检查|冷开|验收)"),
    ("detail", r"曲面.{0,4}(?:起皱|凹凸|折痕)"),
    ("ratios", r"截面.{0,5}比例|比例.{0,5}标高"),
    ("preview --rank", RANKING),
    ("detail --chord", r"径向弦高|多方向弦高|弦高试修"),
    ("detail --surface", r"曲面试形|参考面试修|按参考面修"),
    ("mesh --lod", r"减面|降面|降低面数|减少面数|网格简化|\blod\b"),
    ("compare", r"追峰|漏峰|(?:误差|形差|法向|映射|动作)峰值"),
    (
        "protect",
        r"(?:保护区|固定区|保护点|邻环).{0,7}(?:动了|漂移|移位|跑了|变化|变形)|区外位移|保护邻区|邻区保护",
    ),
    ("protect", r"黑线|暗边|阴影断层|分角法线"),
    ("contact", r"穿模|穿手|穿脚|穿肤|穿袖|相穿|穿插|装配失联|碰撞检查"),
    ("contact --balance", r"换重|压力中心|支撑受力|(?:脚底|足底).{0,4}打滑"),
    (
        "flex --twist",
        r"旋腕.{0,7}(?:变细|瘪|缩|扁|变形)|前臂拧|扭转(?:缩|塌)|前臂.{0,5}(?:扭转|拧转).{0,5}(?:细|瘪|缩)",
    ),
    ("relay --coupled", r"(?:双轴|双髋|两髋|左右髋).{0,12}(?:联合|应变|组合|耦合|超限)"),
    ("cloth", r"(?:垂褶|垂感|布量|衣褶|褶距)|(?:裙摆|袖身|袖口|衣料|袖子).{0,6}(?:太硬|僵硬|发硬|不自然)"),
    ("cover", r"机位遮挡|投影遮挡|遮挡检查"),
    ("groom", r"发束层次|(?:发束|头发).{0,6}(?:断层|断开|收幅)"),
    ("dataset render", r"快渲|深度图|法线图|几何快检"),
    ("dataset", r"盲评|偏好采集|采集.{0,6}(?:网格|样本)|成对评选"),
    ("gallery", r"同灯对照|同机位.{0,6}(?:对比|对照|比较|前后)|同灯.{0,6}(?:对比|前后)"),
    ("curves", r"(?:小腿|腕掌).{0,9}(?:轮廓|收束|四缘|宽厚|峰位)|踝上收束"),
    ("mesh", r"环切|重布线|高低模迁移"),
    ("loft", r"沿轴.{0,8}截面|圆截面|旋钮|截面放样"),
    ("figure face --preset", r"闭眼漏|眼球漏|虹膜漏|眼睑合缝"),
    ("overlap", r"(?:膝窝|肘窝|屈膝|屈肘|深屈|关节).{0,10}(?:弯管|折返|内褶|过平|搭盖)"),
)
# Do not turn the absence of a symptom into another task. Never strip negative
# motion intent (e.g. 禁止搭盖) before the joint parser has read the whole clause.
NEGATED = re.compile(r"(?:无需|不要|跳过|不做|不用|不必|不考虑|不需要|禁止)(?!.*(?:搭盖|留隙|刚性))")
ABSENT = re.compile(
    r"(?:没有|未见|无|并无|不存在)(?:发生|出现|明显|新的)?(?:穿插|相穿|穿模|碰撞|黑线|暗边|失联|打滑)"
)
DIVIDER = re.compile(
    r"[，,；;。！!、\n]+|同时|并且|另外|以及|而且|还要|并检查|外加|但(?:是)?|\s+and\s+", re.IGNORECASE
)
PRIORITY = {
    "protect": 0,
    "contact": 1,
    "overlap": 2,
    "sections": 2,
    "contact --balance": 2,
    "mesh --lod": 3,
    "mesh": 3,
    "dataset": 3,
    "dataset render": 3,
    "preview --fit": 6,
    "preview --rank": 6,
    "compare": 7,
    "gallery": 8,
}


def primary_key(row):
    from interface import syntax

    for field in ("建议", "编辑入口"):
        command = syntax(row.get(field, "")).removeprefix("./cli ").removeprefix("help ")
        for name in sorted(MODES, key=len, reverse=True):
            if command == name or command.startswith(name + " "):
                return name
        first = command.split(" ", 1)[0]
        if first in TOOLS:
            return first
    return None


def exact(term):
    name = term.strip().lower()
    if name in MODES or name in TOOLS:
        return name
    return LABELS.get(name) or USES.get(term.strip())


def negated(text):
    return NEGATED.search(text) or re.search(r"\b(?:not|avoid|skip|without|never|no)\b", text)


def search_terms(term):
    """Only split keyword queries. Negations must not promote the excluded tool."""
    if negated(term):
        return (term,)
    parts = re.split(r"[\s,，、;；]+", term)
    return tuple(dict.fromkeys(w for w in parts if w)) or (term,)


def named_tool(term):
    """Recognize an explicit, whitespace-delimited catalog ID within a description."""
    from interface import TOPICS
    lower = " ".join(term.lower().split())
    if negated(lower):
        return None
    if lower in TOOLS or lower in MODES:
        return lower
    # Do not lift a verb from a path or a free-form English sentence.
    if not re.search(r"[一-鿿]", lower):
        return None
    padded = f" {lower} "
    modes = [k for k in MODES if f" {k} " in padded]
    ids = {k for k in lower.split() if k in TOOLS or k in TOPICS}
    if modes:
        longest = max(modes, key=len)
        return longest if all(k in longest.split() for k in ids) else None
    return next(iter(ids)) if len(ids) == 1 else None


def indexed(key):
    op = key.split()[0]
    return dict(
        验收=0, 范围="显式输入", 建议=template(key), 编辑入口="./cli help " + op, 保护=spec_for(key).review
    )


def expand(text, single):
    """Keep the existing specialist's detail. Collect independent requests separately."""
    from interface import TOPICS

    # Validate the entire request before splitting, even if a clause is excluded.
    initial = single(text)
    if "workflow" in initial or "检索" in initial:
        return initial

    # A weak conjunction also joins one term ("调权和补形"). Split it only
    # when both sides independently identify a task. Retain the whole plan.
    def recognized(fragment):
        return (
            exact(fragment)
            or fragment.lower() in TOPICS
            or any(re.search(pattern, fragment, re.IGNORECASE) for _, pattern in SIGNALS)
            or primary_key(single(fragment))
        )

    parts = []
    for fragment in DIVIDER.split(text):
        terms = [
            x.strip()
            for x in re.split(r"和|并(?!面)|与|同时|还需|再查|只查|只检查|(?<=\s)\+(?=\s)", fragment)
            if x.strip()
        ]
        if len(terms) > 1 and all(recognized(t) for t in terms):
            parts.extend(terms)
        elif fragment.strip():
            parts.append(fragment.strip())
    active = [(n, ABSENT.sub("", t).strip()) for n, t in enumerate(parts, 1) if not NEGATED.search(t)]
    active = [(n, t) for n, t in active if t]
    clean = "，".join(t for _, t in active)
    if not clean:
        return dict(匹配=False, 验收=0, 只诊断=True, 查阅="help plan", 缺少="请指定仍需检查的目标")
    if [v for _, v in active] != parts:
        initial = single(clean)
    candidates = {}
    unknown = []
    guards = []
    explicit = {}
    from intent_plan import GOALS, GUARDS
    for num, part in active:
        if re.search("保护|保持|保留|锁定", part):
            for label, code in PROTECTION:
                if label in part.upper() and code not in guards:
                    guards.append(code)
        hint = named_tool(part)
        if hint and hint != part.lower():
            topic = single(TOPICS[hint]) if hint in TOPICS and hint not in TOOLS else None
            key = primary_key(topic) if topic else hint
            if key:
                explicit[num] = (key, topic or indexed(key))
    if len(active) == 1 and explicit:
        initial = next(iter(explicit.values()))[1]

    def add(key, detail=None, origin=None):
        if key:
            item = candidates.setdefault(key, [detail or indexed(key), []])
            if origin and origin not in item[1]:
                item[1].append(origin)

    base = primary_key(initial)
    ranking = re.search(RANKING, clean) is not None

    def relevant(key):
        # The generic brush-mark rule also matches "批量" + "网格".
        if key == "grid" and ranking and "格纹" not in clean:
            return None
        return key

    # The single-topic parser may have picked an unrelated fallback across
    # categories. Keep only the requested clauses on a typed checklist.
    if all(part in CATEGORY_LABELS and not exact(part) for _, part in active):
        base = None
    base = relevant(base)
    add(base, initial)
    if ranking:
        add("preview --rank")
    for num, part in active:
        if num in explicit:
            name, detail = explicit[num]
            add(name, detail, num)
            continue
        if part in CATEGORY_LABELS and not exact(part):
            add(GOALS[CATEGORY_LABELS[part]].routes[0], origin=num)
            continue
        row = initial if len(active) == 1 else single(TOPICS.get(part.lower(), part))
        key = relevant(primary_key(row))
        named = exact(part)
        signals = [k for k, pattern in SIGNALS if re.search(pattern, part, re.IGNORECASE)]
        if ranking and re.search("候选|排序|预筛", part):
            signals.append("preview --rank")
        if "画线" in part or "绘制" in part:
            signals = [k for k in signals if k != "protect"]
        if guards and re.search("保护|保持|保留|锁定", part) and any(t in part.upper() for t,_ in PROTECTION):
            signals.append("protect")
        if named and (not key or part in LABELS and key != named):
            add(named, origin=num)
        if key:
            add(key, row, num)
        for mode in signals:
            add(mode, origin=num)
        if not (key or named or signals) and row.get("匹配") is False:
            unknown.append(num)
    if not candidates:
        return initial
    # Keep scan and balance as independent tasks even though both use contact.
    if "preview --fit" in candidates and "preview" in candidates:
        del candidates["preview"]
    if {"mesh --lod", "motion", "compare"} <= candidates.keys() and not re.search("试笔|误带|笔触", clean):
        del candidates["motion"]

    order = sorted(candidates, key=lambda k: PRIORITY.get(k, 5))
    first = order[0]
    # Preserve established exact-topic and single-symptom contracts.
    if (
        len(active) == 1
        and base in candidates
        and "mesh --lod" not in candidates
        and not ("contact" in candidates and base in ("preview --fit", "preview --rank", "relay --coupled"))
    ):
        first = base
    if len(active) == 1 and clean in LABELS and LABELS[clean] in candidates and base != "sections":
        first = LABELS[clean]
    order.remove(first)
    order.insert(0, first)
    result = dict(candidates[first][0])
    tasks = []
    for key in order:
        spec = spec_for(key)
        task = dict(入口=template(key), 复查=spec.review)
        if len(parts) > 1:
            task["子句"] = candidates[key][1]
        tasks.append(task)
    result.update(首选工具=first.split()[0], 待查=tasks)
    if guards:
        result["约束"] = [{"requirement": code, "review_hint": GUARDS[code]} for code in guards]
    if len(active) == 1 and explicit:
        result["selection_reason"] = "explicit"
        if first == "project":
            result["alternatives"] = ["export", "inspect --delivery"]
    if unknown:
        result["未识别子句"] = unknown
    if len(tasks) > 1:
        result["工具组合"] = list(dict.fromkeys([k.split()[0] for k in order] + result.get("工具组合", [])))
        result["只诊断"] = True
    modes = {row["运动方式"] for row, _ in candidates.values() if "运动方式" in row}
    if "待判断" in modes or len(modes) > 1:
        result["只诊断"] = True
        result["运动方式"] = "待判断"
        # Never recycle a single explicit mode across two distinct requests.
        for step in result.get("步骤", []):
            if "运动方式" in step:
                step["运动方式"] = "待判断"
            if step.get("阶段") == "判别":
                step["检查"] = result["判别"]["待判断"]
    return result
