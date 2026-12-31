"""Joint intent and structural case retrieval. No project or asset discovery."""

import re


# Queries select guidance only. In particular, the word "overlap" cannot grant
# a collision exception in an actual recipe.
MODES = {
    "刚性": "给出限值.刚性误差mm，核对枢轴、骨长、段内形状和相穿。",
    "留隙": "给出分区.间隙两侧和正的限值.最小间距mm。独立件的间距上下限另用 contact。",
    "搭盖": "给出内褶框mm，声明搭盖区、外露区和折线mm，另给参照或应搭盖姿势。只允许指定内褶穿入。",
    "待判断": "只诊断。对照设计与实测运动，确认贴合、分开或允许内褶交叠后再选方案。",
}
MODE_TERMS = {
    "刚性": r"刚性|刚体|\brigid\b",
    "留隙": r"留隙|留缝|正间隙|正间距|留(?:出)?间隙|\b(?:gap|clearance)\b",
    "搭盖": r"搭盖|内部交叠|内褶交叠|允许交叠|\boverlap\b",
}
UNSURE = re.compile(
    r"待判断|待定|不确定|未知|是否|能否|可否|还是|取消|禁止|避免|不.{0,6}"
    r"(?:刚性|刚体|搭盖|交叠|留隙|留缝|间隙|间距|overlap)"
    r"|[?？吗]|(?:\b(?:no|not|unknown|without|avoid|unsure|either|or)\b)"
)
JOINTS = {
    "膝": r"(?<!及)膝(?!裙)|髌骨|髌前|\b(?:knees?|kneecap|patella|popliteal)\b",
    "肘": r"肘|\belbows?\b",
    "肩": r"肩关节|肩臂|肩领边|腋根|腋窝|抬臂|举臂|肩.*(?:前伸|外展|平举)|\bshoulders?\b",
    "腕": r"腕关节|屈腕|弯腕|\bwrists?\b",
    "指": r"指关节|\bfingers?\b",
    "髋": r"髋关节|屈髋|髋屈|\bhips?\b",
    "踝": r"屈踝|\bankles?\b",
}
FOCUS = {
    "膝": "同角度查髌前转弯、膝窝深度与上下缘切线，分看前后过渡宽度和长轴。",
    "肘": "沿上臂和前臂分段，查肘尖外弧、肘窝和两侧收束。分开屈伸、旋转与屈腕。",
    "肩": "垂臂与抬臂同机位对照肩峰至肘。查前后腋褶、肩顶测窗和原材料主伸缩。",
    "腕": "分看腕背至掌根的转折、前臂扭转与袖口。叠加握拳再回位。",
    "指": "从指根到下一节同段比较中线、厚度与反弯，复查掌根、指缝和甲片。",
    "髋": "髋前、臀下和两侧分开复切，查腿根展褶、坐姿压缩和邻腿。",
    "踝": "对照足底实际倾角，复查踝前压缩、跟部弧线、支撑与鞋口。",
    "关节": "按实测折转角对齐两段，分开外弧与内褶，复切中线和厚度。",
}
AUDIT_EXAMPLE = ("overlap --example sample", "overlap --audit sample/audit.json example-audit")


def _case(key, parts, symptom, failed, worked, proof, tools):
    return dict(
        编号=key,
        部位=parts.split(),
        症状=symptom,
        失败=failed,
        成功=worked,
        复测=proof,
        工具=tools.split(),
    )


