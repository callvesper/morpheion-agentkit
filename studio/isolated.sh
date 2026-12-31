#!/bin/bash
# Run the distributed source tree in an empty mount and network namespace.
set -euo pipefail
root="$(cd "$(dirname "$0")" && pwd -P)"
cd "$root"
python3 -B -c "from addon_reference import verified; verified()"
binary="$(python3 -B runtime_paths.py --blender-path)"
test -x "$binary"
if ! ./cli status | python3 -c "from morpheion_core import json_io as json;import sys;sys.exit(int(json.load(sys.stdin)['后台'] is not None))"; then
    echo "请先结束本工具当前一轮，再在隔离环境复验。" >&2
    exit 1
fi
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
python3 -B release.py
unzip -qq release/morpheion-agentkit-0.0.1.zip -d "$tmp"
mkdir "$tmp/release"
bwrap --die-with-parent --unshare-net --unshare-pid --unshare-ipc --clearenv \
    --ro-bind "$MORPHEION_AGENTKIT_ADDON" /addon.zip --setenv MORPHEION_AGENTKIT_ADDON /addon.zip \
    --ro-bind /usr /usr --ro-bind /etc /etc --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --ro-bind "$(dirname "$binary")" /runtime --dev /dev --proc /proc --tmpfs /tmp --tmpfs /home \
    --bind "$tmp" /work --ro-bind "$root/release/morpheion-agentkit-0.0.1.zip" /work/release/morpheion-agentkit-0.0.1.zip \
    --chdir /work --setenv PATH /usr/bin:/bin --setenv LANG C.UTF-8 \
    --setenv HOME /tmp --setenv BLENDER "/runtime/$(basename "$binary")" /bin/bash -euo pipefail <<'INSIDE'
    report_failure() {
        printf '隔离复验失败  %s\n' "$1" >&2
        grep -H '^{"error_message":' /tmp/*.json 2>/dev/null | cut -c1-600 >&2 || true
    }
    trap 'report_failure "$BASH_COMMAND"' ERR
    test -z "$(ls -A /home)"
    test -z "$(find . -name '*.blend*' -print -quit)"
    test ! -e /work/.work
    trap './cli stop' EXIT
    ./cli start > /tmp/start.json
    python3 -B release.py --check
    ./cli test faces
    ./cli test mesh
    ./cli help --index > /tmp/tools.json
    ./cli help --verbose > /tmp/catalog.json
    ./cli verify > /tmp/checks.json
    python3 - <<'CATALOG' > /tmp/routes

from morpheion_core import json_io as json
index = json.load(open("/tmp/catalog.json"))
checks = json.load(open("/tmp/checks.json"))
assert index["checks"]["verify"] == checks["verify"]
assert {"smooth", "surface"} <= set(checks["verify"])
groups = index["workbenches"]
tools = [name for names in groups.values() for name in names]
cards = json.load(open("/tmp/tools.json"))["工具"]
assert len(groups) == 6 and len(tools) == len(set(tools))
assert set(tools) | {"figure"} == {k for k in cards if " " not in k}
assert "preview --rank" in cards and "mesh --lod" in cards
assert all(t.isascii() for t in tools)
print(*groups, *tools, sep="\n")
CATALOG
    while read -r route; do
        ./cli help "$route" </dev/null >/dev/null
    done < /tmp/routes
    ./cli verify hip
    ./cli test phase
    ./cli verify phase --quiet >/tmp/phase511.json
    ./cli phase --example | ./cli phase - --verbose >/tmp/phase-trace.json
    ./cli plan chain >/tmp/phase-plan.json
    ./cli test drape
    ./cli verify drape --quiet >/tmp/drape511.json
    ./cli plan drape >/tmp/drape-plan.json
    ./cli test transfer
    ./cli verify transfer --sway --quiet >/tmp/sway511.json
    ./cli plan sway >/tmp/sway-plan.json
    ./cli verify transfer --quiet >/tmp/transfer511.json
    ./cli plan transfer >/tmp/transfer-plan.json
    ./cli test flare
    ./cli verify flare --quiet >/tmp/flare511.json
    ./cli plan flare >/tmp/flare-plan.json
    ./cli test cladding
    ./cli verify cladding --quiet >/tmp/cladding511.json
    ./cli plan cladding >/tmp/cladding-plan.json
    ./cli test allowance
    ./cli verify allowance --joined --quiet >/tmp/join511.json
    ./cli plan joined >/tmp/join-plan.json
    ./cli verify allowance --quiet >/tmp/allowance511.json
    ./cli plan allowance >/tmp/allowance-plan.json
    ./cli test glass
    ./cli verify glass --quiet >/tmp/glass511.json
    ./cli plan glass >/tmp/glass-plan.json
    ./cli verify protect --quiet >/tmp/test51130.json
    ./cli verify curves --quiet >/tmp/test51129.json
    ./cli verify body --quiet >/tmp/body511.json
    ./cli verify sections --quiet >/tmp/sections511.json
    ./cli test flex
    ./cli verify flex --quiet >/tmp/flex-motion.json
    ./cli plan flex >/tmp/flex-plan.json
    ./cli test slot
    ./cli verify slot --quiet >/tmp/slot511.json
    ./cli plan slot >/tmp/slot-plan.json
    ./cli test burst
    ./cli verify burst --quiet >/tmp/burst511.json
    ./cli plan burst >/tmp/burst-plan.json
    ./cli test hem
    ./cli verify hem --quiet >/tmp/hem511.json
    ./cli plan hem >/tmp/hem-plan.json
    ./cli test edition
    ./cli verify edition --quiet >/tmp/edition511.json
    ./cli plan edition >/tmp/edition-plan.json
    ./cli test gallery
    ./cli gallery --example >/tmp/gallery-plan-spec.json
    ./cli plan gallery >/tmp/gallery-plan.json
    ./cli test strand
    ./cli verify strand --quiet >/tmp/along511.json
    ./cli plan strand >/tmp/along-plan.json
    ./cli test pick
    ./cli verify pick --quiet >/tmp/pick511.json
    ./cli plan pick >/tmp/pick-plan.json
    ./cli test grade
    ./cli verify grade --quiet >/tmp/grade511.json
    ./cli plan grade >/tmp/grade-plan.json
    ./cli test groom
    ./cli verify groom --quiet >/tmp/groom511.json
    ./cli plan groom >/tmp/groom-plan.json
    ./cli test cohort
    ./cli verify cohort --quiet >/tmp/cohort511.json
    ./cli plan cohort >/tmp/cohort-plan.json
    ./cli test interpose
    ./cli verify interpose --quiet >/tmp/subpose511.json
    ./cli plan interpose >/tmp/subpose-plan.json
    ./cli test contact
    ./cli verify contact --quiet >/tmp/contact511.json
    ./cli plan contact >/tmp/contact-plan.json
    ./cli test response
    ./cli verify response --quiet >/tmp/response511.json
    ./cli plan response >/tmp/response-plan.json
    ./cli test rim
    ./cli verify rim --quiet >/tmp/rim510.json
    ./cli plan rim >/tmp/rim-plan.json
    ./cli test cover
    ./cli cover --example --quiet >/tmp/sight-case.json
    ./cli verify cover --quiet >/tmp/sight510.json
    ./cli plan cover >/tmp/sight-plan.json
    ./cli test camera
    ./cli verify camera --quiet >/tmp/photo510.json
    ./cli plan camera >/tmp/photo-plan.json
    ./cli test material
    ./cli verify material --lines --quiet >/tmp/detail510.json
    ./cli plan lines >/tmp/detail-plan.json
    ./cli verify material --quiet >/tmp/paint510.json
    ./cli verify material --along --quiet >/tmp/band510.json
    ./cli plan material >/tmp/paint-plan.json
    ./cli plan relay >/tmp/relay-plan.json
    python3 - <<'PY'

from morpheion_core import json_io as json
phase=json.load(open('/tmp/phase511.json'))
assert phase["单测重现"] and phase["来源保护"] and len(phase["试片"])==4
assert all(phase["试片"][n]["外移改善数"]==3 for n in ("弯膝","斜指节"))
assert all(phase["试片"][n]["外移改善数"]==0 for n in ("屈肘","屈踝"))
assert "phase" in json.load(open('/tmp/phase-plan.json'))["编辑入口"]
assert json.load(open('/tmp/phase-trace.json'))["汇总"]["外移"]["当前"]["峰差"]==0.
print("相位、原生量链、具名参照与数字复测通过")
drape=json.load(open('/tmp/drape511.json'))
assert drape["外部另存"] and drape["复用一致"] and drape["冷开"]["双层"] and drape["冷开"]["单撤"]
assert drape["冷开"]["叠片"]["时刻"]==35 and drape["冷开"]["上片"]["时刻"]==33
assert drape["冷开"]["上片"]["邻件相交"]==0 and drape["冷开"]["叠片"]["起边点距mm"][1]<3
assert "drape" in json.load(open('/tmp/drape-plan.json'))["编辑入口"]
print("叠片、双层随动、起边、伸缩与单撤通过")
sway=json.load(open('/tmp/sway511.json'))
assert sway["复用一致"] and sway["外部另存"] and sway["冷开"]["根部保持"]
x=sway["冷开"]["转移"]["柔摆"]
assert x["信号数"]==65 and x["首尾回零"] and x["缓冲后帧峰差mm"]<x["缓冲前帧峰差mm"]
assert "sway" in json.load(open('/tmp/sway-plan.json'))["复查入口"]
print("柔摆、骨驱动、阻尼、根部保持和首尾回零通过")
transfer=json.load(open('/tmp/transfer511.json'))
assert transfer["外部另存"] and transfer["复用一致"] and transfer["冷开"]["原改摆复测"]
a=transfer["冷开"]["转移"]
assert a["时刻数"]==37 and a["控制点数"]==7 and a["组内相交"]==a["邻件相交"]==0
print("转移、共用轴、骨差读取和整组撤回通过")
assert "transfer" in json.load(open('/tmp/transfer-plan.json'))["编辑入口"]
flare=json.load(open('/tmp/flare511.json'))
assert flare["外部另存"] and flare["复用一致"] and flare["冷开"]["同移单撤"]
a=flare["冷开"]["扩口"]
assert len(a["成员"])==2 and a["时刻数"]==41 and a["邻件相交"]==a["组内相交"]==a["自身相穿"]==0
assert "flare" in json.load(open('/tmp/flare-plan.json'))["编辑入口"]
print("扩口、屈曲、同移与原场回退通过")
skin=json.load(open('/tmp/cladding511.json'))
assert skin["复用一致"] and skin["外部另存"] and skin["冷开"]["原景复原"]
coat=skin["冷开"]["覆层"]
assert coat["时刻"]==35 and coat["承载相交"]==0 and coat["随面峰差mm"]<0.001
assert "cladding" in json.load(open('/tmp/cladding-plan.json'))["编辑入口"]
print("覆层、内外表面、分场登记与单撤通过")
linked=json.load(open('/tmp/join511.json'))
assert linked["复用一致"] and linked["外部另存"] and linked["冷开"]["缝点一致"]
a=linked["冷开"]["适衣"]
assert a["固定缝点数"]==5 and a["移动缝点数"]>0 and min(a["分片移动点"].values())>0
assert "joined" in json.load(open('/tmp/join-plan.json'))["复查入口"]
print("适衣联片、缝边保护和单撤通过")
fit=json.load(open('/tmp/allowance511.json'))
assert fit["复用一致"] and fit["外部另存"] and fit["冷开"]["原改摆复测"]
a=fit["冷开"]["适衣"]
assert a["原最小点距mm"]<0 and a["采后最小点距mm"]>=0.65 and a["承载原相交时刻数"]>0
assert a["承载相交"]==a["邻件相交"]==a["自身相穿"]==0 and "allowance" in json.load(open('/tmp/allowance-plan.json'))["编辑入口"]
print("适衣、原改摆保护、邻件、实测放量和单撤通过")
glass=json.load(open('/tmp/glass511.json'))
assert glass["复用一致"] and glass["外部另存"] and glass["冷开"]["原材质保留"] and glass["冷开"]["几何帧数"]==9
assert glass["冷开"]["透散节点"] and glass["冷开"]["玻璃节点"] and "glass" in json.load(open('/tmp/glass-plan.json'))["编辑入口"]
print("透光、薄玻璃、纱、另存和原材料恢复通过")
flex=json.load(open('/tmp/flex-motion.json'))
assert flex["外部单撤"] and flex["原件不变"] and flex["复用一致"]
assert "flex" in json.load(open('/tmp/flex-plan.json'))["编辑入口"]
for tag in ("弯膝联动","斜指节联动"):
    case=flex["试片"][tag]
    assert case["中间帧数"]==case["帧数"]-1 and case["独立控制拦截"] and case["写入后单撤"]
print("关节弧、接管与分流、半帧、原生撤回通过")
slot=json.load(open('/tmp/slot511.json'))
assert slot["复用一致"] and slot["选件一致"] and slot["外部另存"] and slot["冷开"]["再分配"]
assert slot["冷开"]["实测"]["保护槽数"]==6 and "slot" in json.load(open('/tmp/slot-plan.json'))["编辑入口"]
print("分槽、原色保护、另存、接续和恢复共享通过")
burst=json.load(open('/tmp/burst511.json'))
assert burst["复用一致"] and burst["越界拦截"] and burst["复查"]["场景复原"] and burst["复查"]["已查"]==17
assert burst["复查"]["帧率"]==[48,1] and "burst" in json.load(open('/tmp/burst-plan.json'))["编辑入口"]
print("连拍全段、换机灯、半帧、观察点与时钟复原通过")
hem=json.load(open('/tmp/hem511.json'))
assert hem["外部另存"] and hem["复用一致"] and hem["冷开"]["单撤"]
assert hem["冷开"]["改摆"]["时刻"]==33 and hem["冷开"]["原补样"]["装配抽查"]==33
assert "hem" in json.load(open('/tmp/hem-plan.json'))["编辑入口"]
print("改摆厚薄、留键、已有补样与单撤通过")
edition=json.load(open('/tmp/edition511.json'))
assert edition["外部另存"] and edition["复用一致"] and edition["冷开"]["连续复调"]==8
assert edition["冷开"]["撤回一致"] and len(edition["冷开"]["拦截"])>=14
assert "edition" in json.load(open('/tmp/edition-plan.json'))["编辑入口"]
print("多层调色、虹彩、根梢、保留原批次与单撤通过")
assert "gallery" in json.load(open('/tmp/gallery-plan.json'))["编辑入口"]
sheet=json.load(open('/tmp/gallery-plan-spec.json'))
assert len(sheet["对照"])==2 and len(sheet["版本"])==2 and len(sheet["对象"])==3
print("样册清单、同条件和输出保护检查通过")
arc=json.load(open('/tmp/along511.json'))
assert "strand" in json.load(open('/tmp/along-plan.json'))["编辑入口"]
assert arc["复用一致"] and arc["外部另存"] and arc["检查数"]==2
assert arc["冷开"]["固定根点"]==80 and arc["冷开"]["格架"]["时刻"]==9 and arc["冷开"]["现相穿"]==0
assert arc["冷开"]["读回峰差mm"]<.0001 and len(arc["冷开"]["拦截"])>=19
print("沿束转向、宽厚、随束、固定根段和同层指定检查通过")
probe=json.load(open('/tmp/pick511.json'))
assert "pick" in json.load(open('/tmp/pick-plan.json'))["编辑入口"]
assert probe["顺序无关"] and probe["复原"] and probe["正面"]["时刻"]==[5,.25]
assert probe["斜叠"]["逐点"][0]["总层数"]==2 and probe["正面"]["统计"]["未命中"]==2
print("像素查面、并列、三维落点与摄影恢复通过")
grade=json.load(open('/tmp/grade511.json'))
assert "grade" in json.load(open('/tmp/grade-plan.json'))["编辑入口"]
assert grade["复用一致"] and grade["外部另存"] and grade["冷开"]["几何复读帧"]==9
assert grade["冷开"]["旧材料保留"] and grade["冷开"]["撤回一致"] and len(grade["冷开"]["拦截"])>=10
print("材质调色、曝光、丝光、原配色引用、另存和组撤回通过")
groom=json.load(open('/tmp/groom511.json'))
assert "groom" in json.load(open('/tmp/groom-plan.json'))["编辑入口"]
assert groom["复用一致"] and groom["外部另存"] and groom["冷开"]["原相穿"]>0
assert groom["冷开"]["格架"]["时刻"]==9 and groom["冷开"]["格架"]["装入与撤回峰差mm"]<.00015
assert groom["冷开"]["现遮挡"]==groom["冷开"]["现相穿"]==0 and groom["冷开"]["撤回一致"]
print("发束梳理、随束引导、格架前置、遮挡和组撤回通过")
cohort=json.load(open('/tmp/cohort511.json'))
assert "cohort" in json.load(open('/tmp/cohort-plan.json'))["编辑入口"]
assert cohort["复用一致"] and cohort["外部另存"] and cohort["冷开"]["单修"]["异常时刻数"]==22
assert cohort["冷开"]["同移"]["通过"] and cohort["冷开"]["小角峰差mm"]<.0001
print("原动作、随行件、同移副本、小角度和局部修正反例通过")
sub=json.load(open('/tmp/subpose511.json'))
assert "interpose" in json.load(open('/tmp/subpose-plan.json'))["编辑入口"]
assert sub["复用一致"] and sub["外部另存"] and sub["冷开"]["修前"]["异常时刻数"]==16
assert sub["冷开"]["修后"]["通过"] and sub["冷开"]["单撤一致"]
print("原形态键、转板、盖布、整面间隙、联查与冷撤通过")
con=json.load(open('/tmp/contact511.json'))
assert "contact" in json.load(open('/tmp/contact-plan.json'))["编辑入口"]
assert con["复用一致"] and con["外部实读"] and con["冷开"]["复现时刻"]==[1.5,2.75,3.25]
assert con["全列与筛选"] and con["冷开"]["密排复查"]==24
assert con["冷开"]["失联拦截"] and con["冷开"]["修正后"]["通过"]
print("指定多件、亚帧相穿、失联、复现、联动拦截和修正通过")
rsp=json.load(open('/tmp/response511.json'))
assert "response" in json.load(open('/tmp/response-plan.json'))["编辑入口"]
assert rsp["复用一致"] and rsp["冷开"]["时刻"]==97 and rsp["冷开"]["保护风标"]
assert rsp["冷开"]["撤回一致"] and len(rsp["冷开"]["手改拦截"])>=8
print("附骨联动、独立风口挡片、手改保护和单撤通过")
rims=json.load(open('/tmp/rim510.json'))
assert "rim" in json.load(open('/tmp/rim-plan.json'))["编辑入口"]
assert rims["截边反例"]=={"缺测":4,"可见":5,"同屏遮挡":1} and rims["复用一致"]
assert all(len(row["逐行"])==7 for row in rims["轮廓边"])
assert rims["轮廓边"][1]["状态计数"]["同屏遮挡"]>0
print("轮廓边、截框反例、真实机位与同屏遮挡通过")
case=json.load(open('/tmp/sight-case.json'))
assert "cover" in json.load(open('/tmp/sight-plan.json'))["编辑入口"]
assert case["总覆盖格"]==96000 and case["并列格"]==10400
report=json.load(open('/tmp/sight510.json'))
clear,overlap=report["机位记录"]
assert report["复用一致"] and all(v["独占前景率"]==1 for v in clear["分组"].values())
assert any(v["首遮者"] for v in overlap["分组"].values())
print("遮挡矩形并列、三组独立机位和首遮者通过")
detail=json.load(open('/tmp/detail510.json'))
f=detail["冷开"]
assert "lines" in json.load(open('/tmp/detail-plan.json'))["建议"]
assert detail["复用一致"] and f["原件复原"] and f["写后恢复"] and f["重复装配一致"]
assert f["动作帧"]==9 and "细纹改动" in f["手改保留"] and len(f["细纹"])==5
assert all(len(r["参数"])==5 and 0<r["节点数"]<=1600 for r in f["细纹"].values())
print("五种随形细纹、九帧形态、手改与写后恢复通过")
s=json.load(open('/tmp/photo510.json'))
p=s["冷开"]
assert "camera" in json.load(open('/tmp/photo-plan.json'))["编辑入口"]
assert s["复用一致"] and p["跨场九帧"] and p["机灯组合"]==6 and p["投影峰差px"]<.12
assert p["原场复原"] and p["副层复原"] and p["空白拦截"] and p["失败恢复"] and p["画幅校准"]
assert p["共享保护"] and len(p["手改保护"])>=6
print("摄影六组机位与灯光、画幅、副视层、手改、空白拦截和撤回通过")
v=json.load(open('/tmp/paint510.json'))
r=v["冷开"]
assert "material" in json.load(open('/tmp/paint-plan.json'))["编辑入口"]
assert "relay" in json.load(open('/tmp/relay-plan.json'))["编辑入口"]
assert v["复用一致"] and v["取色"]["透明跳过"] and v["取色"]["来源拦截"]
assert len(v["试片"])==r["安装"]["材质数"]==r["撤回"]["恢复槽数"]==10
assert r["原件复原"] and r["重复装配一致"] and r["共享保护"] and r["写后恢复"] and len(r["手改保留"])>=8
assert r["动作帧"]==9 and all(t["UV退化数"]==t["共边折返数"]==0 for t in r["UV"].values())
w=json.load(open('/tmp/band510.json'))
m=w["冷开"]
assert w["复用一致"]and "纹路坐标" in m["手改保留"]and len(m["安装"]["纹路"])==5
assert m["原件复原"] and m["写后恢复"]and all(t["沿线"]["毫米峰差"] < .0001 for t in m["安装"]["纹路"].values())
print("十种原生材质、五组沿线纹路，取色、UV、共享、九帧形态和撤回通过")
PY
    ./cli test ornaments
    ./cli verify ornaments --quiet >/tmp/orn59.json
    python3 - <<'PY'

from morpheion_core import json_io as json
rec=json.load(open('/tmp/orn59.json'))
assert rec["原骨挂座"]["核对时刻数"] == 97 and rec["原骨挂座"]["原骨联动峰差mm"] < .0001
assert rec["原骨挂座"]["峰时刻与独立及随骨误差mm"][1] > .55
assert rec['碰撞树']['状态复位'] and rec['碰撞树']['故障复位'] and rec['碰撞树']['大网相交对'] > 0
assert rec['半帧拦截']==1.5 and rec['双扇试架']['刚性与隔离采样数']==97
assert rec['悬浮试架']['最小留空余量']['余量mm']>0 and rec['通道']['余量下界mm']>=2.
assert rec['弧面']['刚性与隔离采样数']==33 and rec['分层']['投影峰差mm']<1e-8
assert rec['让摆']['摆件最小余量']['余量mm']>0.3 and rec['球障半帧拦截']==1.5
assert len(rec['柔链']['内部采样帧'])==49 and rec['柔链']['连接数']==3
assert rec['随片']['骨数']==1 and rec['随片']['刚性与隔离采样数']==49 and rec['邻域']['参与点数']>4
assert rec['随面']['骨数']==4 and rec['随面']['刚性与隔离采样数']==49
PY
    ./cli test joint
    ./cli verify joint --quiet >/tmp/bend582.json
    ./cli test hinge > /tmp/hinge-basic.json
    ./cli verify hinge --quiet > /tmp/hinge-check.json
    python3 - <<'PY'

from morpheion_core import json_io as json
r = json.load(open('/tmp/hinge-check.json'))
assert r["复用一致"]
examples = {k:v["冷开"] for k, v in r["折角复验"].items()}
assert set(examples) == {"弯膝", "屈肘", "保留踝", "斜指节"}
assert sum(x["帧数"] for x in examples.values()) == 66
for name, v in examples.items():
    assert v["写入"] == (name != "保留踝") and v["撤回一致"]
    assert v["保护峰差mm"] == 0 and v["求值峰差mm"] <= .001
    assert (v["原新峰度"][0] > v["原新峰度"][1]) == v["写入"]
    assert v["自身相穿对"] == 0 and v["回位"]
print("折角复验 4 个独立试件共 66 帧，单撤与整组恢复一致")
PY
    ./cli test relay > /tmp/relay-basic.json
    ./cli verify relay --quiet > /tmp/relay-check.json
    for mode in 生成 核验; do
        OPENBLAS_NUM_THREADS=1 "$BLENDER" --factory-startup -b -Y -t 4 --python-exit-code 1 \
            -P /work/stretch_relay_study.py -- "$mode" /tmp/relay-integer
    done
    python3 - <<'PY'

from morpheion_core import json_io as json
a = json.load(open('/tmp/relay-basic.json'))
r = json.load(open('/tmp/relay-check.json'))
z = json.load(open('/tmp/relay-integer/cold-check.json'))
assert len(a["区间拦截"]) == 14 and len(a["异常拦截"]) == 11 and a["梯度差分峰差"] < 1.e-8
assert r["复用一致"] and set(r["回传复验"]) == set(z) == {"弯膝", "屈肘", "保留踝", "斜指节"}
for name, v in r["回传复验"].items():
    trial = v["冷开"]
    assert v["采样数"] == 17 and v["形态数"] == int(name != "保留踝")
    assert trial["原网复原"] and trial["底层复原"] and trial["回放峰差mm"] < .001
    assert trial["保护峰差mm"] == trial["相穿对"] == 0 and trial["过渡中止复原"] == v["原生写入"]
    assert z[name]["形态回读峰差mm"] < .001
    if v["原生写入"]:
        assert v["回读采样数"] == 17 and v["过渡与整帧峰差mm"] < .001
        assert v["原姿"]["峰角度"] > v["采用"]["峰角度"]
print("回传复验 4 件独立原解和 4 件四分之一帧工程，冷开、单撤、故障复原一致")
PY
    ./cli test cloth
    ./cli verify cloth --quiet >/tmp/cloth58.json
    python3 - <<'PY'

from morpheion_core import json_io as json
r = json.load(open('/tmp/cloth58.json'))
assert r["整面"]["改前"]["顶点最小有向距mm"] > 6 and r["整面"]["改前"]["采样最小有向距mm"] < 0
assert r["整面"]["整面读回"]["通过"] and r["整面"]["保护点峰差mm"] == 0 and r["整面"]["再做一致"]
assert r["放量"]["最大放量mm"] > 4.9
PY
    ./cli test locks
    ./cli verify locks --quiet >/tmp/locks57.json
    ./cli test rig
    ./cli verify rig --project --quiet >/tmp/rig56.json
    ./cli test stock
    ./cli verify stock --quiet >/tmp/stock55.json
    ./cli test measure
    ./cli test weights
    ./cli test station
    ./cli test compare
    ./cli test refine
    ./cli test peak
    ./cli test surface
    ./cli verify measure --render --quiet >/tmp/gauge55.json
    ./cli verify weights --project --quiet >/tmp/skin54.json
    ./cli verify surface --render --quiet >/tmp/surface53.json
    ./cli verify refine --quiet >/tmp/retain.json
    ./cli verify peak --quiet >/tmp/pursue.json
    ./cli verify station --adjacent --quiet >/tmp/stations.json
    ./cli verify compare --sample --quiet >/tmp/review.json
    ./cli compare --example migrate --steps 4 --peak all --quiet >/tmp/peaks.json
    ./cli verify mesh --intersections --quiet >/tmp/topology.json
    ./cli mesh --example migrate --quiet >/tmp/dense.json
    python3 - <<'PY'
import subprocess
from morpheion_core import json_io as json
r = json.load(open('/tmp/dense.json'))
sample = json.loads(subprocess.check_output(['./cli','motion',r['配方'],r['控制'],'--sample','--quiet']))
assert sample['进程']==r['进程'] and sample['已开档']==0 and sample['回读一致'] and not sample['未过']
open('/tmp/topo-id','w').write(sample['样件编号'])
pen=json.dumps([dict(半径=4,控点=[dict(定位=515,法向=0.028)],保护=[222])])
trial=json.loads(subprocess.check_output(['./cli','series',r['配方'],pen,'--part','软垫','--validate','--quiet']))
assert trial['回位'] and trial['已开档']==0 and trial['进程']==r['进程']
reply=subprocess.run(['./cli','mesh','--relay',r['拓扑码'],trial['配方'],'--locate','--quiet'],stdout=subprocess.PIPE)
bad=json.loads(reply.stdout)
assert reply.returncode==2 and '配方' not in bad and bad['回传']['超差点数']==35
assert bad['回位'] and bad['进程']==r['进程'] and bad['已开档']==0
assert bad['回传码'].startswith('B')
PY
    ./cli init --new /tmp/general-project >/tmp/general.json
    ./cli init character --done head >/tmp/startup.json
    ./cli plan grid >/tmp/plan.json
    ./cli verify batch --quiet >/tmp/batch.json
    ./cli verify batch --surface --verbose --quiet >/tmp/curved.json
    python3 - <<'PY'
import pathlib, subprocess
from morpheion_core import json_io as json
x = json.load(open('/tmp/curved.json'))
assert x['档数']==4 and x['拒绝极斜'] and x['静区峰移mm']==0
assert x['格纹选区一致'] and x['缓冲笔撤回']
assert len(x['有保护折角度'])==2 and 0 < min(x['有保护折角度']) <= max(x['有保护折角度']) < 3
assert abs(x['有保护折角度'][0]-x['有保护折角度'][1])<0.005
assert all(x['插件'][k] for k in ('预览只读','变换拦截','原笔应用拦截','手改权重拦截','过期拦截','撤回一致'))
before = pathlib.Path(x['起点']).read_bytes()
reply = subprocess.check_output(['./cli','adaptive',x['起点'],'--stroke',json.dumps(x['笔']),'--validate','--quiet'])
r = json.loads(reply)
assert r['配方']==x['试算配方'] and r['回装']['静区峰移mm']==0 and r['进程']==x['进程']
assert pathlib.Path(x['起点']).read_bytes()==before
print(json.dumps(dict(曲面复验=x['档数'],插件=x['插件'],同配方回读=True,保护折角=x['有保护折角度'],
                      格纹选区一致=x['格纹选区一致'],缓冲笔撤回=x['缓冲笔撤回']),ensure_ascii=False))
PY
    ./cli verify series --quiet >/tmp/series.json
    ./cli verify polish --quiet >/tmp/precision.json
    ./cli series --example strokes --steps 4 --brief --quiet >/tmp/brief.json
    ./cli verify motion --quiet >/tmp/pose.json
    ./cli motion --try-stroke --example --quiet >/tmp/paired.json
    ./cli verify faces >/tmp/repair.json
    ./cli loft samples/forearm.json --sample --quiet >/tmp/arm.json
    ./cli generate samples/cranium.cpp --validate --quiet >/tmp/head.json
    if ./cli main-model || ./cli candidate || ./cli loft /tmp/fake.blend ; then exit 1; fi
    ./cli status >/tmp/status.json
    python3 - <<'PY'
import hashlib,pathlib
from morpheion_core import json_io as json
def report(name):
    return json.loads(pathlib.Path('/tmp/'+name+'.json').read_text())
start=report('start')
pid=start['进程']
state=report('status')['后台']
args=pathlib.Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0',b' ').decode()
assert not list(pathlib.Path('/home').iterdir()) and '--factory-startup' in args and '.blend' not in args
assert state['进程']==pid and not state['需要恢复'] and state['已开档']==0
assert report('general')['stage']=='scale' and pathlib.Path('/tmp/general-project/models').is_dir()
assert not pathlib.Path('/tmp/general-project/body').exists()
assert report('startup')['下一步']=='眼球'
assert 'grid' in report('plan')['建议']
assert report('batch')['档数']==3 and report('batch')['面片过线']==0
assert report('pose')['拒绝穿插'] and report('pose')['插件']['后台算子复位']
assert report('pose')['拒绝误带'] and report('pose')['补形项'] and report('pose')['静区峰移mm']==0
assert report('pose')['试笔对照']==3 and report('pose')['试笔误带点']==[0] and report('pose')['原动作定位一致']
assert report('pose')['拒绝带笔穿插'] and report('pose')['拒绝视窗缺测'] and report('pose')['试笔随轴旋转']
p=report('paired')
assert p['回位'] and not p['未过'] and not p['未覆盖'] and p['复测档数']==3 and p['重叠档数']==2
assert p['静区峰移mm']==p['笔外峰移mm']==p['保护峰移mm']==p['选区数']==0
assert p['最大长宽变化mm']['中心'][0]>0 and p['最大可见宽高变化mm']['触块']==[0,0]
s=report('series')
assert s['拦截中间穿插'] and s['扫段']['实测档数']==9 and s['留笔']==3 and s['重放一致']
pr=report('precision')
assert pr['拦截首笔穿插'] and pr['逐步动作档数']==[9,9] and pr['精修方式数']==8
assert pr['联解']['最大目标误差mm']==pr['静区峰移mm']==0 and pr['回装峰差mm']<=0.0002
assert pr['转移选区数']>=3 and len(pr['顺接均方根mm'])==5
compact=report('brief')
detail=pathlib.Path(compact['明细'])
assert hashlib.sha256(detail.read_bytes()).hexdigest()==compact['文件SHA256']
assert compact['累计动作档数']==18 and len(json.loads(detail.read_bytes())['逐步回装'])==2
top=report('topology')
assert top['交叉复验']['保面组数']>=17 and top['交叉复验']['双向峰差mm']<1e-4
assert top['安装包']['原件未变'] and top['安装包']['副本点数']==top['试片点数'][1]
assert top['保留点峰差mm']==0 and top['映射峰差mm']<1e-4 and top['迁移动作档数']==9
assert top['撤回一致'] and top['重放一致'] and top['拒绝穿插'] and top['拒绝形差超限']
assert top['带控回传档数']==9 and top['拒绝法向超限'] and report('dense')['进程']==pid
assert top['安装包']['副本形差拦截'] and top['回传形差拦截mm'] > 0.001
print(json.dumps(dict(拓扑=top),ensure_ascii=False))
sta=report('stations')
assert len(sta['折返邻向'])==3
assert sta['组数']==18 and sta['同站同尺度'] and sta['未跨层'] and sta['双层逐窗核查数']==702
assert all(a>0 and b==0 for a,b in sta['原窗与沿面缺测']['细筒'])
rv=report('review')
assert sta['展开']['误报']==0 and sta['展开']['平顺可测点档']==1375 and sta['展开']['双层核验射线']==2808
assert rv['可调试片']['定位文件数']==12 and rv['可调试片']['可调工程数']==4
rt=report('retain')
assert rt['限额拒收'] and rt['法向拒收'] and rt['拒收可撤回']
assert rt['多级']['新增点数']==13 and rt['多级']['限额拒收'] and rt['多级']['撤回一致']
assert rt['多区弧片']['全局限额拒收'] and rt['多区弧片']['连通区数']==6
assert [rt['结果'][k]['新增点数'] for k in ('平缓','细节','保护')]==[0,57,3]
assert all(v['撤回一致'] and v['保护回投峰差mm']==0 for v in rt['结果'].values())
prb=report('pursue')
assert prb['分段接触']['滑越']['两网实测交叉数']==2 and prb['分段接触']['错开']['两网实测交叉数']==0
assert prb['追峰与固定同档一致'] and prb['密采补拦超限'] and prb['独立追峰拦截']
assert prb['追峰漏项']==0 and prb['追峰档数']==6 and prb['密采档数']==17 and prb['分批密采档数']==65
assert prb['密采补拦交叉档']
print(json.dumps(dict(补点=rt,追峰=prb),ensure_ascii=False))
pack=pathlib.Path(rv['可调试片']['试片包'])
assert hashlib.sha256(pack.read_bytes()).hexdigest()==rv['可调试片']['sha256']
assert rv['复测档数']==rv['回传档数']==9 and rv['回传复核数']==3 and rv['复现三项']
assert rv['原笔可取回'] and rv['撤笔一致'] and rv['结果']['细节']['超差点数']==35
assert rv['结果']['保护']['保护失准点数']==1 and rv['结果']['保护']['超差点数']==0
assert len(rv['安装包'])==2 and all(x['复现还原'] and x['换网拦截'] and x['旧姿势拦截'] and
    x['读回失败回退'] and x['保留手改'] and x['选区还原'] for x in rv['安装包'])
peaks=report('peaks')
assert not peaks['未过'] and {k:v['档位'] for k,v in peaks['对照'].items()}==rv['峰值档位']
assert all(pathlib.Path(v['定位文件']).is_file() for v in peaks['对照'].values())
print(json.dumps(dict(测站=sta,对照=rv),ensure_ascii=False))
suite53=report("surface53")
assert suite53["多视"]["逐件几何一致"] and suite53["多视"]["同机位相同"]
assert suite53["顺角"]["修后非凸"]==suite53["合缝"]["合缝后露出"]==0
assert suite53["定形"]["逐档面序与UV一致"] and suite53["定形"]["逐档笔外一致"] and suite53["定形"]["撤回恢复一致"]
assert suite53["曲带"]["重放一致"] and suite53["合缝"]["半合未遮挡拒收"]
print(json.dumps(suite53,ensure_ascii=False))
skin=report('skin54')
assert skin['原件可回读'] and skin['保留权重不变'] and skin['回位']
assert skin['多视实测']=={'原网':2,'新网':2} and all(skin['冷开'][k] for k in ('插件重放','复位一致','保留手改'))
assert [skin['对照'][k]['处理'] for k in ('插值','拟合','随面')]==['超差拒收','超差拒收','通过']
print(json.dumps(skin,ensure_ascii=False))
bend=report("bend582")
assert bend["复用一致"] and set(bend["试片"])=={"弯膝","屈肘","屈踝"}
for trial in bend["试片"].values():
    row=trial["冷开"]
    assert row["帧数"]==17 and row["保护峰差mm"]==0 and row["求值峰差mm"]<=.005
    assert row["撤回一致"] and row["回位"] and row["自身相穿对"]==0 and len(row["手改拦截"])==3
    assert trial["最短主伸缩"][0]<trial["最短主伸缩"][1]
    assert trial["中心厚度比"][0]<trial["中心厚度比"][1]
print(json.dumps(bend,ensure_ascii=False))
gauge=report("gauge55")
assert gauge["贴合档数"]==5 and abs(gauge["静止体积mm3"]-8.)<1.e-5
assert all(gauge[k] for k in ("区外不变","未跟随拒收","已取回原件","几何不变","剖面不同","回位","骨架随面量体"))
print(json.dumps(gauge,ensure_ascii=False))
rig=report("rig56")
assert rig["试片包"]["文件数"]==14 and hashlib.sha256(pathlib.Path(rig["试片包"]["文件"]).read_bytes()).hexdigest()==rig["试片包"]["sha256"]
assert rig["中途拒收"]==[3,7] and rig["冷开"]["时间轴"]["回读帧数"]==19
assert all(rig[k] for k in ("原始不变","随骨未误带","错误视窗拒收","回位"))
print(json.dumps(rig,ensure_ascii=False))
for name in ('rig56','gauge55','skin54','surface53','stations','retain','pursue','review','peaks','topology','brief','precision','series','repair','arm','head','batch','curved','pose','paired'):
    obj=report(name)
    assert obj['进程']==pid and obj['已开档']==0, name
arm=report('arm')
assert arm['回位'] and pathlib.Path(arm['样件']).is_file()
zipfile=pathlib.Path('/addon.zip')
print(json.dumps(dict(启动=args,用户目录空=True,初始档案数=0,样件回读=True,入口拒收=3,状态=state,
  安装包SHA256=hashlib.sha256(zipfile.read_bytes()).hexdigest(),面检=report('repair'),批量=report('batch'),动作=report('pose'),连雕=s,精修=pr),ensure_ascii=False))
PY
    ./cli stop
    trap - EXIT
    id="$(python3 -c 'from morpheion_core import json_io as json;print(json.load(open("/tmp/pose.json"))["样件编号"])')"
    if ./cli project /tmp/fake.blend; then exit 1; fi
    ./cli project "$id" --focus 0 0 0 3 >/tmp/project.json
    ./cli project "$id" --focus 0 0 0 3 >/tmp/repeated.json
    ./cli project "$(cat /tmp/topo-id)" --focus 0 0 0 16 >/tmp/dense-project.json
    # Only the four explicit, freshly exported specimens are opened by these processes.
    unzip -qq release/review-check.zip -d /tmp/example
    (cd /tmp/example && sha256sum -c SHA256SUMS)
    test -z "$(find /tmp/example -name '*.zip' -print -quit)"
    for name in editable mesh-detail mesh-guard mid; do
        "$BLENDER" --factory-startup -b -Y "/tmp/example/$name.blend" -t 4 --python-exit-code 1 -P /work/review_cold.py
    done
    python3 - <<'PY'
import hashlib,pathlib
from morpheion_core import json_io as json
a,b=[json.loads(pathlib.Path('/tmp/'+n+'.json').read_text()) for n in ('project','repeated')]
top=json.loads(pathlib.Path('/tmp/dense-project.json').read_text())
assert top['求值逐档一致'] and top['回读档数']==3 and top['外部链接']==0
assert hashlib.sha256(pathlib.Path(top['工程']).read_bytes()).hexdigest()==top['sha256']
print(json.dumps(dict(拓扑导出=top),ensure_ascii=False))
assert a['求值逐档一致'] and a['回读档数']==3 and len(a['工作区'])==3 and a['外部链接']==0
assert not a['复用'] and b['复用'] and a['sha256']==b['sha256']
assert hashlib.sha256(pathlib.Path(a['工程']).read_bytes()).hexdigest()==a['sha256']
print(json.dumps(a,ensure_ascii=False))
PY
INSIDE
