"""Control absolute-key overlays from explicit input files, with independent cold verification."""

import json
import os
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from morpheion_agentkit.core import check
from morpheion_agentkit.interpose import Recipe
from morpheion_agentkit.interpose_case import example
from loft_payload import publish
from station import read_recipe
from storage import ROOT, sha


def guide():
    return dict(
        用法="补样 --示例 [--工程]，补样 table.json，补样 --试算 工程.blend table.json [--另存 copy-new.blend]",
        示例=example(),
        复验="补样自测、补样复验、补样复验 --桌面",
        说明="密集线性绝对形态按时段插入独立的间帧补量。随骨用承载骨的局部坐标，随面跟踪非线性偏移。",
        边界="只读试算。另存复制后复开检查修正层与单撤。工作副本保留原形态，邻件接触请另做碰撞复查。",
    )


def file_run(args, *, family="interpose"):
    from plugin_build import verified

    verified()
    source = Path(args[1]).absolute()
    path = Path(args[2]).absolute()
    check(
        source.is_file()
        and source.suffix.lower() == ".blend"
        and path.suffix == ".json"
        and path.is_file()
        and path.stat().st_size <= 24 * 1024**2,
        "请明确给出本地工程和不超过 24 MiB 的 JSON",
    )
    dest = temp = None
    if len(args) == 5:
        dest = Path(args[4]).absolute()
        check(
            args[3] == "--另存"
            and dest.parent.is_dir()
            and dest.suffix == ".blend"
            and not (dest.exists() or dest.is_symlink()),
            "请明确指定新副本，不覆盖旧工程",
        )
        temp = dest.with_name(".morpheion_agentkit-" + uuid4().hex + ".blend")
    model = sha(source)
    plan = sha(path)
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(
            os.environ,
            HOME=tmp,
            XDG_CONFIG_HOME=tmp,
            XDG_CACHE_HOME=tmp,
            PYTHONDONTWRITEBYTECODE="1",
            OPENBLAS_NUM_THREADS="1",
            TMPDIR=tmp,
        )

        def launch(step, filename, record):
            cmd = [
                os.environ["BLENDER"],
                "--factory-startup",
                "-b",
                "-Y",
                "-t",
                "5",
                "--python-exit-code",
                "1",
                str(filename),
                "-P",
                str(ROOT / ("flex_file.py" if family in ("flex","flex_track") else "interpose_file.py")),
                "--",
                family,
                step,
                str(filename),
                str(path),
                str(record),
                str(temp) if temp else "-",
            ]
            r = subprocess.run(
                cmd,
                env=env,
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            check(
                r.returncode == 0,
                {"flex":"关节弧","flex_track":"量链","slot":"分槽","palette":"列槽","hem":"改摆","allowance":"适衣","drape":"叠片","transfer":"转移","flare":"扩口","cladding":"覆层","edition":"复调","grade": "材质调色", "groom": "发束梳理", "cohort": "整组同移", "interpose": "间帧补样"}[
                    family
                ]
                + "失败 "
                + r.stdout[-1200:],
            )
            check(sha(source) == model and sha(path) == plan, "工程或清单变化")

        try:
            result = Path(tmp) / "scene.json"
            launch("装入" if temp else "试算", source, result)
            info = json.loads(result.read_bytes())
            info["来源"] = model
            info["清单"] = plan
            if temp:
                launch("核对", temp, result)
                info["工程"] = str(dest)
                info["sha256"] = sha(temp)
                info["冷开单撤"] = True
                os.link(temp, dest)
            return info
        finally:
            if temp:
                temp.unlink(missing_ok=True)


def command(args, detail=False):
    if len(args) in (3, 5) and args[0] == "--试算":
        result = file_run(args)
        if not detail:
            result.pop("分段", None)
        return result, 0
    check(len(args) == 1 or args == ["--示例", "--工程"], "请查看 帮助 补样")
    doc = example() if args[0] == "--示例" else read_recipe(args[0])
    spec = doc["配方"] if type(doc) is dict and set(doc) == {"配方", "对象"} else doc
    recipe = Recipe(spec)
    result = dict(
        补样表=str(publish(doc)),
        目标=sorted(recipe.rules),
        涉及间隔=len(recipe.schedule),
        原输入=recipe.digest,
        合计时刻数=sum(len(t) for r in recipe.rules.values() for t in r.period.values()),
    )
    if detail:
        result["配方"] = doc
    if len(args) == 2:
        from interpose_study import export

        result.update(export(spec))
    return result, 0


def verify():
    a, _ = command(["--示例", "--工程"])
    b, _ = command(["--示例", "--工程"])
    check(b["复用"] and a["冷开"] == b["冷开"], "试片复用发生变化")
    with tempfile.TemporaryDirectory() as folder:
        source = a["原片"]
        dest = Path(folder) / "copy-new.blend"
        before = sha(Path(source))
        args = ["--试算", source, a["补样表"]]
        trial, _ = command(args)
        actual, _ = command([*args, "--另存", str(dest)])
        check(
            sha(Path(source)) == before
            and trial["批次"] == actual["批次"]
            and actual["新增键数"] == a["冷开"]["原生键数"]
            and actual["冷开单撤"]
            and sha(dest) == actual["sha256"],
            "外部试算与副本不符",
        )
        try:
            command([*args, "--另存", str(dest)])
        except ValueError:
            pass
        else:
            raise AssertionError("已有文件未拦截")
        check(sha(dest) == actual["sha256"], "已有副本被改")
    return dict(a, 复用一致=True, 外部另存=True)


def desktop():
    from adaptive_desktop import run

    return run(review=("补样", example(), ("修前", "试算", "装入", "定位", "撤回")))


def verify_copy(command, name, *options):
    a, _ = command(["--示例", *options, "--工程"])
    b, _ = command(["--示例", *options, "--工程"])
    check(b["复用"] and a["冷开"] == b["冷开"], f"已留版的{name}试样有变化")
    with tempfile.TemporaryDirectory() as temp:
        src = a["原片"]
        dst = Path(temp) / "copy.blend"
        before = sha(Path(src))
        args = ["--试算", src, a[name + "表"]]
        test, _ = command(args)
        last, _ = command([*args, "--另存", str(dst)])
        doc = a["冷开"][name]
        check(
            sha(Path(src)) == before
            and not test["写入"]
            and last["写入"]
            and last["冷开单撤"]
            and sha(dst) == last["sha256"]
            and all(test[k] == last[k] == v for k, v in doc.items()),
            "外部试算或另存结果不同",
        )
    return dict(a, 复用一致=True, 外部另存=True)