# Paired observations. A successful diagnosis is scoped to the listed evidence.
# Keep this a closed index, independent of the working directory and input names.
CASES = (
    _case(
        "knee-arc",
        "膝",
        "深屈时膝前过平，膝窝像弯管，邻段塌陷",
        "只盯围度和零相交，整圈增厚使内褶消失。",
        "同角度分看髌前外弧和膝后材料折返，能分清前侧变平与后侧缺褶。",
        "按关节中心与骨段长度对齐，从伸直到深屈再回落。对照前后缘、两侧切线和折返位置。",
        "sections overlap flex joint",
    ),
    _case(
        "fold-contact",
        "膝 肘 指",
        "内褶搭盖与外露穿插混在一起",
        "只看剖线交点，或丢掉所有共享一点的面碰撞，会漏检穿入。",
        "用三维交段分开内褶和区外，再单列应分离的两面，能定位外露破面。",
        "保留共享一点的候选，检查交段端点和边界，斜后视核对外轮廓及过渡帧。",
        "overlap sections hinge",
    ),
    _case(
        "elbow-cuff",
        "肘 腕",
        "屈肘叠加旋腕后袖口穿手",
        "单独屈肘未相交，组合姿势仍会穿过手腕。",
        "分开上游随动与腕端释放，在同一衣片校正过渡，能保住袖根并消除所测穿插。",
        "双侧从垂臂到屈肘，逐步叠加旋腕、屈腕和握拳。按对象对回看袖内、袖缘和皮肤。",
        "sections flex contact allowance protect",
    ),
    _case(
        "shoulder-root",
        "肩",
        "抬臂腋根压扁，肩峰有台阶",
        "量肩窗截掉峰顶，调低单点峰值后相邻材料仍成片压短。",
        "复核窗口边界，沿原蒙皮重分配带动范围，用同一批材料面定位残余压缩。",
        "垂臂、外展和前伸同机位正侧俯对照，查前后腋褶、颈根、肩峰和压短覆盖面积。",
        "figure sections flex weights protect",
    ),
    _case(
        "collar-edge",
        "肩",
        "肩领边没有穿肤却有短折",
        "只查间隙，或每次改锚点都换静止基准，会漏掉局部压短。",
        "沿原领边重配少量贴肤锚点与余量，固定原材料面对照能区分初始松量与动态挤压。",
        "同一组面分别比原静态、新静态和动作，查两端接缝、领缘、纹理、邻饰和撤回。",
        "contact allowance hinge protect",
    ),
    _case(
        "joint-gap",
        "关节",
        "刚性装配一处贴合，另一处脱开或留隙过大",
        "把每个接点都写进同一条备选配对，一处命中会掩盖其余失联。",
        "分区逐点声明必接或近接，能分别定位错接、相穿和正间隙越界。",
        "逐配对复测开合、止挡、半帧和复位，确认受测两面和最近点归属。",
        "contact protect",
    ),
)


def _parts(text):
    return [name for name, pattern in JOINTS.items() if re.search(pattern, text)]


def _terms(text):
    # Keep English word boundaries for mixed input such as "knee搭盖".
    return re.sub(r"(?<=[a-z])(?=[一-鿿])|(?<=[一-鿿])(?=[a-z])", " ", text.strip().casefold())


def _matches(case, word):
    if word in ("joint", "关节"):
        return True
    if any(word == c["编号"] for c in CASES):
        return word == case["编号"]
    if word in ("sleeve", "cuff") or "袖" in word:
        return case["编号"] == "elbow-cuff"
    if "领边" in word or word == "collar":
        return case["编号"] == "collar-edge"
    if re.search(MODE_TERMS["刚性"], word) or re.search(MODE_TERMS["留隙"], word):
        return case["编号"] == "joint-gap"
    parts = _parts(word)
    shared = bool(set(parts).intersection(case["部位"]))
    if re.search(MODE_TERMS["搭盖"], word):
        return "overlap" in case["工具"] and (not parts or shared)
    return shared or any(word in str(value) for value in case.values())


