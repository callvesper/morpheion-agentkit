"""Public discovery metadata. Templates name explicit inputs and never run commands."""

from dataclasses import dataclass

from command_catalog import COMMANDS, GROUPS, SESSION, checks
from morpheion_core.core import check
from morpheion_core.pages import location
from recipes import HEAD_OPTIONS


@dataclass(frozen=True)
class Tool:
    use: str
    args: str
    review: str
    page: str = ""
    words: str = ""


# Each entry describes a user task. Where a panel handles only part of an
# operation, it is a related page, not a claim of identical CLI/UI support.
TOOLS = {
    "generate": Tool(
        "参数曲面生成",
        "source.cpp --params params.json",
        "仅用可信代码，量尺寸与采样误差",
        "起稿",
        "函数面 参数化",
    ),
    "loft": Tool(
        "沿轴截面放样", "recipe.json --validate", "量宽深、封口与相邻截线", "起稿", "旋钮 截面变形 圆截面 zebra 斑马纹"
    ),
    "stock": Tool(
        "分件提取与试装",
        "extract assembly.json selection.json",
        "核对接口、依赖和原位复原",
        "通用件",
        "零件 带绑定分件",
    ),
    "preview": Tool("约束试修", "D_ID --unique", "检查原峰、邻区与撤笔", "曲面", "代理回传 局部试修"),
    "brush": Tool("单笔约束修形", "D_ID MODE ID MM AMOUNT", "对照保护点、体量和外溢", "曲面", "推拉 抓取 平滑 重塑 smooth reshape"),
    "layers": Tool("逐层撤回和迁移", "D_ID --replay", "核对原笔、点序与复原", "", "图层 撤层"),
    "series": Tool(
        "连续雕刻与联解",
        "assembly.json operations.json --validate",
        "逐笔核对固定区和相邻姿势",
        "连雕",
        "多笔 刻痕",
    ),
    "adaptive": Tool(
        "批量推拉",
        "recipe.json --stroke points.json --validate",
        "比较格纹、过冲和保护点",
        "曲面",
        "批量笔",
    ),
    "bake": Tool(
        "静态笔转可动配方", "assembly.json controls.json strokes.json", "检查形态开关、联动与同号点"
    ),
    "sculpt": Tool(
        "头坯与自定义层雕刻", "recipe.json --list", "查看正侧轮廓、首交与撤回",
        words="下半脸 缩脸 下巴 颏 唇颏 去褶 眉心 面颊 脸颊 下颊 下唇 嘴角 口周 光顺 平滑 风格化 二次元 重定位 "
              "chin cheek lower-face-height --smooth --soften-crease below-lip mouth-corner lower-cheek "
              "--style stylized --reanchor --passes 五官开关 眼位 鼻位 嘴宽 调耳 耳廓 --ear-left --ear-right --eyes --nose --mouth"
    ),
    "fit": Tool("多档目标贴合", "assembly.json controls.json fit.json", "复测未拟合姿势和静区"),
    "smooth": Tool("线性形态顺角", "assembly.json controls.json requests.json", "核对限移、折角和保护点"),
    "stitch": Tool(
        "闭合开口", "assembly.json controls.json requests.json", "核对遮挡、间隙和中间帧", "", "合口"
    ),
    "cloth": Tool(
        "裁片布量与垂褶",
        "panels.json --motion steps.json",
        "查固定行、垂长、伸缩与层间接触",
        "裁片",
        "布料 衣褶 裙摆 垂感",
    ),
    "transfer": Tool("骨差转移和柔摆", "--trial scene.blend table.json", "核对根部、末端、回位", "转移"),
    "drape": Tool("随线叠片", "--trial scene.blend table.json", "复测自由边与起边层距", "叠片", "多层纱"),
    "flare": Tool("轴向扩口", "--trial scene.blend table.json", "检查缝边与保护行", "扩口", "喇叭袖"),
    "cladding": Tool(
        "随面双层覆片", "--trial scene.blend table.json", "复测承载面、厚度和单撤", "覆层", "内衬"
    ),
    "allowance": Tool(
        "衣片局部放量", "--trial scene.blend table.json", "看缝边、固定行和峰帧", "适衣", "联片"
    ),
    "hem": Tool("裁片改摆", "--trial scene.blend table.json", "复测滞后与已有修改层", "改摆"),
    "ornaments": Tool(
        "饰件分层装配", "recipe.json --motion motion.json", "核对挂点、刚性与摆动间隙", "饰组", "饰品 翼片"
    ),
    "locks": Tool(
        "引导线生成发片", "guide.json --motion dynamic.json", "复测发根与转头遮挡", "发束", "头发"
    ),
    "groom": Tool(
        "发束层次与收幅",
        "--trial scene.blend table.json",
        "检查连通、截面变化与机位遮挡",
        "梳理",
        "发束断层",
    ),
    "strand": Tool(
        "按弧长调整主束和附丝", "--trial scene.blend table.json", "复测固定根段和同层夹露", "梳理"
    ),
    "surface-scan": Tool(
        "曲面折痕扫描、曲率与斑马纹", "model.blend --object NAME", "检查双尺度峰位、邻区、保护点和未测区域", "曲面",
        "光顺 光滑 平滑性 表面质量 曲面质量 反射条纹 曲率图 折痕热力图 曲面诊断 双尺度 扫描 inspect_surface.scan "
        "curvature smoothness zebra crease heatmap hinge ROI roi-box .blend 表面折痕"
    ),
    "diagnose": Tool(
        "曲面折痕扫描（兼容名）", "recipe.json --validate", "同 surface-scan，报告诊断用 report-diagnose", "曲面", "异常点"
    ),
    "report-diagnose": Tool("读取测量报告并诊断", "--report report.json", "检查缺测、阻塞和后续检查项目", words="报告复诊 量测诊断"),
    "inspect": Tool("按截线模板形检", "recipe.json profiles.json --validate", "对照原稿，分开缺测与超限",
                    words="head-blank 裸坯 头坯形检"),
    "station": Tool(
        "固定点多尺度测站",
        "recipe.json --area area.json",
        "核对触边、邻向与多层命中",
        "迁移复查",
        "采样不足",
    ),
    "detail": Tool(
        "局部曲率与折痕",
        "recipe.json --point ID --radius MM --validate",
        "同窗复查邻域和转折转移",
        "",
        "凹坑 台阶 小坑 曲面细检",
    ),
    "outline": Tool(
        "目标轮廓偏差",
        "recipe.json --target target.json --tolerance MM",
        "复看留出行和缺测",
        "",
        "外形 剪影",
    ),
    "region": Tool("选区与保护区", "recipe.json --guard guard.json", "检查分区范围、边界与邻点"),
    "assembly": Tool(
        "静态装配间隙", "recipe.json --part PART --neighbor OTHER", "查面间交叉和层距", "", "组装"
    ),
    "protect": Tool(
        "同姿前后与分层读数",
        "--capture controls.json capture",
        "protect capture/recipe.json review，查邻环、区外和撤回",
        "保护",
        "保护区 黑线 区外位移 分角法线 挪折",
    ),
    "review": Tool("上一笔原峰复核", "D_ID --region", "看峰位是否转移和保护是否失效", "曲面"),
    "probe": Tool("样件图点定位", "record.json X Y", "核对像素和同机位表面"),
    "view": Tool("单视窗检查", "assembly.json --rulers view.json", "正侧对照首交与共深"),
    "views": Tool("多视向对照", "assembly.json cameras.json", "核对不同视角遮挡与出框"),
    "grid": Tool(
        "格纹拉伸检查", "recipe.json --rulers window.json", "对照原笔与邻区方向差", "曲面", "笔刷痕"
    ),
    "rig": Tool(
        "骨架姿态与驱动回放",
        "assembly.json controls.json binding.json",
        "查姿势峰值、插值与归零",
        "骨架复查",
    ),
    "weights": Tool(
        "比较调权和补形",
        "--compare assembly.json controls.json binding.json target.json",
        "比较原样、留出误差、保护与撤回",
        "",
        "蒙皮 权重反求",
    ),
    "motion": Tool("动作中间帧扫段", "assembly.json controls.json --steps 4", "查误带、静区和穿插", "起稿"),
    "phase": Tool("骨链相位对照", "table.json", "核对峰时刻和返回", "屈伸"),
    "overlap": Tool(
        "关节搭盖分区审计", "--audit audit.json", "同角度看内褶、外露、厚度和回程", "", "膝窝 弯管 折返"
    ),
    "sections": Tool(
        "关节同姿剖面",
        "sections.json cuts",
        "先用 sections --get-track track.json capture 取轨，复切缺测站",
        "",
        "膝盖 屈肘",
    ),
    "flex": Tool(
        "两骨滚滑与量链",
        "--preflight audit.json",
        "用 flex --trial scene.blend table.json 复测段长、折角与回位",
        "屈伸",
        "旋腕 轴扭",
    ),
    "joint": Tool("关节受压补形", "--preflight audit.json", "先判运动方式，另验挤压与自然褶", "关节"),
    "hinge": Tool("限制局部折角", "recipe.json", "对照相邻边和硬保护", "关节"),
    "relay": Tool("补形压缩与回传", "recipe.json", "查映射和留出姿势误差", "", "双轴 应变"),
    "response": Tool("附骨联动", "recipe.json", "检查启停、滞后和整批撤回", "联动"),
    "contact": Tool(
        "多件相穿、失联与近接",
        "--scan scene.blend pairs.json --write hits.json",
        "按配对复现峰帧，在过渡处加密",
        "碰撞",
        "穿模 穿插 间隙 支撑 打滑",
    ),
    "interpose": Tool("间帧补样", "--trial scene.blend table.json", "核对补量、邻件和单撤", "补样"),
    "cohort": Tool("多件刚性同移", "--trial scene.blend table.json", "复测组内点距与组外碰撞", "同移"),
    "mesh": Tool(
        "布线与跨密度迁移",
        "recipe.json operations.json --validate",
        "复测开边、同站形差与同姿误差",
        "布线",
        "环切 减面 降面 LOD",
    ),
    "refine": Tool("局部补点", "B_ID --validate", "核对原笔、过渡角和回退", "迁移复查"),
    "compare": Tool(
        "跨密度动作追峰",
        "T_ID --peak-search --dense",
        "检查分段峰值、密采与漏峰",
        "迁移复查",
        "误差峰值 动作峰值",
    ),
    "measure": Tool("装配量尺", "assembly.json rulers.json", "对齐单位、姿势和测站", "量体"),
    "scan": Tool("连续截面搜索", "recipe.json", "核对开链、多层和窗口裁切", "扫截"),
    "ratios": Tool("标高和比值", "recipe.json", "核对轴向和骨段基准", "扫截"),
    "profile": Tool("前后侧线分解", "recipe.json", "核对曲率和换向", "扫截"),
    "benchmark": Tool("等比参照比较", "current.json reference.json", "核对尺度和缺测", "扫截"),
    "body": Tool("全身骨段围度", "recipe.json output-dir", "核对来源分组与姿势", "", "身材比例"),
    "curves": Tool(
        "体表四缘曲线", "recipe.json output-dir", "核对真正驱动轴与踝上收束", "", "小腿 腕掌 腿型"
    ),
    "hip": Tool(
        "胯部形体预制与运动",
        "review --preset preset.json --track track.npz --center ID",
        "复查随动、翻面与体量",
    ),
    "init": Tool("起稿阶段查询", "--verbose", "核实各步求值和未测项", "起稿"),
    "plan": Tool("按症状或报告找工具", "--report report.json", "按同站读数复诊，文字不作验收"),
    "dataset": Tool(
        "采集测量与成对盲评",
        "collect job.json output-dir",
        "核实分组与人工选择",
        "",
        "快渲 深度图 法线图 偏好",
    ),
    "example": Tool("独立配方示范", "knob", "仅供演练，换用明确输入"),
    "report": Tool("只读报告及比较变化", "report.json --level summary", "用 --pointer 取分区，--level raw 保留完整值"),
    "audit": Tool("按会话复盘工具成本", "--session latest --bottlenecks", "区分本地活动与 --dsh 宿主记录"),
    "export": Tool("导出放样或现有工程并冷开复验", "input.json output.blend --verify", "inspect --delivery output.blend --spec spec.json", words="样件 交付 独立工程"),
    "project": Tool("从动作样件导出独立工程", "SAMPLE_ID", "从副本冷开检查依赖"),
    "sample": Tool("原图取色", "image.png palette.json", "核对色站和明暗差", "配色"),
    "material": Tool("材质与细纹", "recipe.json", "核对 UV、接缝和多光照", "配色"),
    "grade": Tool("材质换色", "--trial scene.blend table.json", "核对共享指派和撤回", "调色"),
    "edition": Tool("接续调色", "--trial scene.blend table.json", "核对前层与逐层撤回", "调色"),
    "slot": Tool("按件分槽", "--slots scene.blend OBJECT", "核对当前槽与共享保护", "调色"),
    "glass": Tool("薄玻璃和纱", "--trial scene.blend table.json", "核对底材、明暗底板和单撤", "调色"),
    "camera": Tool("机位与布光", "recipe.json", "核对画幅和原场景恢复", "摄影"),
    "pick": Tool("实拍像素取面", "mesh.json", "回查机位、面号与三维点", "摄影"),
    "rim": Tool("局部轮廓边", "--capture edge.json", "检查遮挡和裁框假边", "摄影"),
    "cover": Tool("机位投影遮挡", "recipe.json", "复查前景、并列与出框", "摄影"),
    "gallery": Tool(
        "同机位同灯版本对比", "manifest.json --check", "核对同帧、实拍来源与配对", "", "样册 同灯对照"
    ),
    "burst": Tool("连续实拍", "scene.blend table.json --preflight", "查漏帧和点位轨迹", "摄影"),
    "figure": Tool("人体测量与比例建议", "list", "分组参考，保留缺面和姿态差异", "", "面部 眼睑 肩胸 足弓"),
}

