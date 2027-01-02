"""Generic stand-alone CLI. It has no project selection or character path."""

import sys
from morpheion_core.core import check
from storage import canonical


def main(argv):
    args = argv.copy()

    if args[:2] == ["函数","character"]:
        from character_cli import command
        return command(args[2:])
    if args[:1] == ["运行审计"]:
        from audit_cli import command
        return command(args[1:])
    if args[:1] == ["报告诊断"]:
        from diagnosis_cli import command
        return command(args[1:])
    if args[:1] == ["报告查阅"]:
        from report_view import command
        return command(args[1:])
    if args[:1] == ["交付导出"]:
        from standalone_export import command
        return command(args[1:])
    if args[:2] == ["形检", "--projection"]:
        from projection_check import command
        return command(args[2:])
    if args[:2] == ["形检", "--delivery"]:
        from delivery_check import command
        return command(args[2:])

    def flag(option):
        if option in args:
            args.remove(option)
            return True
        return False

    verbose = flag("--明细")
    quiet = flag("--安静")
    force = flag("--重算")
    import command_catalog as catalog
    if not args or args in (["--help"], ["帮助"], ["-h"]):
        return catalog.overview(verbose), 0
    if args[0] == "验证":
        if len(args) == 1:
            return catalog.checks(), 0
        check(args[1] in catalog.CHECKS, "验证只接受自测或复验命令")
        args = args[1:]
    op = args[0]
    if op in ('角色拟合自测', '角色拟合复验'):
        from character_checks import run
        check(len(args) == 1, '角色拟合检查仅使用合成试片，不接受工程输入')
        return run(live=op == '角色拟合复验')
    if op == "样本集" or args == ["帮助", "样本集"]:
        from dataset_cli import command
        return command(args[1:] if op == "样本集" else [])
    if args[:2] == ["试修", "--排序"]:
        from rank_cli import command
        check(not force, "候选排序每次重算，不接受 --rebuild")
        return command(args[2:], verbose=verbose)
    if args[:2] == ["试修", "--拟合"]:
        from fit_cli import command
        return command(args[2:] + (["--重算"] if force else []))
    check(not force or op == "函数", "重算仅用于重新编译函数或重测实模试修")
    if args[:2] in (["搭盖", "--分区验收"], ["关节", "--预检"], ["关节弧", "--预检"]):
        from overlap_audit import command as audit_joint

        return audit_joint(args[2:], verbose, preflight=op != "搭盖")
    routed = catalog.dispatch(args, verbose)
    if routed is not None:
        return routed
    if op == "胯部" or args == ["帮助", "胯部"]:
        from figure.hip_cli import command
        return command(args[1:] if op == "胯部" else [], verbose), 0
    if op == "胯部复验":
        check(len(args) == 1, "胯部复验只使用无角色试片")
        from figure.hip_test import run
        return run(), 0
    if op == "起稿复验":
        from sidebar_test import verify
        check(args[1:] in ([], ["--桌面"]), "verify init [--desktop]")
        return verify("--桌面" in args), 0
    if op in ("起稿", "从头开始", "从零开始", "新角色"):
        from workflow_cli import command

        return command((["character"] if op == "新角色" else []) + args[1:], verbose)
    if args in (["帮助", "起稿"], ["帮助", "从头开始"]):
        from workflow_cli import help_init

        return help_init(), 0
    if args[:2] == ["状态", "--日志"]:
        from activity_cli import summary
        check(len(args) == 2 or len(args) == 4 and args[2] == "--天数", "status --log [--days N]")
        return summary(int(args[3]) if len(args) == 4 else 2)
    if op in ("开始", "状态", "结束", "刷新工具"):
        from session_client import lifecycle

        check(len(args) == 1, "会话命令不接收文件")
        return lifecycle(op), 0
    if args == ["插件指引"]:
        from addon_reference import info
        return info(), 0
    if args == ["帮助", "补点"]:
        from retention_cli import USAGE

        return dict(
            用法=USAGE,
            示例="补点 --示例 细节 --角下限 24 --扫段 4",
            多级="补点 --示例 多级 --角下限 24 --扫段 4 --定位。多级保面细分按父边顺序求解。",
            撤回="补点 --撤回 B码",
            范围="同一原笔与原有限差，保面中点内按增点数、原面数择小。仅回装通过才交付新配方。",
            说明="角下限默认 20 度，面内和实际形差默认 0.001 mm。--定位 和 --桌面 均含实际回装。",
        ), 0
    if op == "补点":
        from retention_cli import command

        return command(args[1:], verbose, quiet)
    if op == "补点复验":
        from retention_accept import verify as verify_retention

        check(args[1:] in ([], ["--桌面"]), "补点复验 [--桌面]")
        return verify_retention(quiet, "--桌面" in args), 0
    if op == "追峰复验":
        from pursuit_accept import verify as verify_pursuit

        check(args[1:] in ([], ["--桌面"]), "追峰复验 [--桌面]")
        return verify_pursuit(quiet, "--桌面" in args), 0
    if op == "对照复验":
        from review_accept import verify as verify_review

        check(
            set(args[1:]) <= {"--样件", "--桌面"} and len(set(args)) == len(args),
            "对照复验 [--桌面] [--样件]",
        )
        return verify_review(quiet, "--桌面" in args, "--样件" in args), 0
    if args == ["帮助", "对照"]:
        from review_cli import USAGE

        return dict(
            用法=USAGE,
            复现="对照 P码 [--桌面]。沿用记录档位和限值，实际求值静止与指定姿势。",
            原笔="对照 B码 [--半径 mm] [--桌面]。复算回传损失，不输出粗网。原拒收结论不变。",
            桌面="每次选择一个项目，可加 --视角 偏航 仰角，单位为度。",
            示例="对照 --示例 迁移 --扫段 4 --峰值 全部",
            追峰="对照 --示例 段中 --追峰 --扫段 16 --峰值 全部 --密采。每段可选 4、8、16、32 等分，默认 8。",
            分段="--追峰 --分段 给读数变化的各段预留加测，结合邻件取样间距提示。用 --密采 另测全网格。",
            加测="--加测上限 只计首轮之后的姿势。--密采 另测全部等分档，报告漏峰与两组成本。",
            试片="对照复验 --样件 另存可调工程、插件和配套定位文件。",
        ), 0
    if op == "对照":
        from review_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "测站"]:
        from station_cli import help_text

        return help_text(), 0
    if op == "测站":
        from station_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "拓扑"]:
        from topology_cli import help_text

        return help_text(), 0
    if op == "拓扑":
        from topology_cli import command

        return command(args[1:], verbose, quiet)
    if op == "测站复验":
        from station_examples import verify

        check(
            set(args[1:]) <= {"--展开", "--邻向", "--桌面"} and len(set(args)) == len(args),
            "测站复验 [--展开 | --邻向] [--桌面]",
        )
        return verify(quiet, len(args) > 1, "--桌面" in args, "--邻向" in args), 0
    if op=="骨架复验":
        from rig_accept import verify
        check(len(set(args))==len(args) and set(args[1:])<= {"--工程","--桌面"},"骨架复验 [--工程] [--桌面]")
        return verify(quiet,"--工程" in args,"--桌面" in args),0
    if args in (["权重复验"], ["权重复验", "--工程"]):
        from skin_accept import verify

        return verify(quiet, "--工程" in args), 0
    if args == ["曲面复验"] or args == ["曲面复验", "--出图"]:
        from curve_accept import verify

        return verify(quiet, "--出图" in args), 0
    if args == ["顺角复验"]:
        from quad_accept import verify

        return verify(quiet), 0
    if args in (
        ["骨架自测"],
        ["权重自测"],
        ["曲面自测"],
        ["顺角自测"],
        ["拓扑自测"],
        ["测站自测"],
        ["补点自测"],
        ["追峰自测"],
        ["对照自测"],
    ):
        import unittest

        if op=="骨架自测":
            import rig_test as tests
        elif op == "权重自测":
            import skin_test as tests
        elif op in ("顺角自测", "曲面自测"):
            import quad_test as tests
        elif op == "测站自测":
            import station_test as tests
        elif op == "补点自测":
            import retention_test as tests
        elif op == "追峰自测":
            import pursuit_test as tests
        elif op == "对照自测":
            import review_test as tests
        else:
            import topology_test as tests

        suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
        result = unittest.TextTestRunner(verbosity=0).run(suite)
        check(result.wasSuccessful(), op + "失败")
        return {op[:-2] + "用例": result.testsRun}, 0
    if args == ["拓扑复验", "--减面"]:
        from lod_accept import verify

        return verify(), 0
    if args == ["拓扑复验", "--桌面"]:
        from adaptive_desktop import run

        return run(topology=True), 0
    if op == "拓扑复验":
        from topology_accept import verify

        check(args[1:] in ([], ["--交叉"]), "拓扑复验 [--交叉 | --桌面 | --减面]")
        return verify(quiet, "--交叉" in args), 0
    if args == ["帮助","细检"]:
        from precision_cli import USAGE
        return dict(用法=USAGE,示例="细检 --示例 转移 --回装",
                    面域修整="细检 --曲面 recipe.json --试算 --输出 新目录",
                    面域自测="细检 --曲面 --核对",
                    弦高="细检 --弦高 recipe.json [--试算] [--输出 新目录] [--明细]",
                    逐姿="细检 --弦高 --动态 poses.json --试算 --输出 新目录",
                    自测="细检 --弦高 --核对",
                    试片="细检 --弦高 --示例 --试算",说明="多尺度残差和弦高分别检查细折与宽缓起伏。弦高配方与同号点目标见 refine.md。原细检 --回装 --明细 给座舱选区。"),0
    if op == "细检":
        from precision_cli import command
        return command(args[1:],verbose,quiet)
    if op == "精修复验":
        from precision_accept import verify

        check(args[1:] in ([], ["--交叉"]), "精修复验 [--交叉]")
        return verify(quiet, "--交叉" in args), 0
    if args == ["连雕复验"]:
        from series_accept import verify
        return verify(quiet),0
    if args == ["帮助", "连雕"]:
        from series_cli import USAGE
        return dict(用法=USAGE, 抚平="可给横向三维向量，沿切面方向优先平滑。省略则用二次面拟合。见 refine.md", 曲带="精修取曲带。给定位点、半径和横向，可选带宽、平顺尺度、保持体量和保护。", 操作="数组依次给控点、精修、联解、撤回或恢复。指定控制后逐步回装复查动作。"),0
    if op == "连雕":
        from series_cli import command
        return command(args[1:],verbose,quiet)
    if args == ["帮助", "自适应"]:
        from adaptive_cli import help_text

        return help_text(), 0
    if op == "自适应":
        from adaptive_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["批量复验", "--桌面"]:
        from adaptive_desktop import run

        return run(), 0
    if args == ["批量复验", "--曲面"]:
        from adaptive_accept import run

        return run(verbose, quiet), 0
    if args == ["批量复验", "--扫参"]:
        from batch_sweep import run

        return run(verbose), 0
    if args[0] == "批量复验":
        from batch_accept import run

        check(args[1:] in ([], ["--出图"]), "批量复验 [--曲面 | --桌面 | --出图 | --扫参] [--明细]")
        return run(verbose, quiet, len(args) > 1), 0
    if args == ["动作复验"]:
        from pose_accept import run

        return run(verbose, quiet), 0
    if args == ["帮助", "运行审计"]:
        return dict(用法=["audit --sessions", "audit --session latest --bottlenecks",
                          "audit --compare A B", "audit --dsh session.zip"],
                    说明="只读本机工具活动或显式指定的 DSH 会话导出。见 audit.md。"), 0
    if args == ["帮助", "报告查阅"]:
        return dict(用法="report FILE [--level summary|diagnostic|detail|visual|raw] [--pointer /PATH] [--offset N --limit N] [--compare BEFORE]",
                    说明="只读查阅已有报告，不重新求值。见 report_view.md。"), 0
    if args == ["帮助", "交付导出"]:
        return dict(用法="export INPUT OUTPUT.blend [--verify] [--iterate]",
                    说明="放样、发束、饰件、材质试片配方或 .blend 导出新工程，冷开复查。--iterate 遇到同名时自动编号，保留旧稿。",
                    复查="inspect --delivery OUTPUT.blend --spec spec.json"), 0
    if args == ["帮助", "工程"]:
        from project_export import USAGE

        return dict(
            用法=USAGE,
            说明="从本安装已复验的动作样件配方生成独立 .blend 工程，逐档回读。只收14位动作样件编号。放样或现有工程请用 export。特写为世界中心与高度，单位毫米。",
        ), 0
    if op == "工程":
        from project_export import command

        return command(args[1:], verbose)
    if args == ["面检自测"]:
        import unittest
        import surface_test, silhouette_test, batch_test, cage_test, adaptive_test, series_test, precision_test

        suite = unittest.TestSuite(
            unittest.defaultTestLoader.loadTestsFromModule(m)
            for m in (surface_test, silhouette_test, batch_test, cage_test, adaptive_test, series_test, precision_test)
        )
        r = unittest.TextTestRunner(verbosity=0).run(suite)
        check(r.wasSuccessful(), "面检自测失败")
        return dict(面检用例=r.testsRun), 0
    if args == ["面检复验"]:
        from addon_reference import verified
        from surface_accept import verify

        verified()
        return verify(), 0
    if args and args[0] in ("头坯自测", "头坯复验"):
        if "--侧颌" in args:
            from jaw_accept import verify

            args.remove("--侧颌")
        elif "--雕刻" in args:
            from sculpt_accept import verify

            args.remove("--雕刻")
        elif "--肖像" in args:
            from portrait_accept import verify

            args.remove("--肖像")
        else:
            from head_accept import verify

        live = args[0] == "头坯复验"
        options = {"--严格"} | ({"--样件", "--出图"} if live else set())
        check(
            not force and len(args) == len(set(args)) and set(args[1:]) <= options,
            "头坯自测 或 头坯复验 [--样件] [--出图]。可选 --侧颌、--雕刻 或 --肖像，加 --严格。只处理独立试样",
        )
        result = verify(live, quiet, "--样件" in args, "--出图" in args)
        if "回归" not in result:
            return result, 0
        status = result["回归"]
        failed = status["基线退化"] or ("--严格" in args and status["未完成"])
        return result, 2 if failed else 0
    if op == "计划":
        from planning import plan

        return plan("".join(args[1:])), 0
    if op == "函数复验":
        from cpp_accept import verify

        check(args[1:] in ([], ["--样件"]), "函数复验 [--样件]")
        return verify(quiet, "--样件" in args), 0
    if op == "放样复验":
        from loft_accept import verify

        check(set(args[1:]) <= {"--样件", "--出图"}, "放样复验 [--样件] [--出图]")
        return verify("--出图" in args, "--样件" in args, quiet), 0
    if args == ["放样自测"]:
        from loft_test import verify

        return dict(放样用例=verify()), 0
    if args == ["函数自测"]:
        from cpp_test import verify

        return verify(), 0
    if len(args) == 2 and args[0] == "帮助" and args[1] in ("试修", "笔刷", "复核", "分层", "组检"):
        entries = {
            "试修": "preview --rank job.json output-dir [--visual] [--validate] 对显式面部、衣片批量排序并保留原样，见 rank.md。preview --fit --example sample 或 preview --fit job.json output-dir [--resume] [--numeric | --visual] [--rebuild] [--project] [--isolated]。默认只复验数值，--visual 补三向对照。preview --fit --status output-dir 查看试修后台，preview --fit --stop output-dir 停止该后台。显式网格分区试修见 local_fit.md。原函数面用 试修 D码/配方 求值版本/J1 或 --唯一 [--半径 mm] [--保持轮廓] [--保持体量] [--保护球 X Y Z R] [--对称] [--限移 mm]。编号从相同保护球的诊断 --回装取得。候选全拒时返回 2，不生成新码。",
            "笔刷": "brush D_ID push/grab/inflate/shrink/smooth/reshape 点号 半径mm 幅度 [--form] [同试修保护项]。推拉给有符号 mm，抓取给 dX dY dZ，膨胀收缩给正 mm，平滑重塑给 0–1 强度。前四种可显式用 --form 主动塑形：按材料增量和同边转角保护，原曲面诊断另报，须人工复核。仅单件未加厚函数面。",
            "复核": "复核 D码 --邻区 [--明细]。重新求值本次约束笔和上一步，检查原峰、新峰、邻区、同边、保护和缺测。",
            "分层": "分层 D码 [--撤层 N | --对照 D码 | --重放 | --迁移 新配方]。以 1 为首层，撤层后逐笔复验。迁移仅同源同参数 UV 约束层。撤回整个操作用 雕刻 D码 --撤。",
            "组检": "组检 独立配方 [--对照 配方] [--部件 名] [--邻件 名] [--护硬边] [--保护球 X Y Z R] [--视向 -Y] [--层距 最大射程mm] [--查 版本/J号]。按独立配方序列核对点号与接触。",
        }
        return dict(用法=entries[args[1]]), 0
    if args == ["帮助", "轮廓"]:
        return dict(
            网格="离线也可给 JSON，v 为毫米顶点三元组列表，f 为从 0 起的三角面索引列表。",
            间隙="标尺加读间隙=true，行递增。间隙窗口px=[左,右] 选取与窗口重叠的完整内隙。报告段数、总宽和采样面积。限移仅约束外缘。",
            转角="机位可加转屏度和读转角。正角顺时针转屏。相邻三行读轮廓凸向，缺行不补。",
            用法="轮廓 配方/D码/- --标尺 rulers.json [--对照 原配方] [--回装] [--明细]",
            取形="outline --fit samples/shell.json > design.json。正侧用标定边界或独立 PNG 遮罩，也可手给毫米截面。详见 surface.md#shell。",
            对标="outline part.json --target design.json [--reference before.json] [--tolerance mm] [--validate] [--verbose]。按设计站比较外缘，间隙另查 contact。",
            遮罩示例={"正": {"图片":"front.png", "原点px":[60,200], "像素每mm":2, "行":[100,150,200]},
                      "侧":[[0,-12,12],[25,-15,14],[50,-9,9]]},
            示例=[
                dict(
                    名称="前缘",
                    角度=[0, 0],
                    原点px=[0, 0],
                    像素每mm=1,
                    行=[-3, -4],
                    侧="双",
                    范围mm=[[-20, -20, 0], [20, 0, 40]],
                    限移mm=0.05,
                )
            ],
            口径="先切三角面再裁世界范围。原点px 为世界原点在图上的位置。行号朝下，侧用左、右、双。缺测和超限返回 2。限移需要对照。",
        ), 0
    if args == ["帮助", "报告诊断"]:
        return dict(用法="report-diagnose --report report.json [--report more.json] [--sample NAME] [--verbose]",
                    输入="已保存的测量报告。也可用 --input measurements.json 或 plan --report FILE。",
                    geometry="检查网格请用 surface-scan MODEL.blend --object NAME。"), 0
    if args in (["帮助", "诊断"], ["帮助", "曲面扫描"]):
        return dict(
            用法="surface-scan 配方/D_ID/- 或 MODEL.blend --object NAME [--view -Y] [--roi-box X0 Y0 Z0 X1 Y1 Z1] [--guard-sphere X Y Z R] [--reference BEFORE] [--reference-object NAME] [--maps NEW_DIR] [--query VERSION/J1]",
            aliases="CLI diagnose 与 surface-scan 相同。DSH diagnose 只读报告，等价于 report-diagnose --report FILE。",
            input_scope="配方用 --validate 回装或 --cross-check 全表面联测。.blend 只读冷开当前帧，使用求值点号。用 inspect --delivery MODEL.blend --list 查物体名。",
            roi="闭区间，依次给世界毫米 XYZ 下界、XYZ 上界。仅筛测点，完整网格用于遮挡、邻域和拓扑。",
            maps="--maps 新目录输出曲率、双尺度折痕热图、斑马纹和 scan.json 报告。默认从 -Y 看。测量只在指定 --view 时排除遮挡。对照图左参照右当前。详见 inspection.md。",
            examples=[["surface-scan","model.blend","--object","Head","--view","-Y","--maps","scan-01"],
                      ["surface-scan","D_ID","--validate","--reference","OLD_ID","--maps","scan-02"]],
            量值="世界毫米，横向沿局部折痕法截线。两环、三环分别拟合折角，两档一致需同号并抵消平滑变化。",
            定位="插件使用回装版。视向只算所选件自遮挡。保护先于遮挡，邻域支持不全归入采样不足。",
            返回="0 完整无超限，2 有候选、拓扑问题或缺测。候选包含设计硬边和自然转折，明细列全区。",
        ), 0
    if args == ["帮助", "批量复验"]:
        return dict(
            用法="批量复验 [--曲面 | --桌面 | --扫参 | --出图] [--明细]",
            桌面="隔离 Xvfb 实际点击试算、切换、聚焦、格纹与动作选区、还原、应用和撤回，并保存截图。",
            曲面="斜网、疏密渐变和旋转后的位移、形变与格纹回读。另测双保护点的缓冲、选区与撤回。",
            默认="同底面四点推拉，检查两档密度、旋转网格、插值误差和横竖带。扫参拆开计距、衰减、半径和强度。",
        ), 0
    if args == ["帮助", "视窗"]:
        from sight_cli import USAGE

        return dict(
            用法=USAGE,
            标尺=[dict(名称="正侧", 部件="目标", 角度=[-90, 0], 范围mm=[-30, -10, 30, 10], 格数=[240, 80])],
            说明="范围用左、下、右、上。正面横轴为 X，偏航 -90° 后横轴为 Y。量所有主体中首个可见层。",
        ), 0
    if args == ["帮助", "格纹"]:
        from band_cli import USAGE

        return dict(
            用法=USAGE,
            标尺=[dict(名称="试片", 视图="正", 中心=[0, 0], 半径=8, 格数=129, 尺度=0.5)],
            说明="首交几何，不读材质。转角用于斜向检查。新增限值需给对照。",
            选区="--回装 --明细 给出当前面可用的选区。复制报告，按选区序号在插件中从剪贴板选点。",
        ), 0
    if op in ("试修", "笔刷", "分层", "复核"):
        from repair_cli import command

        return command(op, args[1:], verbose, quiet)
    if op == "函数":
        from cpp_cli import command

        return command(args, None, force, verbose, quiet)
    if op == "放样":
        from loft_cli import command

        return command(args, None, verbose, quiet)
    if op == "图点":
        from loft_cli import point_command

        return point_command(args[1:], None, quiet, verbose)
    if op=="连拍":
        import burst_cli
        return burst_cli.command(args[1:],verbose,quiet)
    if args==["帮助","连拍"]:
        import burst_cli
        return burst_cli.guide(),0
    if args==["连拍自测"]:
        from burst_test import run
        return run(),0
    if args==["连拍复验","--桌面"]:
        from burst_cli import desktop
        return desktop(),0
    if args in (["连拍复验"],["连拍复验","--出图"]):
        import burst_cli
        return burst_cli.verify("--出图" in args, quiet),0
    if op=="样册":
        from gallery_cli import command
        return command(args[1:],verbose)
    if args==["帮助","样册"]:
        from gallery_cli import guide
        return guide(),0
    if args==["样册自测"]:
        from gallery_test import run
        return run(),0
    if args in (["样册复验"],["样册复验","--出图"]):
        from gallery_cli import verify
        return verify("--出图" in args),0
    if op=="沿束":
        from groom_cli import command
        return command(["--沿束",*args[2:]] if args[1:2]==["--示例"] else args[1:],verbose)
    if args==["帮助","沿束"]:
        from groom_cli import guide
        return guide(),0
    if args==["沿束自测"]:
        from along_test import run
        return run(),0
    if args in (["沿束复验"],["沿束复验","--桌面"]):
        import groom_cli
        return (groom_cli.desktop(True) if "--桌面" in args else groom_cli.verify(True)),0
    if op=="摄影":
        from photo_cli import command
        return command(args[1:],verbose)
    if args==["帮助","摄影"]:
        from photo_cli import help_text
        return help_text(),0
    if args==["摄影自测"]:
        from photo_test import run
        return run(),0
    if args in (["摄影复验"],["摄影复验","--桌面"],["摄影复验","--出图"]):
        from photo_cli import verify,desktop
        return (desktop() if "--桌面" in args else verify("--出图" in args)),0
    if args in (["帮助","取色"],["帮助","材质"]):
        from paint_cli import guide
        return guide(),0
    if op=="取色":
        from paint_cli import sample
        return sample(args[1:],verbose)
    if op=="材质":
        from paint_cli import command
        return command(args[1:],verbose)
    if args in (["材质复验","--细纹"],["材质复验","--细纹","--出图"],["材质复验","--细纹","--桌面"]):
        from paint_cli import verify_detail,desktop
        return (desktop(detail=True) if "--桌面" in args else verify_detail("--出图" in args)),0
    if args in (["材质复验","--沿线"],["材质复验","--沿线","--出图"],["材质复验","--沿线","--桌面"]):
        from paint_cli import verify_band,desktop
        return (desktop(line=True) if "--桌面" in args else verify_band("--出图" in args)),0
    if args==["材质自测"]:
        from paint_test import run
        return run(),0
    if args in (["材质复验"],["材质复验","--桌面"],["材质复验","--出图"]):
        from paint_cli import verify,desktop
        return (desktop() if "--桌面" in args else verify("--出图" in args)),0
    if op == "回传":
        from relay_cli import command

        return command(args[1:], verbose)
    if args == ["帮助", "回传"]:
        from relay_cli import guide

        return guide(), 0
    if args in (["回传自测"], ["回传复验"]):
        from relay_cli import run, verify

        return (run() if op == "回传自测" else verify()), 0
    if op in ("扫截","比例","侧线","对标","量形复验") or (op=="帮助" and len(args)==2 and args[1] in ("扫截","比例","侧线","对标")):
        from scan_cli import command
        return command(args, verbose)
    if op in ('全身对标', '全身对标复验', '曲线对标', '曲线对标复验', '局部保护', '局部保护复验') or (op=="帮助" and len(args)==2 and args[1] in ('全身对标', '曲线对标', '局部保护')):
        from figure_cli import command
        return command(args,verbose)
    if op in ("关节剖面","关节剖面复验") or args == ["帮助","关节剖面"]:
        from joint_sections import command
        return command(args,verbose),0
    if op in ("搭盖","搭盖复验") or args == ["帮助","搭盖"]:
        from overlap_cli import command
        return command(args,verbose),0
    if op == "骨架":
        from rig_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "骨架"]:
        from rig_cli import USAGE, example

        return dict(用法=USAGE,绑定=example()[2],说明="先形态与物体转轴，后蒙皮或随骨。扫段按骨骼短弧、物体欧拉角和形态权重加密。补形接受点移mm或目标面。目标面给阶段、坐标系和逐姿直建面或同号点对，可导出点移配方。联合目标mm和容差mm用于多姿势共解一个键。同用强度填「自动」按目标反求，另给驱动值可拟合区间并预测未标注姿势。强度复查指定拟合键、骨名和 X/Y/Z 轴，冷开对照整数与半帧的驱动强度和网格位移。"), 0
    if op == "通用件":
        from stock_cli import run

        return run(args[1:], quiet, verbose)
    if args == ["帮助", "通用件"]:
        from stock_cli import guide

        return guide(), 0
    if args in (["通用件自测"], ["通用件复验"], ["通用件复验", "--桌面"]):
        from stock_test import run, verify, desktop

        return (run() if op == "通用件自测" else desktop() if len(args) > 1 else verify(quiet)), 0
    if args == ["量体复验", "--桌面"]:
        from measure_accept import desktop

        return desktop(), 0
    if args == ["量体自测"]:
        from measure_test import run

        return run(), 0
    if args in (["量体复验"], ["量体复验", "--出图"]):
        from measure_accept import verify

        return verify(quiet, "--出图" in args), 0
    if args == ["帮助", "贴合"]:
        from seat_cli import USAGE
        from measure_accept import socket

        return dict(
            用法=USAGE,
            请求=socket()[2],
            说明="用有权重点向目标面组做正向投影。以回装后的最近面而非射线长度检查间距。",
        ), 0
    if op == "贴合":
        from seat_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "量体"]:
        from measure_cli import USAGE
        from measure_accept import example

        return dict(用法=USAGE, 标尺=example()[1], 说明="选区可指定面组，截面必须形成单一闭合环。"), 0
    if op == "量体":
        from measure_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "权重"]:
        from skin_cli import USAGE
        from skin_accept import demo

        example = demo()[1]
        example["权重"] = {"摆动": [[20, 31, 0.5], [31, 0.9]]}
        return dict(
            方案比较="--比较 复用反求文件，另给调权档和单键补形计划。对照原样、仅调权、仅补形、调权后补形。只有通过的推荐项可导出。",
            原网格反求="目标文件给来源、控制、绑定摘要，可调骨、点号、偏差上限、邻差上限、容差mm、目标面。仅校准档参与求解，留出档独立验证。详见weights.md。",
            用法=USAGE, 格式示意=example, 范围="来源用原拓扑组合摘要。旋转度以静止世界轴给出，按父骨叠加。"
        ), 0
    if op == "权重":
        from skin_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "定形"]:
        from imprint_cli import USAGE
        from imprint_accept import example

        return dict(
            用法=USAGE,
            示例笔序=example()[2],
            范围="原序直建面。两次实体回装，同档复查全部部件。只返回独立试样及其原件地址。",
        ), 0
    if op == "定形":
        from imprint_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "多视"]:
        from multiview_cli import USAGE, example

        return dict(
            用法=USAGE, 示例=example()[1], 范围="正交实体视图，角度沿用轮廓坐标。按毫米定中心和画宽。",
            quick_preview="views --quick model.blend [--output NEW_DIR] [--gray] [--size 640 800] [--angles '[[0,0],[-40,0],[-90,0]]'] [--reference before.blend]"
        ), 0
    if op == "多视":
        if len(args) >= 3 and args[1].lower().endswith(".blend") and args[2] == "--快览":
            args = [op, "--快览", args[1], *args[3:]]
        if args[1:2] == ["--快览"]:
            from fast_preview import command
            return command(args[1:])
        from multiview_cli import command

        return command(args[1:], verbose)
    if args == ["帮助", "合缝"]:
        from seam_cli import USAGE

        return dict(
            用法=USAGE,
            范围="明确给出上下两片相邻四边面的矩形点阵、可动点、单档和投影方向，只改原线性形态的 Z 位移。",
        ), 0
    if op == "合缝":
        from seam_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "顺角"]:
        from quad_cli import USAGE

        return dict(
            用法=USAGE,
            请求=[dict(部件="试片", 形态="弯曲", 限移mm=0.2, 固定轴="X", 保护=[])],
            限制="只修正明确给出的线性形态，不动静止基准。保护点、固定轴、限移和非凸角不符合要求时拒收。",
        ), 0
    if op == "顺角":
        from quad_cli import command

        return command(args[1:], verbose, quiet)
    if args == ["帮助", "动作"]:
        return dict(
            用法="动作 assembly.json controls.json [--样件 [--补光 数值]] [--静帧 名称] [--明细]",
            试笔="动作 assembly.json controls.json --试笔 stroke.json [--部件 名称] [--量尺 size.json] [--视窗 opening.json] [--定位] [--明细]",
            定位="动作 assembly.json controls.json --定位。只读返回误带与静区选区，复位后从剪贴板选点。可搭配试笔。",
            遮挡="动作 assembly.json controls.json --视窗 rulers.json。每个标尺可附姿势名称数组，缺测、共深和截断单列。",
            面角="动作 assembly.json controls.json --面角。比较四边面局部非凸、真实剖分和对角线切换。",
            体验="动作 --试笔 --示例",
            扫段="加 --扫段 4，从静止按复测顺序插值，每段四步，累计不超过48步。--试笔 也接收连雕数组。",
            量尺=[dict(名称="局部", 长=[1, 2], 宽=[3, 4])],
            对照="试笔同档检查无笔和带笔，默认主件，不写样件。--明细 含分档和静止面选区。缺测、误带或穿插返回 2。",
            原理="形态使用绑定配方摘要的点号和位移，刚性件以指定世界毫米坐标为轴旋转。逐档查实测点、相交和形态联动。",
            保护="可给各形态指定作用域，面组以外及避让盒内的点保持静止。未指定项会列出。弧线补形仅使用原控制点集内的数值曲线。",
        ), 0
    if op in ("帮助", "示例") and len(args) >= 2 and args[1] != "动作":
        from recipes import region_help, native_example, GENERATORS, example, STUDIES, point_help

        k = args[1]
        if k in GENERATORS:
            check(len(args) == 2 or op == "示例" and args[2:] == ["--源码"], "示例 函数名 [--源码]")
            return native_example(k, op == "帮助", len(args) == 3), 0
        if k in STUDIES:
            return example(k, op == "帮助"), 0
        if k == "图点" and op == "帮助":
            return point_help(), 0
        if k in ("形检", "雕刻", "区域") and op == "帮助":
            data = region_help(k)
            if k == "形检":
                data["delivery"] = "inspect --delivery INPUT.blend --list 列网格及世界毫米尺寸、包围盒，--spec spec.json 验收。多件可用 inspect --delivery --example multi 查看对象、间距和交叉规格，见 delivery_check.md"
            return data, 0
        if k == "放样":
            if op == "帮助":
                return dict(
                    输入="放样 配方/-/D码 [--回装 | --样件 | --出图] [--对照 原配方] [--灰模 | --斑马] [--补光 0–2] [--视角 '[[0,0],[-45,0]]']",
                    quick_preview="loft recipe.json --render --quick [--size 640 800] [--output NEW_DIR]。CPU 正交快览，不依赖 CUDA 或 EGL。已有工程用 views --quick model.blend。",
                    cycles="--render [--device hybrid|cpu] [--samples 1..4096]。默认 CUDA + CPU，显式 cpu 适用于无显卡环境。详见 fast_preview.md。",
                    allowed_intersections='组合配方可声明允许嵌接的部件对，如 [{"a":"Plate","b":"Pin","max_intersections":100}]。上限可选。用 --validate 查看 between_parts，详见 standalone_export.md。',
                    delivery="--sample 返回库样件路径。需要可编辑工程时用 export input.json output.blend --verify，再用 inspect --delivery output.blend --spec spec.json。",
                    参考图="用 ./cli plan shell 从正侧轮廓起稿，独立检查外缘与穿插。",
                    局部复核="--continuous 截面序号 角度 半径mm 复核同片三档径向弦高，--verbose 展开极值方向和缺测。详见 surface.md",
                    截面变形="在形体的修形中给截面变形，指定选点和增量 [高度,宽差,深差,中心横移,中心纵移]。首尾归零，可给轴向、宽向、原点、切线、保护和限移。详见surface.md",
                ), 0
            return example("弯袖", False), 0
        raise ValueError("可用试样 " + "、".join(list(GENERATORS) + list(STUDIES)))
    if op == "动作":
        from pose_cli import command
    elif op in ("诊断", "曲面扫描"):
        from surface_cli import command
    elif op == "形检":
        from shape_check import command
    elif op == "轮廓":
        from silhouette_cli import command
    elif op == "视窗":
        from sight_cli import command
    elif op == "格纹":
        from band_cli import command
    elif op == "组检":
        from assembly_cli import command
    elif op == "雕刻":
        from sculpt_cli import command
    elif op == "区域":
        from region_cli import command
    else:
        raise ValueError("此入口只运行独立工具。请用 ./cli help")
    return command(args[1:], verbose, quiet)


