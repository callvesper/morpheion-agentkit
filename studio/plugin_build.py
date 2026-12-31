"""Reproducible standalone add-on. No project files or model databases."""
from pathlib import Path
import tempfile,zipfile
D=Path(__file__).resolve().parent
ARCHIVE=D/"plugins"/"morpheion-agentkit.zip"

def contents():
    files = {"morpheion_agentkit/"+p.name:p.read_bytes() for p in sorted((D/"morpheion_agentkit").glob("*.py"), key=lambda p: p.name) if p.name not in ("bridge.py","assembly_check.py")}
    files["morpheion_agentkit/LICENSE"] = (D / "LICENSE").read_bytes()
    return files

def verified(path=ARCHIVE):
    expected = contents()
    with zipfile.ZipFile(path) as z:
        if z.namelist() != list(expected) or any(z.read(name) != data for name, data in expected.items()):
            raise ValueError("插件与源码不符，请运行 ./cli plugins")
    return expected


def build():
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ARCHIVE.parent) as d:
        tmp = Path(d) / ARCHIVE.name
        with zipfile.ZipFile(tmp, "w") as z:
            for name, data in contents().items():
                info = zipfile.ZipInfo(name)
                info.create_system = 3  # stable ZIP metadata on all build hosts
                z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
        verified(tmp)
        tmp.replace(ARCHIVE)
    return ARCHIVE


if __name__ == "__main__":
    print(build())