# Specialized inputs that cannot be substituted for the default template.
MODES = {
    "generate character": Tool(
        "原画自动拟合、独立眼口拓扑与全身反求", "--front face.png --output output-dir",
        "看正侧轮廓、眼唇间距、表情键和 Blender 冷开自交。身体参考图单独传 --body-front。",
        "起稿","原画拟合 自动拟合 角色建模 角色生成 头像 眼口拓扑 眼球 眼睑 眨眼 嘴角 唇环 口腔 牙齿 张嘴 微笑 "
               "形态键 表情 表情键 全身拟合 身体轮廓 单人 站姿 头身接缝 颈圈 角色素体 正侧面 三视图 "
               "character shape keys blink mouth_open smile glb --front --body-front --body-side --draft --glb"),
    "generate head": Tool(
        "参数化头坯生成与脸型预设", "--preset oval", "用 --list 查参数，先测 inspect FILE head-blank，再接 sculpt FILE head",
        "起稿", "头模 底坯 颅面 头型 头部 三庭 颏弧 颅顶 降顶 头顶 颅顶联动 后枕 应变系数 圆脸 方脸 长脸 心形脸 Q版 "
               "头坯反求 截面反求 头部拟合 尺寸拟合 标尺 颏底 颅深 颅宽 下颌联动 轮廓对照 --fit --fit-view --fit-tolerance --fit-steps "
               "head.cpp cranium.cpp cranium head_basis parametric presets oval round long square heart chibi "
               "耳型 耳朵 精灵耳 横展耳 飞机耳 自定义轮廓 耳根 耳廓 五官 分组 开关 眼睛 鼻子 嘴巴 "
               "elf horizontal airplane ear ears --ear-preset --list-ears --ear-outline --ear-params --features "
               "--eye-height --nose-position --mouth-height "
               + " ".join(HEAD_OPTIONS) + " " + " ".join(HEAD_OPTIONS.values())
    ),
    "views --quick": Tool("工程 CPU 多角度快览", "model.blend --output output-dir", "查看轮廓与遮挡，材质和透明另验", words="快渲 无显卡"),
    "loft --quick": Tool("放样 CPU 多角度快览", "recipe.json --output output-dir", "核对形体，正式光影用 --render", words="快渲 无显卡"),
    "inspect --projection": Tool(
        "独立投影验收，核对最终网格与原画", "model.blend --spec check.json --output output-dir",
        "分开看正面、侧面和留出视角。记录人工接受或退回决定。", "曲面",
        "独立验收 留出视角 正交投影 轮廓误差 眼睑曲线 唇线 眼睑验收 人工接受 原图对比 projection holdout silhouette"
    ),
    "inspect --delivery": Tool(
        "冷开验收工程尺寸与拓扑", "input.blend --spec spec.json", "核对实际场景单位、世界坐标、量测范围和偏差",
        words="交付 单位 尺寸精度 包围盒 网格清单 网格名称 --list inventory dimensions_mm bounds_mm"
    ),
    "preview --fit": Tool("原网锚点试修", "job.json output-dir", "同站复测邻环、反例和归零，另查装配"),
    "preview --rank": Tool(
        "三角网格局部候选排序", "job.json output-dir", "另给法线目标和装配做 --validate，检查邻圈和归零"
    ),
    "contact --balance": Tool(
        "支撑受力与换重", "--scan scene.blend support.json", "加密支撑相，另用 contact --scan 检查相穿"
    ),
    "detail --surface": Tool("对照参考面试形", "recipe.json --trial", "按同一采样点复测原面和试形"),
    "detail --chord": Tool("径向弦高", "recipe.json --trial", "同尺度看弦高、缺测和新增异常"),
    "mesh --lod": Tool(
        "多姿势减面", "--capture spec.json output-dir", "用 mesh --lod --check 复测同姿峰值、保护与接触"
    ),
    "flex --twist": Tool("沿前臂分布轴扭", "patch.json", "同轴量宽厚，叠加屈腕并回位"),
    "relay --coupled": Tool("双轴联合应变", "recipe.json --measure", "复测同面单动、组合和留出"),
    "dataset render": Tool("几何快渲", "job.json output-dir", "同机位比较深度、法线与轮廓"),
    "outline --fit": Tool("正交外壳放样", "design.json", "用留出行查外缘，另查间隙"),
    "weights --inverse": Tool(
        "权重反求", "assembly.json controls.json binding.json target.json", "分开校准与留出误差"
    ),
    "figure face": Tool(
        "面部剖面和开口", "--section anchors.json --mesh skin.npz --patches", "按同半径复查曲率与截断"
    ),
    "figure face --preset": Tool(
        "眼睑开口遮挡", "lid.json --mesh skin.npz --inside globe.npz", "按开口编号检查漏点与闭合过渡"
    ),
    "figure upper": Tool("肩胸测量", "--capture capture", "同外展角查肩线和截面"),
    "figure foot": Tool("足踝测量", "--capture foot.json", "提踵、回落和前掌支撑"),
}
NEXT = {
    "inspect": "--delivery 真实工程与规格",
    "loft": "--validate 或 --sample",
    "surface-scan": "双尺度折痕扫描",
    "diagnose": "双尺度诊断",
    "sections": "剖面测量",
    "protect": "取样或分区复查",
    "outline": "对照轮廓",
    "overlap": "--audit",
    "joint": "受压或 --preflight",
    "flex": "关节弧或 --preflight",
    "relay": "--coupled",
    "contact": "--scan 或 --balance",
    "preview": "--fit 或 --rank",
    "hinge": "折角测量",
    "cloth": "--motion",
    "detail": "--surface 或 --chord",
    "weights": "--compare",
}
# Only these specific input templates return a supported report. A base
# command can have additional modes listed in NEXT but no usable default.
DIRECT = frozenset(
    {
        "inspect --delivery",
        "loft",
        "surface-scan",
        "diagnose",
        "sections",
        "protect",
        "outline",
        "overlap",
        "joint",
        "flex",
        "relay --coupled",
        "contact",
        "contact --balance",
        "preview --fit",
        "preview --rank",
        "hinge",
        "cloth",
        "weights",
        "detail --chord",
        "detail --surface",
    }
)
SESSIONS = {
    "start": "启动本安装的空场景后台",
    "status": "查询后台和环境，不主动启动。未探测时可用 start。status --log --days 2 查本机记录",
    "refresh": "在已运行的空场景中刷新工具",
    "stop": "关闭本安装的独立后台",
    "plugins": "查看独立 Blender 插件仓库、构建和联测说明",
}


