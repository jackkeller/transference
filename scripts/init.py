#!/usr/bin/env python3
"""Create an empty pack from template/.

Usage: scripts/init.py [pack-dir]   (default: $TRANSFERENCE_HOME, else ~/.transference)
Exits 1 if the directory already exists.
"""

import shutil
import sys
from pathlib import Path

import validate

TEMPLATE = Path(__file__).resolve().parent.parent / "template"


def main():
    root = validate.pack_dir(*sys.argv[1:2], must_exist=False)
    if root.exists():
        print(f"{root} already exists; nothing changed", file=sys.stderr)
        return 1
    shutil.copytree(TEMPLATE, root)
    print(f"created an empty pack at {root}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