def case_index(text):
    """An explicit query may use a case id, joint, symptom, outcome or tool."""
    text = _terms(text)
    marker = re.search(r"\bjoint[-_ ]cases?\b|关节案例|\bcases?\b|案例|反例", text)
    if not marker:
        return None
    if marker[0] in ("案例", "反例", "case", "cases") and not (
        _parts(text)
        or "关节" in text
        or re.search(MODE_TERMS["搭盖"], text)
        or re.fullmatch(r"(?:成功|失败)?案例|反例", text)
    ):
        return None
    query = text[: marker.start()] + " " + text[marker.end() :]
    success = re.search(r"成功|正例|\bsuccess\b", query)
    failure = re.search(r"失败|反例|\bfail(?:ure)?\b", text)
    query = re.sub(r"成功|失败|正例|反例|\b(?:success|fail(?:ure)?)\b", " ", query)
    words = query.split()
    rows = []
    for case in CASES:
        if not all(_matches(case, word) for word in words):
            continue
        row = {k: v.copy() if isinstance(v, list) else v for k, v in case.items()}
        if bool(failure) != bool(success):
            row.pop("成功" if failure else "失败")
        if row["编号"] == "knee-arc":
            trial = [dict(命令=AUDIT_EXAMPLE[0], 退出码=0)]
            if "成功" in row:
                trial.append(dict(命令=AUDIT_EXAMPLE[1], 退出码=0, 通过=True))
            if "失败" in row:
                trial.append(
                    dict(
                        命令="overlap --audit sample/negative.json",
                        退出码=2,
                        通过=False,
                        检查="分别定位弯管、塌陷和过平。",
                    )
                )
            row["试片"] = trial
        rows.append(row)
    return dict(
        验收=0,
        范围="独立试样",
        说明="实测和试片的结构摘要。成功仅指所列诊断或修正，需在本次输入复测。",
        检索="plan joint-cases [编号 | 部位 | 症状 | 工具] [成功 | 失败]",
        案例=rows,
        参考="joint_plan.md",
    )


def recommend(text):
    """Return None for non-joint topics and pre-existing specialist plans."""
    text = _terms(text)
    modes = [k for k, pattern in MODE_TERMS.items() if re.search(pattern, text)]
    parts = _parts(text)
    garment = bool(re.search(r"袖|领边|肩带|\b(?:cuff|sleeve|collar)\b", text))
    if garment and not parts and re.search(r"前臂|旋腕|扭腕|腕掌|手腕|\bforearm\b", text):
        parts = ["腕"]
    if modes:
        if "踝" in text and "踝" not in parts:
            parts.append("踝")
        if "指" in text and "指" not in parts:
            parts.append("指")
    if text == "骨架与关节" or re.search(r"压缩回传|受压回传|单键回传", text):
        return None
    if not modes and re.search(r"踝关节|关节弧|关节滚滑|关节体量", text):
        return None
    if not parts and not re.search(r"关节|\bjoints?\b|\bhinge\b", text):
        if "搭盖" not in modes and text not in (*MODES, "rigid", "gap", "clearance"):
            return None
        if garment or re.search(
            r"uv|纹理|贴图|衣|布|摆|裙|图层|胶合|饰件|头发|接缝|layer|texture|cloth", text
        ):
            return None
    if not parts:
        parts = ["关节"]
    mode = modes[0] if len(modes) == 1 and not UNSURE.search(text) else "待判断"
    overlap = "搭盖" in modes and "搭盖外缘" not in text
    primary = "overlap" if overlap else "sections"
    if garment:
        primary = "contact"
    elif text in ("关节折角", "hinge"):
        primary = "hinge"
    collapse = primary == "sections" and bool(re.search("坑|凹陷|塌陷|凸起", text))
    return _guide(primary, parts, mode, garment, collapse)


