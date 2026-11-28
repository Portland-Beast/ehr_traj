"""Build the portable, versioned PE guidance skill from its three source files."""

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def build():
    source = Path(__file__).resolve().parents[1] / "guidance"
    version = json.loads((source / "ng158.json").read_text())["skill_version"]
    target = source / "dist" / f"pe-wells-guidance-v{version}.zip"
    target.parent.mkdir(exist_ok=True)
    with ZipFile(target, "w") as bundle:
        for name in ("SKILL.md", "ng158.json", "pe_wells.py"):
            entry = ZipInfo("pe-wells-guidance/"+name, (2026, 1, 1, 0, 0, 0))
            entry.compress_type = ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            bundle.writestr(entry, (source / name).read_bytes())
    return target


if __name__ == "__main__":
    print(build())
