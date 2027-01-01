"""Measurement-first planning. No project discovery, shell execution or natural-language matching."""

import math
from collections import defaultdict
from dataclasses import dataclass

from morpheion_core.core import check

SCHEMA = "formkit.measurements.v1"
PHASES = ("rest", "pose", "axis_a", "axis_b", "combined", "return", "holdout")
MOTIONS = ("unknown", "rigid", "gap", "fold")
# Priority is a dependency order, never a probability or an aesthetic score.
# The first token of each template names an actual public command.
DELIVERY = "inspect --delivery model.blend --spec checks.json"
ACTIONS = {
    "delivery_dependency": (
        0, "保护", DELIVERY,
        "独立交付要求未满足。核对外链文件和链接库，在副本中消除外部依赖后冷开复测。",
    ),
    "delivery_execution": (
        0, "保护", "help inspect",
        "冷开时拦截了自动执行。保持禁用脚本，核对交付副本是否依赖脚本驱动。",
    ),
    "delivery_topology": (
        0, "保护", DELIVERY,
        "求值网格计数超过规格上限。按超限项检查网格、开口和修改器，在副本修正后用原规格复测。",
    ),
    "delivery_missing": (
        2, "补测", DELIVERY,
        "核对缺项对应的对象、场景单位、表面、测量高度带或规格限值，冷开补测。缺测不能推断尺寸偏差。",
    ),
    "delivery_relation": (
        1, "定位", DELIVERY,
        "部件间距或接触对数超限。按两件名称检查悬空、接触和预留间隙，同姿复测。表面相离不能排除整体内含。",
    ),
    "delivery_dimension": (
        3, "定位", DELIVERY,
        "对照目标值与带符号偏差，核对世界坐标缩放和测量区间。直径需同时满足 X、Y 跨度和径向直径。修改副本后按原规格复测。",
    ),
    "delivery_review": (
        6, "复查", "help inspect",
        "已给读数未见超限。核对工程与规格摘要、外部依赖要求及未覆盖的验收项，保留原件。",
    ),
    "rank_target": (2, "补测", "help preview", "排序没有足够的法线目标数据。先给原样上限、最小降幅和邻圈余量。"),
    "rank_check": (5, "专项", "preview --rank job.json checked --validate",
                   "初筛保留了候选。给出装配、摘要与姿势，独立回读实际形变和归零。"),
    "rank_reject": (4, "归因", "help preview", "没有候选满足已给条件。保留原样，分查保护、邻圈与位移限制。"),
    "loft_edge": (2, "补测", "help mesh", "对照设计开口与求值边界，核实加厚、接缝或未说明的网格提示。"),
    "topology": (
        0,
        "保护",
        "mesh recipe.json --validate",
        "核对原点号、退化面、接线和面向，再建立同拓扑对照。",
    ),
    "restore": (
        0,
        "保护",
        "protect --capture controls.json capture",
        "先恢复原状态并复读同号点，暂停试修。",
    ),
    "escape": (
        0,
        "保护",
        "protect capture/recipe.json review",
        "定位保护点和跨界边，缩小作用域，复查两侧邻环。",
    ),
    "regression": (
        0,
        "保护",
        "protect --capture controls.json capture",
        "拒绝当前试形，同姿复测反例，定位退化来源。",
    ),
    "mode": (
        1,
        "判别",
        "joint --preflight audit.json",
        "按设计和同姿参照声明刚性、留隙或内褶搭盖。交点数不能决定许可。",
    ),
    "coverage": (
        2,
        "补测",
        "sections poses/recipe.json cuts",
        "同站复切缺测或多层截面，分开闭环、开口和重合层。",
    ),
    "measure_control": (
        2,
        "补测",
        "protect --capture controls.json capture",
        "按同一测站取得启停、目标、邻环和复原的可比读数。",
    ),
    "measure_contact": (
        2,
        "补测",
        "contact --scan scene.blend pairs.json --write contact.json",
        "补齐接触配对、近接范围和运动中间时刻。",
    ),
    "measure_load": (
        2,
        "补测",
        "contact --balance --scan scene.blend support.json --write support-out.json",
        "补齐支撑相、实测轨迹和质量数据。",
    ),
    "view": (
        2,
        "补测",
        "outline mesh.json --target target.json --tolerance MM --verbose",
        "补齐标定、视向、留出站和允许偏差。",
    ),
    "sampling": (
        2,
        "补测",
        "detail recipe.json --point ID --radius MM --validate",
        "按原测点补正交截线和相邻尺度，先排除采样不足。",
    ),
    "relay_detail": (
        2,
        "补测",
        "relay --coupled recipe.json --measure --verbose",
        "补充同面单动和双动读数，分离单轴与组合超限。",
    ),
    "detail_audit": (
        2,
        "补测",
        "overlap --audit audit.json --verbose",
        "读取逐姿判形项目和实测值，摘要未覆盖全部异常。",
    ),
    "protect_detail": (
        2,
        "补测",
        "protect capture/recipe.json review --verbose",
        "读取分区、分层和峰点明细，不能从拦截总数确定成因。",
    ),
    "cloth_limits": (
        2,
        "补测",
        "cloth panels.json --motion steps.json --verbose",
        "按材料设定应变和垂长目标，比较固定点与自由边，当前没有合格限值。",
    ),
    "self_contact": (
        0,
        "保护",
        "help contact",
        "定位新增交段，检查两片材料和邻接关系。普通网格先撤回出错试形，需要内褶搭盖时改用分区轨迹复核。",
    ),
    "limits": (2, "补测", "plan --schema", "补齐实测值或项目限值。不得套用其它形体的阈值。"),
    "motion_samples": (
        2,
        "补测",
        "protect --capture controls.json capture",
        "同一测站补齐静止、两轴各自运动和组合测量，使用相同限值。",
    ),
    "contact": (
        3,
        "定位",
        "contact --scan scene.blend pairs.json --write contact.json",
        "按异常时刻和配对核对严格穿入、失联或间隙，保留合法接触。",
    ),
    "exposed": (
        0,
        "保护",
        "overlap --audit audit.json --verbose",
        "核对禁穿区、外露区、折线归属及交段两端，不能扩大豁免区。",
    ),
    "rigid": (
        3,
        "定位",
        "rig assembly.json controls.json binding.json",
        "核对枢轴和刚段绑定，优先排除刚体运动误差。",
    ),
    "balance": (
        3,
        "定位",
        "contact --balance --scan scene.blend support.json --write support-out.json",
        "在实际换重、滑移和支撑不足处补子帧与载荷。",
    ),
    "inactive": (
        4,
        "归因",
        "protect --capture controls.json capture",
        "核对实际控制值、驱动和选区，确认同姿开关是否有响应。",
    ),
    "layers": (
        4,
        "归因",
        "protect --capture controls.json capture",
        "对照原形、两层单开和双开。联动残差不能单独归给某一层。",
    ),
    "shading": (
        4,
        "归因",
        "protect --capture controls.json capture",
        "比较同点的几何面与分角法线，再固定机位分离材质和灯光。",
    ),
    "coupled": (
        5,
        "专项",
        "relay --coupled recipe.json --verbose",
        "核实双轴模型与同号对应，联合求解并复核留出姿势和邻面。",
    ),
    "envelope": (
        5,
        "专项",
        "relay --coupled recipe.json --envelope range.json --verbose",
        "加密未覆盖区间，保留安全余量。",
    ),
    "flex": (
        5,
        "专项",
        "flex recipe.json --verbose",
        "按同角度比较过渡宽度、折返和轴心滚滑，核对开关前后及邻段。",
    ),
    "thickness": (5, "专项", "joint recipe.json --verbose", "复查受压段、随动厚度、外弧和相邻截面。"),
    "strain": (
        5,
        "专项",
        "weights --compare assembly.json controls.json binding.json target.json --verbose",
        "对比原样、调权、补形与组合方案，在未参与拟合的姿势复查。",
    ),
    "hinge": (
        5,
        "专项",
        "hinge recipe.json --verbose",
        "查原折线两侧及邻面折角，排除转折移位，保留设计褶。",
    ),
    "outline": (
        5,
        "专项",
        "loft recipe.json --validate",
        "按同站宽厚与中心线改外形，用独立截线复测开口和外缘。",
    ),
    "cloth": (
        5,
        "专项",
        "cloth panels.json --motion steps.json",
        "核实悬挂点、自由边、布长和层间弧长，另查接触和回程。",
    ),
    "surface": (
        5,
        "专项",
        "detail --surface recipe.json --trial --output trial",
        "在固定视向与参照面上试修，复测邻区和另一视角。",
    ),
    "local": (
        5,
        "专项",
        "preview --fit job.json review",
        "回到原件调整锚点与影响区，保持独立反例，在原网格复测。",
    ),
    "transfer": (5, "专项", "plan section-fit", "比较原网格与回传测站，降低粗化层数或增加独立锚点。"),
    "read_control": (
        4,
        "归因",
        "protect capture/recipe.json review --verbose",
        "取样已完成。比较原始开关、分层影响、保护和复原数值。",
    ),
    "review_fit": (
        5,
        "专项",
        "detail --chord recipe.json --verbose",
        "使用相同参照和测站复核弦高，区分自然起伏和新增异常。",
    ),
    "shape_check": (
        6,
        "复查",
        "outline mesh.json --target target.json --tolerance MM --verbose",
        "已测保护或接触没有要求改形的证据。若外观仍有问题，用独立目标轮廓判别。",
    ),
    "installation": (
        6,
        "复查",
        "help contact",
        "原网格试修在所测范围内未发现需重做的项目。若有关联件，核对装配间隙与动作。",
    ),
    "verify": (
        6,
        "复查",
        "help protect",
        "保持原件或已选方案，核对未采样姿势、实际轮廓和装配。无证据支持继续修形。",
    ),
}