def spec_for(key):
    return MODES[key] if key in MODES else TOOLS[key]


def template(key):
    spec = spec_for(key)
    return f"{key} {spec.args}"


def card(key):
    op = key.split()[0]
    spec = spec_for(key)
    result = dict(用途=spec.use, 输入模板=template(key), 实件复查=spec.review, 相关侧栏=location(spec.page))
    if key == "generate character":
        result.update(example_argv=["generate","character","--output","actor-01","--draft"],
                      help_argv=["help","generate","character"])
    if key == "generate head":
        result.update(example_argv=["generate", "head", "--list"], help_argv=["help", "generate", "head"],
                      fit_argv=["generate","head","--fit-view","rulers.html"],
                      ear_argv=["generate", "head", "--list-ears"])
    if key == "inspect":
        result["blank_argv"] = ["inspect", "FILE", "head-blank", "--validate"]
    if key == "loft":
        result["zebra_render"] = "loft D_ID --render --zebra"
    if key == "inspect --projection":
        result.update(example_argv=["inspect","--projection","--example"],documentation="projection.md")
    if key == "inspect --delivery":
        result.update(inventory_argv=["inspect", "--delivery", "model.blend", "--list"],
                      inventory_help="mesh_inventory 按名称列出世界毫米尺寸 dimensions_mm 和包围盒 bounds_mm。")
    if key == "surface-scan":
        result.update(example_argv=["surface-scan","model.blend","--object","Head","--view","-Y","--maps","scan-01"],
                      recipe_argv=["surface-scan","D_ID","--validate"],
                      compare="--reference BEFORE [--reference-object NAME]，--roi-box X0 Y0 Z0 X1 Y1 Z1 世界毫米",
                      documentation="inspection.md")
    if op in NEXT and (op == key or key in DIRECT):
        result["可加 --next"] = NEXT[op]
    tests = [f"{v} {op}" for v, names in checks().items() if op in names]
    if key == "mesh --lod":
        tests = ["verify mesh --lod"]
    elif key == "preview --rank":
        tests = ["python3 -B release.py --check"]
    if tests:
        result["工具试片"] = tests
    if key == op:
        more = [k for k in MODES if k.startswith(op + " ")]
        if more:
            result["专项"] = more
    return result


