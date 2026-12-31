"""Run Windows x64 package checks from Linux. Run under xvfb-run -a on headless hosts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
VERSION = json.loads((HERE / "plugin.json").read_bytes())["version"]
ARCHIVE = "blender-4.5.16-windows-x64.zip"
SHA256 = "e258e90a1ebc14798ad65b3426bc5f11f5e0e013541c61cc7c3ee9bbf4ca0ce6"


def wine_path(path):
    return "Z:" + str(path.resolve()).replace("/", "\\")


def verify(root, args):
    wine = shutil.which(args.wine)
    if not wine:
        raise SystemExit("请用 --wine 指定 Wine 可执行文件")
    wine = Path(wine).absolute()
    prefix = root / "prefix"
    env = dict(os.environ, WINEPREFIX=str(prefix), WINEDEBUG="-all", PYTHONUTF8="1",
               OPENBLAS_NUM_THREADS="1", MORPHEION_AGENTKIT_LOG="0")
    for k in ("MORPHEION_AGENTKIT_PYTHON", "PYTHONPATH", "PYTHONHOME", "MORPHEION_AGENTKIT_LOG_DIR"):
        env.pop(k, None)
    with args.archive.open("rb") as source:
        if hashlib.file_digest(source,"sha256").hexdigest()!=SHA256:
            raise ValueError("Blender Windows x64 ZIP 摘要不符")
    package = HERE.parent / "studio/release/morpheion-agentkit-0.0.1.zip"
    work = root / "工具台 Test"
    mcp = root / "Codex Plugin"
    for file, dest in ((args.archive,root),(package,work),(HERE/f"dist/morpheion-agentkit-codex-{VERSION}.zip",mcp)):
        with zipfile.ZipFile(file) as z:
            z.extractall(dest)
    blender = root / Path(ARCHIVE).stem
    python = blender / "4.5/python/bin/python.exe"
    env.update(BLENDER=wine_path(blender/"blender.exe"), WINEPATH=wine_path(python.parent))
    subprocess.run([wine,"cmd","/c","ver"],env=env,cwd=root,check=True,timeout=90)
    # Proton may ship its matching VKD3D libraries outside the default Wine prefix.
    for dll in (wine.parent.parent/"lib/vkd3d/x86_64-windows").glob("libvkd3d*.dll"):
        target = prefix/"drive_c/windows/system32"/dll.name
        if not target.exists():
            shutil.copyfile(dll,target)

    def run(cwd, *argv):
        subprocess.run([wine,python,"-X","utf8","-B",*argv],cwd=cwd,env=env,check=True,timeout=900)

    for name in ("test.py","plugin.json"):
        shutil.copyfile(HERE/name,mcp/name)
    run(mcp,"test.py","plugins/morpheion-agentkit/server.py")
    run(work,"-m","unittest","-v","portability_test")
    if not args.quick:
        run(work,"-m","unittest","-v","interface_test","discovery_test","diagnosis_test","loft_test",
            "measure_test","burst_test","rank_diagnosis_test","fit_test")
        run(work,"runtime_paths.py","test","mesh")
        run(work,"release.py")
        if package.read_bytes() != (work/"release/morpheion-agentkit-0.0.1.zip").read_bytes():
            raise ValueError("Windows 构建与本地发行包不同")



if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wine",default=os.environ.get("WINE","wine"))
    parser.add_argument("--archive",type=Path,default=Path.home()/".cache/morpheion-agentkit"/ARCHIVE)
    parser.add_argument("--quick",action="store_true",help="仅运行六工具和跨平台核心测试")
    opts=parser.parse_args()
    with tempfile.TemporaryDirectory(dir=Path.home(),prefix=".morpheion-agentkit-wine-") as temp:
        try:
            verify(Path(temp),opts)
        finally:
            # Wine flushes registry files after the last client process closes.
            prefix = Path(temp) / "prefix"
            if prefix.exists():
                server = Path(shutil.which(opts.wine)).absolute().with_name("wineserver")
                subprocess.run([server if server.is_file() else "wineserver","-w"],
                               env=dict(os.environ,WINEPREFIX=str(prefix)),check=True,timeout=60)
    print("Wine 下 Windows 版工具复验完成。原生 Windows 验收独立记录。")
