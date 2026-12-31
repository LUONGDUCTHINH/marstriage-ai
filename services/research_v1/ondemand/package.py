"""Append only E1.73 entrypoints to the three verified ARM64 release archives."""

import hashlib
import shutil
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ART = HERE.parents[2] / "artifacts"
PINS = {
    "api": "308f9c6063f748391d95ecd6f304bc5d932d4d3e27542872591ed8f3a24086ae",
    "dispatcher": "b4c9b5a4b6d7850e92eca06b7bd64bbcb1230a95f1539f736b3a0a514881c9bd",
    "observer": "96b79ab45ed5b40b8df22bf4bd386fe3e9f2093e0d473e5ac01f2bc39b4f33f6",
}


def package():
    dest = ART / "e1_73"
    dest.mkdir(mode=0o700, exist_ok=True)
    for name, pin in PINS.items():
        src = ART / "e1_47" / (name + ".zip")
        if hashlib.sha256(src.read_bytes()).hexdigest() != pin:
            raise ValueError("Invalid base " + name)
        out = dest / src.name
        shutil.copyfile(src, out)
        module = "demand_api.py" if name == "api" else "demand_runtime.py"
        with zipfile.ZipFile(out, "a") as archive:
            code = (HERE / module).read_bytes()
            compile(code, module, "exec")
            entry = zipfile.ZipInfo(module)
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, code)
            if archive.testzip():
                raise ValueError("Corrupt package")
        print(name, hashlib.sha256(out.read_bytes()).hexdigest())


if __name__ == "__main__":
    package()
