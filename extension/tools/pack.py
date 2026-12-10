"""Zip the extension (runtime files only) to extension/dist/jev-extension.zip."""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {"test", "tools", "dist", "node_modules"}
SKIP_FILES = {"README.md"}


def main() -> Path:
    out = ROOT / "dist" / "jev-extension.zip"
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(ROOT.rglob("*")):
            rel = p.relative_to(ROOT)
            if p.is_dir() or rel.parts[0] in SKIP_DIRS or rel.name in SKIP_FILES:
                continue
            z.write(p, rel.as_posix())
    print("wrote", out, f"({out.stat().st_size} bytes)")
    return out


if __name__ == "__main__":
    main()
