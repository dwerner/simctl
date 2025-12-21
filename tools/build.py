#!/usr/bin/env python3
"""
Build script for Sims 4 script mods.

Compiles Python source files to .pyc and packages them into .ts4script files.
"""
from __future__ import annotations

import argparse
import compileall
import py_compile
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path
from typing import List

# Paths
ROOT = Path(__file__).parent.parent
SRC_DIR = ROOT / "src" / "scripts"
DIST_DIR = ROOT / "dist"
MODS_DIR = ROOT / "user-data" / "Mods"


def compile_sources(src_dir: Path, out_dir: Path, use_source: bool = False) -> list[Path]:
    """Compile .py files to .pyc, or copy .py files if use_source=True."""
    compiled = []

    for py_file in src_dir.rglob("*.py"):
        rel_path = py_file.relative_to(src_dir)

        if use_source:
            # Copy .py files directly
            out_path = out_dir / rel_path
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(py_file, out_path)
            compiled.append(out_path)
            print(f"  Copied: {rel_path}")
        else:
            # Compile to .pyc
            pyc_name = rel_path.with_suffix(".pyc")
            pyc_path = out_dir / pyc_name
            pyc_path.parent.mkdir(parents=True, exist_ok=True)

            try:
                py_compile.compile(str(py_file), cfile=str(pyc_path), doraise=True)
                compiled.append(pyc_path)
                print(f"  Compiled: {rel_path}")
            except py_compile.PyCompileError as e:
                print(f"  ERROR: {rel_path}: {e}", file=sys.stderr)
                return []

    return compiled


def create_ts4script(name: str, pyc_files: list[Path], base_dir: Path) -> Path:
    """Package compiled files into a .ts4script (zip) file."""
    output_path = DIST_DIR / f"{name}.ts4script"
    DIST_DIR.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(output_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for pyc_file in pyc_files:
            # Include mod name as package folder
            arcname = Path(name) / pyc_file.relative_to(base_dir)
            zf.write(pyc_file, arcname)
            print(f"  Packed: {arcname}")

    return output_path


def deploy(ts4script: Path) -> None:
    """Copy the .ts4script to the Mods folder."""
    dest = MODS_DIR / ts4script.name
    shutil.copy2(ts4script, dest)
    print(f"  Deployed: {dest}")


def build_mod(name: str, deploy_after: bool = True, use_source: bool = False) -> bool:
    """Build a single mod by name (subdirectory of src/scripts/)."""
    mod_src = SRC_DIR / name

    if not mod_src.exists():
        print(f"ERROR: Mod source not found: {mod_src}", file=sys.stderr)
        return False

    print(f"\nBuilding: {name}" + (" (source mode)" if use_source else ""))
    print("-" * 40)

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)

        # Compile or copy
        print("Copying..." if use_source else "Compiling...")
        compiled = compile_sources(mod_src, tmp_path, use_source=use_source)
        if not compiled:
            return False

        # Package
        print("Packaging...")
        ts4script = create_ts4script(name, compiled, tmp_path)
        print(f"  Created: {ts4script}")

        # Deploy
        if deploy_after:
            print("Deploying...")
            deploy(ts4script)

    print(f"\nBuild complete: {name}")
    return True


def build_all(deploy_after: bool = True, use_source: bool = False) -> bool:
    """Build all mods found in src/scripts/."""
    if not SRC_DIR.exists():
        print(f"ERROR: Source directory not found: {SRC_DIR}", file=sys.stderr)
        return False

    mods = [d.name for d in SRC_DIR.iterdir() if d.is_dir() and not d.name.startswith("_")]

    if not mods:
        print("No mods found to build.")
        return True

    success = True
    for mod in mods:
        if not build_mod(mod, deploy_after, use_source):
            success = False

    return success


def main():
    parser = argparse.ArgumentParser(description="Build Sims 4 script mods")
    parser.add_argument("mod", nargs="?", help="Mod name to build (default: all)")
    parser.add_argument("--no-deploy", action="store_true", help="Don't copy to Mods folder")
    parser.add_argument("--source", "-s", action="store_true", help="Deploy .py source files (for hot-reload)")
    args = parser.parse_args()

    if args.mod:
        success = build_mod(args.mod, deploy_after=not args.no_deploy, use_source=args.source)
    else:
        success = build_all(deploy_after=not args.no_deploy, use_source=args.source)

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