def _keyword_hits(keys, terms):
    """Rank first by number of distinct terms, then by specificity of each match."""
    scores = {}
    for key in keys:
        spec = spec_for(key)
        label = COMMANDS.get(key, "")
        use, hints, page = spec.use.casefold(), spec.words.casefold(), location(spec.page).casefold()
        names, aliases = key.split(), hints.split()
        hits = []
        for term in terms:
            if term == label or term in names:
                hits.append(4)
            elif term in use or term in aliases:
                hits.append(3)
            elif term in key or term in label or term in hints:
                hits.append(2)
            elif term in page:
                hits.append(1)
        if hits:
            # Preserve the scan shortcut for shared keywords like zebra and 光顺.
            # Head blanks take precedence over editing when the query only names the blank.
            shortcut = key == "surface-scan" and max(hits) >= 3 or (
                key == "generate head" and any(t in {"头坯", "脸型", "底坯", "head", "耳型", "五官", "耳廓"} for t in terms)
            )
            scores[key] = (len(hits), sum(hits), shortcut)
    return sorted(scores, key=scores.get, reverse=True), scores


def lookup(words, verbose=False):
    """Search the public catalog, including the same Chinese names used in group help."""
    term = " ".join(" ".join(words).split()).casefold()
    keys = list(TOOLS) + list(MODES)
    if not term and not verbose:
        return dict(
            工具={k: spec_for(k).use for k in keys},
            匹配=True,
            展开="help --index WORD 或 help --index --verbose",
        )
    featured = {}
    if term in GROUPS:
        keys = list(GROUPS[term])
    elif term:
        from discovery import named_tool, search_terms
        from interface import TOPICS
        named = named_tool(term)
        if named in TOOLS and named != term:
            # An embedded generic verb can be a keyword too ("曲面 smooth zebra").
            named = None
        if named and named in TOPICS and named not in TOOLS:
            from discovery import primary_key
            from planning import _single
            named = primary_key(_single(TOPICS[named]))
        exact = [named] if named else [k for k in keys if term in (k, COMMANDS.get(k))]
        if exact:
            keys = exact
        else:
            terms = search_terms(term)
            keys, scores = _keyword_hits(keys, terms)
            if len(terms) > 1:
                # The wire serializer sorts object keys. Keep relevance in an explicit array.
                featured["search_ranking"] = keys
                if keys and (len(keys) == 1 or scores[keys[0]] > scores[keys[1]]):
                    featured["首选工具"] = keys[0]
        if keys and keys[0] in ("surface-scan", "generate head", "generate character", "inspect --projection"):
            item = card(keys[0])
            ear_query = "耳" in term or any(t in {"ear", "ears", "airplane", "elf", "horizontal", "--list-ears"}
                                         or t.startswith("--ear-") for t in term.split())
            example = item["ear_argv"] if "ear_argv" in item and ear_query else item["example_argv"]
            if "fit_argv" in item and any(t in term for t in ("反求","拟合","标尺","--fit","轮廓对照")):
                example = item["fit_argv"]
            featured.update(首选工具=keys[0], example_argv=example)
    if term in ("diagnose", "surface-scan", "report-diagnose", "诊断"):
        featured.update(geometry_command="surface-scan", report_command="report-diagnose",
                        bridge_hint="DSH diagnose 只读测量报告。网格用 execute 的 argv 调 surface-scan。")
    return dict(
        工具={k: card(k) for k in keys}, **featured,
        匹配=bool(keys),
        说明="模板需替换显式输入。相关面板只覆盖部分功能。",
    )