# Units are part of the contract. Numeric limits always come from the input.
METRICS = {
    "position": ("mm", "local"),
    "outline": ("mm", "outline"),
    "thickness": ("mm", "thickness"),
    "transition": ("mm", "flex"),
    "volume": ("ratio", "thickness"),
    "curvature": ("1/mm", "surface"),
    "surface": ("mm", "surface"),
    "fold": ("mm", "flex"),
    "crease": ("deg", "hinge"),
    "normal": ("deg", "shading"),
    "strain": ("ratio", "strain"),
    "area": ("ratio", "thickness"),
    "interaction": ("mm", "layers"),
    "clearance": ("mm", "contact"),
    "penetration": ("mm", "contact"),
    "locked": ("mm", "escape"),
    "rollback": ("mm", "restore"),
    "transfer": ("mm", "transfer"),
    "slip": ("mm", "balance"),
    "support": ("mm", "balance"),
    "drape": ("mm", "cloth"),
    "rigidity": ("mm", "rigid"),
    "counterexample": ("mm", "regression"),
}


# Missing values require an appropriate measurement, not a proposed correction.
ACQUIRE = {
    "view": {"outline"},
    "coverage": {"thickness", "volume", "fold", "transition", "area"},
    "measure_contact": {"clearance", "penetration"},
    "measure_load": {"slip", "support"},
    "sampling": {"curvature", "surface", "crease"},
    "cloth_limits": {"drape"},
}


