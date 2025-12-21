#!/usr/bin/env python3
"""
Decompile .pyc files from the extracted game archives.

Uses fallback chain: uncompyle6 → decompyle3 → unpyc37
Supports parallel processing by subfolder.
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import signal
from multiprocessing import Pool, cpu_count
from pathlib import Path
from contextlib import contextmanager, redirect_stderr, redirect_stdout

# Add unpyc37 to path
sys.path.insert(0, str(Path(__file__).parent / "unpyc37"))

ROOT = Path(__file__).parent.parent
DECOMPILED = ROOT / "decompiled"
TIMEOUT_SECONDS = 60


class TimeoutError(Exception):
    pass


@contextmanager
def timeout(seconds):
    """Context manager for timeout on Unix systems."""
    def handler(signum, frame):
        raise TimeoutError("Timeout")

    old_handler = signal.signal(signal.SIGALRM, handler)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)


@contextmanager
def suppress_output():
    """Suppress both stdout and stderr."""
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        yield


def try_uncompyle6(pyc_path: Path, py_path: Path) -> bool:
    from uncompyle6.main import decompile_file
    with open(py_path, "w") as out:
        decompile_file(str(pyc_path), outstream=out)
    return True


def try_decompyle3(pyc_path: Path, py_path: Path) -> bool:
    from decompyle3.main import decompile_file
    with open(py_path, "w") as out:
        decompile_file(str(pyc_path), outstream=out)
    return True


def try_unpyc37(pyc_path: Path, py_path: Path) -> bool:
    from unpyc3 import decompile
    result = decompile(pyc_path)
    with open(py_path, "w") as out:
        for line in result:
            out.write(str(line))
            out.write("\n")
    return True


DECOMPILERS = [
    ("uncompyle6", try_uncompyle6),
    ("decompyle3", try_decompyle3),
    ("unpyc37", try_unpyc37),
]


def decompile_one(pyc_path_str: str) -> tuple[str, bool, str]:
    """Decompile a single .pyc file. Returns (path, success, method)."""
    pyc_path = Path(pyc_path_str)
    py_path = pyc_path.with_suffix(".py")

    if py_path.exists():
        return pyc_path_str, True, "skipped"

    for name, decompiler in DECOMPILERS:
        try:
            with timeout(TIMEOUT_SECONDS), suppress_output():
                if decompiler(pyc_path, py_path):
                    if py_path.exists() and py_path.stat().st_size > 0:
                        return pyc_path_str, True, name
        except:
            pass
        finally:
            if py_path.exists() and py_path.stat().st_size == 0:
                try:
                    py_path.unlink()
                except:
                    pass

    if py_path.exists():
        try:
            py_path.unlink()
        except:
            pass
    return pyc_path_str, False, "all_failed"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("-j", "--jobs", type=int, default=cpu_count(),
                        help="Number of parallel jobs")
    parser.add_argument("subfolder", nargs="?", help="Only process this subfolder")
    args = parser.parse_args()

    if args.subfolder:
        search_path = DECOMPILED / args.subfolder
    else:
        search_path = DECOMPILED

    pyc_files = [str(p) for p in search_path.rglob("*.pyc")]
    total = len(pyc_files)

    print(f"Found {total} .pyc files in {search_path}", flush=True)
    print(f"Jobs: {args.jobs}, Timeout: {TIMEOUT_SECONDS}s", flush=True)
    print(flush=True)

    if total == 0:
        return

    stats = {"skipped": 0, "failed": 0}
    for name, _ in DECOMPILERS:
        stats[name] = 0

    completed = 0
    with Pool(args.jobs) as pool:
        for path, ok, method in pool.imap_unordered(decompile_one, pyc_files):
            if method == "skipped":
                stats["skipped"] += 1
            elif ok:
                stats[method] += 1
            else:
                stats["failed"] += 1

            completed += 1
            if completed % 50 == 0 or completed == total:
                succeeded = sum(stats[name] for name, _ in DECOMPILERS)
                print(f"[{completed}/{total}] ok:{succeeded} skip:{stats['skipped']} fail:{stats['failed']}", flush=True)

    print("\n--- Results ---", flush=True)
    for name, _ in DECOMPILERS:
        print(f"  {name}: {stats[name]}", flush=True)
    print(f"  skipped: {stats['skipped']}", flush=True)
    print(f"  failed: {stats['failed']}", flush=True)


if __name__ == "__main__":
    main()