check(set(TOOLS) == set(COMMANDS) | {"figure"} and set(SESSIONS) == set(SESSION), "工具索引缺项")


def present(name, data, verbose):
    """Keep recipe objects intact when expanded. Never truncate a usable recipe."""
    if name not in TOOLS or not isinstance(data, dict):
        return data
    from starters import STARTERS, guide
    result = data.copy()
    if name in STARTERS:
        result["starter"] = guide(name)
    if not verbose:
        # Keep small, previously copyable examples (including rim and flex).
        hidden = [
            k
            for k, v in data.items()
            if isinstance(v, (dict, list)) and (name == "cloth" or name in STARTERS or len(str(v)) > 1600)
        ]
        if hidden:
            for key in hidden:
                result.pop(key)
            result["展开配方"] = dict(命令=f"help {name} --verbose", 字段=hidden)
    if name in NEXT:
        result["可加 --next"] = NEXT[name]
    result["相关侧栏"] = location(TOOLS[name].page)
    return result


def guidance(result):
    """Label the legacy example fields separately from work on explicit inputs."""
    from interface import describe

    result = describe(result)
    if result.get("匹配") is False or "建议" not in result:
        return result
    if "待查" in result:
        first = result["待查"][0]["入口"]
        result["实模入口"] = first
        for key in ("建议", "编辑入口", "复查入口"):
            cmd = result.get(key, "").removeprefix("./cli ")
            if "--example" in cmd or cmd.startswith(
                ("verify ", "test ", "example ", "hip example", "loft samples/", "outline --fit samples/")
            ):
                result.setdefault("工具试片", {})[key] = cmd
        direct = {template(k) for k in DIRECT}
        for row in result["待查"]:
            if row["入口"] in direct:
                row["诊断"] = "--next"
    result.update(
        模式="首测引导",
        诊断入口="plan --report report.json",
        实模说明="按待查逐项替换显式输入。未执行，试片只验证工具。",
    )
    return result
