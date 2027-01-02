"""Build a self-contained DSH bundle using the npm tarball format."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
STUDIO = HERE.parent / "studio"
SKILL = HERE.parent / ".agents/skills/morpheion-agentkit-modeling"
RUNTIME = HERE / "runtime"
PACKAGE = json.loads((HERE / "package.json").read_bytes())
NAME = f"dsh-morpheion-agentkit-{PACKAGE['version']}.tgz"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def adapt_skill(src):
    text = src.read_text(encoding="utf-8")
    text = text.replace("在本仓库用造型台", "在 DSH 中用造型台").replace("../studio/", "studio/")
    if src.name == "SKILL.md":
        head = text.index("从仓库根运行")
        tail = text.index("- 通用项目", head)
        text = text[:head] + (
            "从 morpheion_agentkit_status 恢复当前任务。按项目规则操作，只用显式输入。"
            "下面列出的座舱参数逐项放进 morpheion_agentkit_execute 的 argv，不加可执行文件名。"
            "查帮助用 morpheion_agentkit_search，按问题分项用 morpheion_agentkit_plan，曲面折痕用 execute 的 surface-scan，报告复诊用 report-diagnose 或 morpheion_agentkit_diagnose，"
            "用 morpheion_agentkit_review 记录结论。工作目录是会话项目。文档及样件位于技能目录下的 ../../studio/。\n\n"
        ) + text[tail:]
        head = text.index("## 最小示范")
        tail = text.index("## 验证与撤回", head)
        text = text[:head] + """## 最小示范

在工作目录用 morpheion_agentkit_execute 逐条传入以下参数，旋钮只作演练。输出必须用新文件名。

```json
{"argv":["example","knob"],"output":"knob.json"}
{"argv":["loft","knob.json","--validate","--next"]}
{"argv":["export","knob.json","knob.blend","--verify"]}
{"argv":["inspect","--delivery","--example"],"output":"checks.json"}
{"argv":["inspect","--delivery","knob.blend","--spec","checks.json"]}
```

""" + text[tail:]
    return (text.replace("从仓库根运行", "用 morpheion_agentkit_execute 运行")
            .replace("表中命令参数都接在 `./studio/cli` 后。", "")
            .replace("表中参数接在 `./studio/cli` 后。", "")
            .replace("./studio/cli ", ""))


def prepare():
    # Pack only files verified by the release builder, never workspace contents.
    if not (STUDIO / "release.py").is_file() or not SKILL.is_dir():
        require((RUNTIME / "manifest.json").is_file(), "请在造型台源码目录打包")
        return
    subprocess.run([sys.executable, "-B", str(STUDIO / "release.py")], check=True, cwd=STUDIO)
    with tempfile.TemporaryDirectory(dir=HERE) as td:
        dest = Path(td) / "runtime"
        engine = dest / "studio"
        archive = STUDIO / "release/morpheion-agentkit-0.0.1.zip"
        members = {}
        with zipfile.ZipFile(archive) as bundle:
            for info in bundle.infolist():
                name = info.filename
                require(not Path(name).is_absolute() and ".." not in Path(name).parts, name)
                content = bundle.read(info)
                file = engine / name
                file.parent.mkdir(parents=True,exist_ok=True)
                file.write_bytes(content)
                file.chmod((info.external_attr >> 16) & 0o777)
                members[name] = digest(content)
        for rel in ("SKILL.md","references/character.md"):
            out = dest / "skills/morpheion-agentkit-modeling" / rel
            out.parent.mkdir(parents=True,exist_ok=True)
            out.write_text(adapt_skill(SKILL / rel), encoding="utf-8")
        for out in (dest / "skills").rglob("*.md"):
            for target in re.findall(r"\]\(([^)]+)\)", out.read_text("utf-8")):
                ref = (out.parent / target.split("#")[0]).resolve()
                require(ref.is_relative_to(dest) and ref.is_file(), "技能引用未随包发布 " + target)
        manifest = {"archive": digest(archive.read_bytes()), "files": members}
        (dest / "manifest.json").write_text(json.dumps(manifest, sort_keys=True), encoding="utf-8")
        shutil.copyfile(engine / "LICENSE", HERE / "LICENSE")
        # Refuse to overwrite unrelated data if someone has reused the build path.
        old = Path(td) / "previous"
        if RUNTIME.exists():
            require((RUNTIME / "manifest.json").is_file() and not RUNTIME.is_symlink(), "runtime 非构建目录")
            RUNTIME.rename(old)
        try:
            dest.rename(RUNTIME)
        except BaseException:
            if old.exists():
                old.rename(RUNTIME)
            raise


def verify(path, *, root=HERE):
    expected = {"package.json", "README.md", "LICENSE", "index.js", "image-budget.js", "bridge.py", "cordis.patch.yml",
                "test.mjs", "pack.py", "locale/en.json", "locale/zh.json", "runtime/manifest.json",
                "runtime/skills/morpheion-agentkit-modeling/SKILL.md", "runtime/skills/morpheion-agentkit-modeling/references/character.md"}
    manifest = json.loads((root / "runtime/manifest.json").read_bytes())
    expected.update("runtime/studio/"+rel for rel in manifest["files"])
    with tarfile.open(path, "r:gz") as tgz:
        seen = set()
        for item in tgz:
            rel = item.name.removeprefix("package/")
            require(item.isfile() and item.name.startswith("package/") and rel in expected and rel not in seen,
                    "非交付文件或重复项 " + rel)
            seen.add(rel)
            data = tgz.extractfile(item).read()
            require(data == (root / rel).read_bytes(), "打包内容不一致 " + rel)
            if rel.startswith("runtime/studio/"):
                require(digest(data) == manifest["files"][rel[15:]], "工具摘要不符 " + rel)
            if rel.endswith((".md",".py",".js",".mjs",".cjs",".html",".txt",".json",".yml",".sh")) or rel.endswith("/cli"):
                require(os.fsencode(str(HERE.parent)) not in data and not re.search(rb"/home" rb"/[^/\s]+/", data),
                        "发现本机绝对路径 " + rel)
        require(expected == seen, "缺少文件 " + str(sorted(expected-seen)[:4]))
    return {"file":str(path),"members":len(expected),"bytes":path.stat().st_size,"sha256":digest(path.read_bytes())}


def pack():
    prepare()
    dist = HERE / "dist"
    dist.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dist) as td:
        subprocess.run([shutil.which("npm") or "npm","pack","--ignore-scripts","--offline","--silent","--pack-destination",td],
                       cwd=HERE, check=True)
        candidate, = Path(td).glob("*.tgz")
        result = verify(candidate)
        target = dist / NAME
        candidate.replace(target)
        (dist / (NAME+".sha256")).write_text(result["sha256"]+"  "+NAME+"\n")
        print(json.dumps({**result,"file":str(target)},ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--check", type=Path)
    options = parser.parse_args()
    if options.prepare:
        prepare()
    elif options.check:
        print(json.dumps(verify(options.check),ensure_ascii=False))
    else:
        pack()
