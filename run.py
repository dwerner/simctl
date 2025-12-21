#!/usr/bin/env python3
"""
Convenience script: build all mods and launch the game.
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parent


def main():
    # Build
    print("=" * 50)
    print("BUILDING MODS")
    print("=" * 50)
    result = subprocess.run([sys.executable, ROOT / "tools" / "build.py"])
    if result.returncode != 0:
        print("\nBuild failed, not launching.")
        sys.exit(1)

    # Launch
    print("\n" + "=" * 50)
    print("LAUNCHING SIMS 4")
    print("=" * 50)
    subprocess.run([sys.executable, ROOT / "tools" / "launch.py"])


if __name__ == "__main__":
    main()