def schema():
    return {
        "schema": SCHEMA,
        "metrics": {k: unit for k, (unit, _) in METRICS.items()},
        "phases": PHASES,
        "motion": MOTIONS,
        "axes": ["single", "dual", "unspecified"],
        "example": example(),
        "说明": "同一 scope 代表同一基线、材料测站和可比动作组。value=null 表示缺测。min、max 按项目提供。",
    }


def example():
    return {
        "schema": SCHEMA,
        "axes": "dual",
        "readings": [
            {
                "scope": "patch-01",
                "phase": phase,
                "metric": "strain",
                "unit": "ratio",
                "value": v,
                "max": 1.5,
            }
            for phase, v in zip(("rest", "axis_a", "axis_b", "combined"), (1.0, 1.14, 1.27, 1.56))
        ],
    }


@dataclass(frozen=True)
class Finding:
    rule: str
    fact: dict
    excess: float = 0.0


class Evidence:
    def __init__(self):
        self.findings = []
        self.info = []
        self.source = 0
        self.sources = []
        self.blend_scans = set()

    def add(self, rule, *, excess=0.0, **details):
        self.findings.append(Finding(rule, dict(来源=self.source, **details), excess))

    def note(self, **details):
        self.info.append(dict(来源=self.source, **details))

    def result(self, verbose=False):
        """Accumulate all independent findings, then prioritize prerequisites before remedies."""
        groups = defaultdict(list)
        for x in self.findings:
            groups[x.rule].append(x)
        if not groups:
            check(self.info, "没有可判读的测量")
            kinds = {x["类型"] for x in self.sources}
            if kinds == {"delivery"}:
                groups["delivery_review"] = []
            elif kinds <= {"protect", "contact", "balance", "loft"}:
                groups["shape_check"] = []
            elif kinds.intersection({"preview","rank"}) and "contact" not in kinds:
                groups["installation"] = []
            else:
                groups["verify"] = []
        steps = []
        for key, items in groups.items():
            priority, stage, cmd, why = ACTIONS[key]
            # A saved evaluated mesh cannot be replayed as a passive recipe.
            if (key in ("sampling", "surface", "topology") and items
                    and all(row.fact["来源"] in self.blend_scans for row in items)):
                cmd = "surface-scan MODEL.blend --object NAME --view AXIS --maps NEW_DIR"
                why = {
                    "sampling": "核对求值条件、单位、选框和遮挡，再换视向或扩大选区补测。",
                    "surface": "保持原视向与选区，核对折角、曲率和条纹。可加 --reference BEFORE.blend 复测。",
                    "topology": "回查整个求值网格的接线、退化面和法线，修正后重测。",
                }[key]
            tool = cmd.split()[1] if cmd.startswith("help ") else cmd.split()[0]
            # Excess selects a representative witness only within one rule and metric.
            witnesses = {}
            for row in items:
                metric = (row.fact.get("object"), row.fact.get("pair_index"), row.fact.get("指标", key))
                if metric not in witnesses or row.excess > witnesses[metric].excess:
                    witnesses[metric] = row
            facts = [x.fact for x in (items if verbose else list(witnesses.values())[:4])]
            if not items:
                facts = self.info[:4]
            steps.append(
                {
                    "规则": key,
                    "阶段": stage,
                    "优先级": priority,
                    "工具": tool,
                    "命令模板": cmd,
                    "理由": why,
                    "证据数": len(items) if items else len(self.info),
                    "依据": facts,
                }
            )
        steps.sort(key=lambda row: (row["优先级"], row["规则"]))
        first = steps[0]
        for row in steps:
            row["待前项解决"] = row["优先级"] > first["优先级"]
        return {
            "模式": "实测诊断",
            "验收": 0,
            "来源": self.sources,
            "阶段": first["阶段"],
            "只诊断": True,
            "首选工具": first["工具"],
            "建议": first["命令模板"],
            "工具组合": list(dict.fromkeys(s["工具"] for s in steps)),
            "步骤": steps,
            "实测摘要": self.info if verbose else self.info[:8],
            "摘要条数": len(self.info),
            "范围": "仅按提供的读数排序，未执行推荐命令。先处理当前优先级，再用同站新读数复诊。",
        }