def _guide(primary, parts, mode, garment, collapse):
    # Existing collapse plans link to the dynamics workbench and protection check.
    poses = "poses" if collapse else "output-dir"
    start = {
        "sections": "sections --example " + poses,
        "overlap": AUDIT_EXAMPLE[0],
        "contact": "contact --scan project.blend pairs.json --write report.json",
        "hinge": "help hinge",
    }
    checks = [
        dict(阶段="判别", 命令="help overlap", 检查=MODES[mode]),
        dict(
            阶段="取轨",
            命令="sections --get-track track.json captured",
            条件="尚无同格式毫米轨迹",
            检查="显式指定网格、骨链与时刻。首姿为基准，逐姿核对同点序、同三角面。",
        ),
        dict(
            阶段="剖面",
            命令="sections sections.json sections-out",
            轨迹="captured/track.npz",
            检查=" ".join(FOCUS[k] for k in parts),
        ),
        dict(
            阶段="相交",
            命令="overlap --audit audit.json audit-out",
            轨迹="captured/track.npz",
            运动方式=mode,
            同配方预检=["joint --preflight audit.json", "flex --preflight audit.json"],
            检查="逐姿查三维交段分区、材料折返、外弧和缺测。复看区外面比和折角。",
        ),
        dict(
            阶段="邻件",
            命令=start["contact"],
            条件="有分件或明确的近接配对",
            检查="逐对核对相穿、失联与正间距。保留接近、峰值、分离和回程。",
        ),
        dict(
            阶段="保护",
            命令="protect --capture controls.json proof",
            条件="已有前后或分层控制",
            检查="同姿势采样原件与调整结果，保留邻区和静止基线。",
        ),
        dict(
            阶段="复查",
            命令="protect proof/recipe.json review",
            条件="已完成保护取样",
            检查="按原测站同机位回看，单列邻环、区外与撤回误差。",
        ),
    ]
    options = {
        "flex": "中线偏斜先核对滚滑、轴向和沿段宽厚。",
        "joint": "受压时查主伸缩和体量，闭环缺失单列。",
        "hinge": "局部折角对照原折痕，核对共边两侧。",
        "weights": "蒙皮主导时比较原权重和重配结果，另测未参与拟合的姿势。",
    }
    if mode == "刚性":
        options = {
            "flex": "只用量链核对刚段和转轴。",
            "rig": "分开骨架、装配与止挡误差，避免用软面补形改刚段。",
            "cohort": "同组附件应刚性随动时核对相对距离。",
        }
    if mode == "留隙":
        options["contact"] = "对独立表面逐对声明近接和正间距范围，检查失联及意外相穿。"
    if "肩" in parts:
        options["figure"] = "用 figure upper 核对直立肩峰与量窗，动作另测。"
    if garment:
        options["allowance"] = "先验皮肤和随动，再量裁片余量与缝边。"
    if mode in ("刚性", "留隙"):
        relevant = [c for c in CASES if c["编号"] == "joint-gap"]
    elif parts == ["关节"]:
        relevant = [
            c for c in CASES if "overlap" in c["工具"] or (mode == "待判断" and "关节" in c["部位"])
        ]
    else:
        relevant = [c for c in CASES if set(parts).intersection(c["部位"])]
    cases = [
        dict(编号=c["编号"], 症状=c["症状"], 查阅="plan joint-cases " + c["编号"]) for c in relevant
    ]
    section_example = [start["sections"], f"sections {poses}/recipe.json example-sections"]
    audit_example = list(AUDIT_EXAMPLE)
    examples = (
        audit_example + section_example if primary == "overlap" else section_example + audit_example
    )
    return dict(
        验收=0,
        范围="独立试样",
        部位=parts,
        运动方式=mode,
        只诊断=mode == "待判断",
        判别=MODES.copy(),
        建议=start[primary],
        编辑入口="./cli help dynamics" if collapse else "./cli help " + primary,
        复查入口="verify protect" if collapse else "verify " + primary,
        工具组合=list(dict.fromkeys(["sections", "overlap", *options, "contact", "protect"])),
        步骤=checks,
        示例步骤=examples,
        按症状选用=options,
        流程=[
            "先辨运动方式。检索词仅选择说明，实际许可由配方声明。待判断只诊断。",
            "取静止、过渡、问题姿势和回程。sections.json 与 audit.json 显式引用同一 captured/track.npz。",
            "原蒙皮、已有修形和附件分层复查。确认方式和成因后再改对应来源，复测相邻角度和原动作。",
        ],
        保护="独立示例不代替实测。多层和缺测不连线，工具复验不代表模型通过。",
        案例=cases,
        案例索引="plan joint-cases",
        参考="joint_plan.md",
    )
