#!/usr/bin/env python3
"""
Launch Sims 4 via Steam.
"""

import argparse
import subprocess
import sys

SIMS4_APP_ID = "1222670"


def launch(wait: bool = False) -> int:
    """Launch Sims 4 through Steam."""
    cmd = ["steam", f"steam://run/{SIMS4_APP_ID}"]

    print(f"Launching Sims 4 (App ID: {SIMS4_APP_ID})...")

    if wait:
        # Use -applaunch which blocks until game exits
        cmd = ["steam", "-applaunch", SIMS4_APP_ID]
        result = subprocess.run(cmd)
        return result.returncode
    else:
        # Fire and forget using steam:// protocol
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("Game starting in background.")
        return 0


def main():
    parser = argparse.ArgumentParser(description="Launch Sims 4 via Steam")
    parser.add_argument("--wait", action="store_true", help="Wait for game to exit")
    args = parser.parse_args()

    sys.exit(launch(wait=args.wait))


if __name__ == "__main__":
    main()
