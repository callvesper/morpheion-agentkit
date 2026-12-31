from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED
from pathlib import Path
from tempfile import TemporaryDirectory

src = Path(__file__).resolve().parent
dest = src.parent / "plugins/figure_guide.zip"


def contents():
    files = {
        "figure_guide/" + n: (src / "figure_guide" / n).read_bytes()
        for n in (
            "__init__.py",
            "guide.py",
            "spindle.py",
            "bridge.py",
            "hip.py",
            "torso.py",
            "motion.py",
            "catalog.json",
        )
    }
    files["figure_guide/LICENSE"] = (src.parent / "LICENSE").read_bytes()
    return files


def verify(path=dest):
    files = contents()
    with ZipFile(path) as z:
        if z.namelist() != list(files) or any(
            z.read(n) != data for n, data in files.items()
        ):
            raise ValueError("人体建议插件与源码不一致")


def build():
    dest.parent.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        path = Path(tmp) / dest.name
        with ZipFile(path, "w") as z:
            for key, data in contents().items():
                info = ZipInfo(key)
                info.create_system = 3  # stable ZIP metadata on all build hosts
                z.writestr(info, data, compress_type=ZIP_DEFLATED)
        verify(path)
        path.replace(dest)
    return dest


if __name__ == "__main__":
    print(build())
