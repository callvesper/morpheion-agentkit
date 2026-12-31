# 材质调色

从一个装有[原生配色](materials.md)的网格选定配色批次。按配方名列出需要修改的材质。默认同一批次中，共用该材质的槽一起切换。试算给出涉及几件、几个槽、各项变化、节点数和原始批次。需要只动一个槽，可用[分槽](#51113-按物件分槽)。

## 从独立试片开始

```sh
./cli help grade
./cli grade --example --project --render
./cli test grade
./cli verify grade
./cli verify grade --desktop
```

第二条用空场景建完整材质试片，生成原片、调色工程、调色表和两张同条件 EEVEE 实拍，需要可用的图形设备。省去 `--render` 只建工程。原片与工程均可独立冷开。实拍记录包含 FITTED、试件和批次摘要。桌面复验使用隔离桌面和安装后的插件。

## 现有工程

```sh
./cli grade grade.json
./cli grade --trial panel.blend grade.json
./cli grade --trial panel.blend grade.json --save violet.blend
```

第一条检查清单的结构、目标数量、重复名和可编辑字段。在实际试算时根据场景校验配方名称、原材质、支持范围、参数值和材质槽。另存写到新路径，复开并在内存撤回。不要把结果写回输入路径。

```json
{
  "model_objects": "柔光",
  "model_recipe": {
    "display_name": "蓝紫",
    "exposure_ev": -0.1,
    "adjustments": [
      {"model_material": ["发丝"], "model_changes": {
        "base_color": "#9671bd",
        "light_levels": {"reflection": 0.27, "model_outline": 0.1, "edge_color": "#583579"},
        "silk_gloss": {"emboss": 0.54, "model_strength": 0.35}
      }},
      {"model_material": ["柔光"], "model_changes": {"color_layer": {"haze_spots": {"color_id": "#bd7aa6"}}}},
      {"model_material": ["金属", "珠玉"], "model_changes": {"pattern_color": "#beebff"}}
    ]
  }
}
```

插件在 3D 视图右侧的「调色」页。可选有配色的网格、留空调色表、只动曝光，或者读表。指定对象的完整表按表定位，裸配方以活动物件为准。曝光增量与表内曝光相加。先试算，确认影响范围再装入，在材质预览或渲染下看实际效果。改参数需要重新试算。选该配色批次的任一成员可核对或撤调色。

## 支持范围

- 每表 1 至 128 行，至多 128 种不重复材质。曝光在 −4 到 +4 EV 之间，明度乘以 2 的 EV 次方。最终明度限 0.02 到 10。只调整所列的材质，场景曝光不动。
- 继承样式、UV、纹路坐标、透明方式和未改字段。可以调整四色、光泽、轮廓、纹样、明度、遮蔽、暗部下限、频率、光源轴、不透明度和适用的细纹。随形色层按名字改色号、浓度、羽化、明度。虹膜能改瞳色、眼白和至多八个光点。禁止变更眼球中心、视角、虹膜半径、色层中心和支撑范围。
- 光阶在着色图中控制亮暗分界、过渡宽度和深度，可叠加暗调、边缘色、背光色和强度。基于法线与视线的描边也会出现在局部掠射面上。它无法替代实际的网格轮廓检查。详见 `morpheion_core/grade.py`。
- 丝光只用于有 UV 的发丝。依靠沿束 UV 方向和当前法线建立横向高光。宽带、细带指数越大，光带越窄。偏角分开双带，散射变化其位置。压纹将原有纹理向漫反射混合，发根和尖端分别调节根部暗度和末端透色。横向 UV 须绕束，纵向从根到梢。不能修复倒向、退化 UV 或真实的束间穿插。
- 默认只装入一层调色。明确接续可逐层添加。原材质保存在该批次首件的原生引用中。撤回时核对新旧材质、用户数、对象、指派、节点和值。手工改过的节点或多出的引用会拦住自动撤回。要保留手改，请先另存工程。撤原配色前先撤调色。

自动化可使用 `morpheion_core.grade_scene.evaluate(c, ob, spec, install=False, expected=None, validator=None)`、`verify(c, ob)` 和 `revoke(c, ob)`。联查回调接收上下文、首件与测量副本。只读联查可改变当前时刻，返回后还原帧和子帧。返回 False 或抛出异常会回退这次调色。调用者自行负责其他手工修改或外部副作用。

## 5.11.10 接续调色

已有调色时，上一批配方留在工程里。选它的任意成员，在调色侧栏勾选「接续」再试算。可以给一份表，也能只选中当前材质改曝光。核对会检查从原配色到当前的每一层。切换成员再点「撤调色」，每次只撤掉最后一层。

```sh
./cli edition --example --project --render
./cli test edition
./cli verify edition
./cli verify edition --desktop
./cli edition --trial first.blend version2.json
./cli edition --trial first.blend version2.json --save version2.blend
```

首条从独立的原配色、首次调色到复调拍三张，省去 `--render` 只建工程。独立试片有共享网格、九帧形态、十种材质。复调重用两种首调材质并加入一件首调未动的材质。冷开另外连调到八层，检查超限、手改节点、多余引用、历史丢失、旧表与试算过期，逐层撤回。限制为每层记录 8 MiB、全历史 16 MiB，至多八层。

复调沿用调色的对象与配方格式。命令会在输入工程内核对并接续顶层。需精确限定上游时，将上一层输出的 `批次` 填入 `配方.接续`，使用 64 位小写十六进制。已有值会保留并核对。自动化可用 `morpheion_core.grade_scene.layers(c, ob)` 读取从第一层至顶层的名称、批次和材料名，再在调色表里显式给出接续。未接续的旧表在已有调色上仍然拒绝写入。

### 两组可选参数

```json
{
  "model_objects": "虹膜",
  "model_recipe": {
    "display_name": "第二版",
    "adjustments": [
      {"model_material": ["虹膜"], "model_changes": {"iris": {"petal_count": 12, "upper_shadow": 0.65, "lower_light": 0.8, "light_arc": 0.45}}},
      {"model_material": ["发丝"], "model_changes": {"root_tip": {"root_color": "#a278b4", "root_length": 0.3, "root_tint": 0.7, "tip_transparency": 0.18}}}
    ]
  }
}
```

- 虹彩使用静止眼球空间。在不改变中心、方向、半径、瞳孔比例的条件下调整 3 至 64 瓣的径向纹、外环、瞳深、上影、下光、光弧和弧色。下光和光弧为 0 至 2，其余权重为 0 至 1。光弧与眼球一起转动，真实高光另看灯光与角度。
- 根梢使用发丝的原始 UV。V 轴从 0 到 1，根长与梢长相加不超过 1。根染、根透、梢透、边透、散丝在 0 至 1 之间。U 轴绕束，以 2 至 156 股整数周期调节散丝。保留原始不透明度作为上限。启用透色时，抖动材质在近看或低采样下可能有颗粒，混合材质要检查绘制顺序。颜色变化不改变实际碰撞面和取面顺序。

## 5.11.13 按物件分槽

共用配色的不同物件需要分别调整时，先查该批次的真实槽位，再只给选定槽分出一份可编辑的材质。原始网格的材料指派不变。操作和撤回仍在「调色」侧栏。留空配方，选物体上的活动材质槽，勾选「仅当前槽」，指定新配方名。可以只分出副本，也可同时改曝光。若当前已有调色，需勾选「接续」或提供明确的前一批次。

```sh
./cli slot --example --project --render
./cli test slot
./cli verify slot
./cli verify slot --desktop
./cli slot --slots panel.blend 中珠
./cli slot --trial panel.blend manifest.json --verbose
./cli slot --trial panel.blend manifest.json --save slots.blend
```

列槽需要一个本批次成员的对象名。原片已经装了调色层时，把列槽给出的接续批次放在配方里。初次调色省略该字段。下面一组先取中珠和右珠的翠釉，另一组按明确的零基槽号取右珠的铜环。

```json
{
  "model_objects": "中珠",
  "model_recipe": {
    "display_name": "分色对照",
    "adjustments": [
      {
        "model_material": ["翠釉"],
        "slot_split": {"model_alias": "朱釉", "selected_parts": ["中珠", "右珠"]},
        "model_changes": {"base_color": "#da7168", "shadow_color": "#632638", "pattern_color": "#ffeca3"}
      },
      {
        "model_material": ["铜环"],
        "slot_split": {"model_alias": "银环", "slot_index": [["右珠", 0]]},
        "model_changes": {"base_color": "#b2c2ef", "shadow_color": "#46517c", "pattern_color": "#dfedff", "highlight_color": "#f5fffe"}
      }
    ]
  }
}
```

选件会取各物件上使用指定配方的全部槽，缺材质立即停止。试算和另存返回已展开的分槽表路径，复用时仍核对每个槽的原配方名。按件简写需通过 `slot --trial` 或插件在工程里展开。直接输入 `分槽 table.json` 只检查已经列成槽号的表。

- 每行分一种材质。原色必须还有其他使用者，需要整批改时用普通调色。若同一张表也含原配方的普通调整，该行影响剩下的槽。两项均从调整前的原色出发。
- 分出的别名不与原表重名，也不能在同层作为另一次分槽的来源。跨层可以继续分槽或重新调色。上限为 160 种在用材质、4,000 个槽。
- 单撤恢复原有共享关系。新旧材质被手改、另有用户或槽位被替换时会保留现场。独立三件试片含一个另用原网格的保护件。9 个槽中只分出 3 个，核对 9 帧、不同槽序、撤回和多层接续。
- 脚本入口为 `morpheion_core.grade_slot.inventory(c, member)` 和 `expand(pack, doc)`，前者读已验分配，后者把调整表里的选件展开成具体对象与槽号。再使用 `morpheion_core.grade_scene.evaluate`。输入中的分槽只按原有名称定位，不改变坐标、UV 或网格。