def write_json(result, pretty):
    if pretty:
        from morpheion_core import json_io
        return json_io.public_dumps(result, ensure_ascii=False, allow_nan=False, sort_keys=True, indent=2)
    return canonical(result)


if __name__ == "__main__":
    pretty = sys.argv[1:2] == ["--pretty"] or sys.argv[-1:] == ["--pretty"]
    if pretty:
        sys.argv.pop(1 if sys.argv[1] == "--pretty" else -1)
    try:
        from interface import dispatch
        from activity_cli import execute
        from session_client import command_scope
        with command_scope():
            result, status = execute(sys.argv[1:], lambda: dispatch(sys.argv[1:], main))
        print(result if isinstance(result, str) and "--source" in sys.argv else write_json(result, pretty))
        sys.exit(status)
    except Exception as e:
        from morpheion_core.bridge import WorkerError
        error = dict(错误=str(e) or type(e).__name__)
        if isinstance(e, WorkerError):
            error.update(error_code=e.code, category="runtime", auto_replayed=False,
                         recovery="检查当前运行目录与命名空间，核对已有产物后可改用 MORPHEION_AGENTKIT_ISOLATED=1。")
        elif sys.argv[1:2] == ["generate"]:
            from environment_probe import cpp_failure
            issue = cpp_failure(e)
            if issue not in ("CPP_COMPILE_FAILED", "CPP_RUN_FAILED"):
                reason = ("--disable-userns 无法设置嵌套命名空间限制。" if issue.startswith("BWRAP_DISABLE_USERNS_") else "")
                error.update(error_code=issue, category="environment", auto_replayed=False,
                             recovery=reason + "隔离生成不可用。用 example knob 查看 JSON 截面格式，按部件 loft recipe.json --validate，并独立组装。普通截面不能直接用于 sculpt。")
        elif sys.argv[1:2] == ["export"]:
            error.update(error_code="EXPORT_FAILED", category="delivery", auto_replayed=False,
                         recovery="核对源文件、外部依赖及错误详情，使用未占用的目标文件名。")
        elif sys.argv[1:3] == ["inspect", "--delivery"]:
            error.update(error_code="DELIVERY_CHECK_FAILED", category="delivery", auto_replayed=False,
                         recovery="用 inspect --delivery MODEL.blend --list 核对名称，--example multi 查看多对象规格。")
        print(write_json(error, pretty))
        sys.exit(1)