def numeric(x):
    return type(x) in (int, float) and -1e300 < x < 1e300 and math.isfinite(x)


def observe(doc, ev):
    check(
        doc.get("schema") == SCHEMA and set(doc) <= {"schema", "axes", "motion", "readings"},
        "未知量测格式或多余字段",
    )
    axes = doc.get("axes", "unspecified")
    motion = doc.get("motion", "unknown")
    check(axes in ("single", "dual", "unspecified") and motion in MOTIONS, "未知运动模型")
    rows = doc["readings"]
    check(type(rows) is list and rows, "缺少读数")
    series = defaultdict(dict)
    for item in rows:
        check(
            type(item) is dict
            and set(item) <= {"scope", "phase", "metric", "unit", "value", "min", "max"},
            "读数含未知字段",
        )
        key = item["metric"]
        check(type(key) is str and key in METRICS, "未知指标，请查 plan --schema")
        scope = item["scope"]
        phase = item.get("phase", "pose")
        check(
            type(scope) is str and scope.strip() and len(scope) <= 128 and phase in PHASES,
            "测站分组或姿势无效",
        )
        check(item["unit"] == METRICS[key][0], "单位不符 " + key)
        v = item["value"]
        lo, hi = item.get("min"), item.get("max")
        check(
            all(numeric(item[k]) for k in ("min", "max") if k in item)
            and (lo is None or hi is None or lo <= hi),
            "限值无效或上下限反向",
        )
        check(v is None or numeric(v), "读数须为有限数值或 null")
        seq = series[scope, key]
        check(phase not in seq, "同一测站、指标和姿势不可重复")
        status = (
            "缺测"
            if v is None
            else "未定标"
            if lo is None and hi is None
            else "超限"
            if (lo is not None and v < lo or hi is not None and v > hi)
            else "范围内"
        )
        fact = {
            "分组": scope,
            "指标": key,
            "姿势": phase,
            "单位": item["unit"],
            "实测": v,
            "下限": lo,
            "上限": hi,
            "判断": status,
        }
        seq[phase] = fact
        ev.note(**fact)
    for (_, key), seq in series.items():
        for phase, fact in seq.items():
            if fact["判断"] == "范围内":
                continue
            if fact["判断"] != "超限":
                acquire = next((a for a, keys in ACQUIRE.items() if key in keys), "measure_control")
                ev.add(acquire if fact["判断"] == "缺测" else "limits", **fact)
                continue
            action = METRICS[key][1]
            if key in ("penetration", "fold", "clearance") and motion == "unknown":
                action = "mode"
            elif key in ("penetration", "fold", "clearance") and motion == "fold":
                action = "exposed" if key == "penetration" else "flex"
            elif motion == "rigid" and key in ("strain", "thickness", "volume", "position", "area"):
                action = "rigid"
            elif phase == "return" and key == "position":
                action = "restore"
            elif key == "strain" and phase == "combined" and axes == "dual":
                controls = [seq.get(p) for p in ("rest", "axis_a", "axis_b")]
                if not all(
                    x
                    and x["判断"] in ("范围内", "超限")
                    and (x["下限"], x["上限"]) == (fact["下限"], fact["上限"])
                    for x in controls
                ):
                    action = "motion_samples"
                elif all(x["判断"] == "范围内" for x in controls):
                    action = "coupled"
                    fact = dict(fact, 对照=[x["实测"] for x in controls])
            elif key in ("position", "outline", "surface", "thickness") and phase not in (
                "rest",
                "return",
            ):
                base = seq.get("rest")
                if (
                    base
                    and base["判断"] == "范围内"
                    and (base["下限"], base["上限"]) == (fact["下限"], fact["上限"])
                ):
                    action = "layers"
            elif key == "strain" and phase == "combined" and axes == "unspecified":
                action = "layers"
            v = fact["实测"]
            limit = fact["上限"] if fact["上限"] is not None and v > fact["上限"] else fact["下限"]
            ev.add(action, excess=abs(v - limit), **fact)


def diagnose(documents, verbose=False, sample=None):
    from measurement_readers import ingest

    ev = Evidence()
    check(sample is None or len(documents) == 1, "选样时只给一份报告")
    for i, doc in enumerate(documents, 1):
        ev.source = i
        check(type(doc) is dict, "每份报告须为一个 JSON 对象")
        if "schema" in doc:
            check(sample is None, "结构读数用 scope 分组，不能指定样本")
            observe(doc, ev)
            kind = SCHEMA
        else:
            kind = ingest(doc, ev, sample)
        ev.sources.append({"编号": i, "类型": kind})
    return ev.result(verbose)
