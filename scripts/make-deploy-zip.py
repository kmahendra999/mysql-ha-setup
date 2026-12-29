#!/usr/bin/env python3
"""Build /home/ubuntu/mysql-ha-ansible.zip for copying to another environment (excludes huge/sensitive artifacts)."""
from __future__ import annotations

import zipfile
from pathlib import Path

PROJECT = Path("/home/ubuntu/mysql-ha-ansible").resolve()
OUTPUT = Path("/home/ubuntu/mysql-ha-ansible.zip").resolve()

# Omit: large bundle (re-fetch via playbook / group_vars URL), SQL dumps (sensitive / re-generated).
EXCLUDE_SUFFIXES = {".sql"}
EXCLUDE_NAMES = {
    "mysql-server_8.0.33-1ubuntu22.04_amd64.deb-bundle.tar",
}
SKIP_DIR_NAMES = {"__pycache__", ".git"}


def main() -> None:
    if not PROJECT.is_dir():
        raise SystemExit(f"Missing project dir: {PROJECT}")

    count = 0
    with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in PROJECT.rglob("*"):
            if path.is_dir():
                continue
            if path.suffix.lower() in EXCLUDE_SUFFIXES and path.parent.name == "files":
                continue
            if path.name in EXCLUDE_NAMES:
                continue
            if path.suffix == ".pyc":
                continue
            if any(part in SKIP_DIR_NAMES for part in path.parts):
                continue
            arcname = path.relative_to(PROJECT.parent)
            zf.write(path, arcname)
            count += 1

    size_mb = OUTPUT.stat().st_size / (1024 * 1024)
    print(f"Wrote {OUTPUT} ({size_mb:.2f} MiB, {count} files)")


if __name__ == "__main__":
    main()
