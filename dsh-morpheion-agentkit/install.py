"""Optional offline migration for the original hoisted DSH Web development profile.

For normal installs, pass the .tgz to DSH's plugin manager. Here pnpm prepares
only the requested package in staging, even if other plugins aren't cached.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tarfile
import time

import yaml

import pack

HERE = Path(__file__).resolve().parent
NAME = pack.PACKAGE["name"]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def replace(path, old, data):
    check(not path.is_symlink() and path.read_bytes() == old, f"文件已变化 {path}")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        new = Path(tmp) / "new"
        new.write_bytes(data)
        new.chmod(path.stat().st_mode & 0o777)
        new.replace(path)


def stripped(lock):
    data = yaml.safe_load(lock)
    dep = data["importers"]["."].get("dependencies", {}).pop(NAME, {})
    if dep.get("version", "").startswith("file:"):
        for section in ("packages", "snapshots"):
            del data[section][NAME + "@" + dep["version"]]
    return data


def pnpm(folder, *args):
    subprocess.run(["pnpm", *args, "--offline", "--ignore-scripts"], cwd=folder,
                   check=True, timeout=90, stdout=subprocess.DEVNULL)


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def update(web, mode, apply):
    manifest = web / "package.json"
    lock = web / "pnpm-lock.yaml"
    local_lock = web / "node_modules/.pnpm/lock.yaml"
    workspace = web / "pnpm-workspace.yaml"
    module = web / "node_modules" / NAME
    archive = HERE / "dist" / pack.NAME
    target = web.parent.parent / "tools/morpheion-agentkit" / pack.NAME
    spec = "file:" + os.path.relpath(target, web)
    old = manifest.read_bytes()
    old_lock = lock.read_bytes()
    check(local_lock.read_bytes() == old_lock, "请先核对本机 pnpm 锁文件差异")
    check(yaml.safe_load(workspace.read_bytes()).get("nodeLinker") == "hoisted", "请使用 DSH 插件管理器安装")
    obj = json.loads(old)
    bundles = obj["dsh"]["profile"]["bundles"]
    deps = obj["dependencies"]
    before = deps.get(NAME)
    check(bundles.count(NAME) == int(NAME in deps), "原插件声明与依赖不一致")
    install = mode == "install"
    if before == "link:" + str(HERE):
        check(module.is_symlink() and module.resolve() == HERE, "旧链接已变化")
    elif before is not None:
        check(before == spec and not module.is_symlink() and module.is_dir(), "请用 DSH 插件管理器管理其他版本")
        pack.verify(target, root=module)
        if not install:
            with tarfile.open(target, "r:gz") as tar:
                entries = {x.name.removeprefix("package/") for x in tar}
            for item in module.rglob("*"):
                check(not item.is_symlink() and (item.is_dir() or item.relative_to(module).as_posix() in entries),
                      f"本机插件目录有额外文件，请先核对 {item}")
    else:
        check(not module.is_symlink() and not module.exists(), "已有同名模块目录")
    if install:
        check(archive.is_file(), "请先运行 python3 -B dsh-morpheion-agentkit/pack.py")
        result = pack.verify(archive)
        checksum = (result["sha256"] + "  " + pack.NAME + "\n").encode()
        sidecar = target.with_suffix(".tgz.sha256")
        check(not sidecar.is_symlink() and (not sidecar.exists() or sidecar.read_bytes() == checksum),
              "已有同版本不同摘要，请递增版本再发布")
        check(not target.is_symlink() and (not target.exists() or target.read_bytes() == archive.read_bytes()),
              "同版本已有不同内容，请递增版本再发布")
    if (install and before == spec) or (not install and before is None):
        print("无需变更", NAME)
        return

    with tempfile.TemporaryDirectory(dir=web.parent, prefix=".morpheion-agentkit-pnpm-") as tmp:
        stage = Path(tmp)
        shutil.copyfile(workspace, stage / workspace.name)
        shutil.copyfile(lock, stage / lock.name)
        # Dropping the old importer first prevents pnpm from retaining link: as the resolved version.
        if before is not None:
            del deps[NAME]
            (stage / manifest.name).write_bytes(encode(obj))
            pnpm(stage, "install", "--lockfile-only")
        if install:
            if before is None:
                bundles.append(NAME)
            # Use an equally deep temporary profile and the final relative spec.
            # Preflight points at the build artifact, so it writes no file to tools/.
            source = target if apply else archive
            if apply:
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.exists():
                    staged_archive = stage / archive.name
                    shutil.copyfile(archive, staged_archive)
                    os.link(staged_archive, target)
                if not sidecar.exists():
                    with sidecar.open("xb") as out:
                        out.write(checksum)
            deps[NAME] = "file:" + os.path.relpath(source, stage)
            (stage / manifest.name).write_bytes(encode(obj))
            pnpm(stage, "install", "--lockfile-only")
            single = stage / "single"
            single.mkdir()
            (single / manifest.name).write_bytes(encode({"private": True, "dependencies": {NAME: "file:" + str(source)}}))
            (single / workspace.name).write_text('packages: ["."]\nnodeLinker: hoisted\n')
            pnpm(single, "install")
            staged_module = single / "node_modules" / NAME
            pack.verify(source, root=staged_module)
        else:
            bundles.remove(NAME)
        data = encode(obj)
        new_lock = (stage / lock.name).read_bytes()
        check(stripped(old_lock) == stripped(new_lock), "检测到额外锁文件变化")
        parsed = yaml.safe_load(new_lock)
        row = parsed["importers"]["."].get("dependencies", {}).get(NAME)
        if install:
            check(row == {"specifier": deps[NAME], "version": deps[NAME]}, "发行包未正确写入锁文件")
            entry = parsed["packages"][NAME + "@" + deps[NAME]]
            digest = base64.b64encode(hashlib.sha512(archive.read_bytes()).digest()).decode()
            check(entry["resolution"]["integrity"] == "sha512-" + digest, "pnpm 包校验失败")
        else:
            check(row is None, "锁文件仍有插件依赖")
        if not apply:
            print("预检通过", mode, NAME)
            return
        backup = web.parent.parent / "morpheion-agentkit-backups" / str(time.time_ns())
        backup.mkdir(parents=True, mode=0o700)
        (backup / manifest.name).write_bytes(old)
        (backup / lock.name).write_bytes(old_lock)
        previous = stage / "previous"
        written = []
        moved = False
        created = False
        try:
            if before is not None:
                module.rename(previous)
                moved = True
            if install:
                module.parent.mkdir(exist_ok=True)
                staged_module.rename(module)
                created = True
            for path, original, updated in (
                (local_lock, old_lock, new_lock),
                (lock, old_lock, new_lock),
                (manifest, old, data),
            ):
                replace(path, original, updated)
                written.append((path, updated, original))
        except BaseException:
            if created:
                module.rename(staged_module)
            if moved:
                previous.rename(module)
            for path, now, original in reversed(written):
                replace(path, now, original)
            raise
    print("完成", mode, NAME, "变更前清单与锁文件", backup)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["install", "remove"])
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--profile", type=Path,
                        default=Path(os.environ.get("DSH_HOME", Path.home() / ".dsh")) / "profiles/web")
    opts = parser.parse_args()
    update(opts.profile.resolve(), opts.mode, opts.apply)
