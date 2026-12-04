#!/usr/bin/env python3
"""Assemble one TownCompute third-party archive.

Usage:
    python -I scripts/assemble.py --pins pins.toml --system <system> --tag <tag>
        --lucidd-dir <dir> --llama-archive <file> --licenses <dir> --out <archive>

Steps:
  1. verify the llama.cpp archive's SHA-256 against pins.toml (fail on mismatch);
  2. extract it and find the folder holding llama-server;
  3. stage lucidd, runtime/, LICENSES/ and SOURCE.txt;
  4. write a .zip (Windows) or .tar.gz archive with those entries at its root.

Everything stays inside a temporary directory next to --out. Stdlib only.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
import time
import tomllib
import zipfile
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def find_runtime_root(extract_dir: Path) -> Path:
    """Return the directory that holds llama-server (or llama-server.exe)."""
    for candidate in extract_dir.rglob("*"):
        if candidate.is_file() and candidate.name in ("llama-server", "llama-server.exe"):
            return candidate.parent
    raise SystemExit(f"assemble: no llama-server under {extract_dir}")


def copy_tree(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)


def write_source(dst: Path, *, tag: str, system: str, pin: dict, lucid: dict,
                 llama: dict) -> None:
    built = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    run = os.environ.get("GITHUB_RUN_ID", "local")
    text = f"""TownCompute third-party build
tag: {tag}
system: {system}
built: {built}
workflow run: {run}

LUCID (lucidd)
  source: {lucid['repo']}
  commit: {lucid['commit']}
  license: {lucid['license']} (full text: LICENSES/AGPL-3.0-or-later.txt)

llama.cpp runtime
  source: {llama['repo']}
  release: {llama['build']}
  asset: {pin['filename']}
  sha256: {pin['sha256']}
  license: {llama['license']} (full text: LICENSES/llama.cpp-MIT.txt)
"""
    (dst / "SOURCE.txt").write_text(text, encoding="utf-8")


def make_archive(out: Path, stage: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    if out.name.endswith(".zip"):
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(stage.rglob("*")):
                zf.write(path, path.relative_to(stage).as_posix())
    elif out.name.endswith(".tar.gz"):
        with tarfile.open(out, "w:gz") as tf:
            for path in sorted(stage.iterdir()):
                tf.add(path, arcname=path.name)
    else:
        raise SystemExit(f"assemble: unsupported archive extension for {out}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pins", required=True)
    parser.add_argument("--system", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--lucidd-dir", required=True)
    parser.add_argument("--llama-archive", required=True)
    parser.add_argument("--licenses", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    with open(args.pins, "rb") as fh:
        pins = tomllib.load(fh)
    pin = next((a for a in pins.get("asset", []) if a.get("system") == args.system), None)
    if pin is None:
        raise SystemExit(f"assemble: no [[asset]] for system {args.system}")

    llama_archive = Path(args.llama_archive)
    if not llama_archive.is_file():
        raise SystemExit(f"assemble: missing {llama_archive}")
    actual = sha256_file(llama_archive)
    if actual != pin["sha256"]:
        raise SystemExit(
            f"assemble: sha256 mismatch for {llama_archive.name}: "
            f"got {actual}, expected {pin['sha256']}"
        )
    print(f"ok: {llama_archive.name} sha256 {actual}")

    lucidd_dir = Path(args.lucidd_dir)
    lucidd = next(
        (p for p in (lucidd_dir / "lucidd.exe", lucidd_dir / "lucidd") if p.is_file()),
        None,
    )
    if lucidd is None:
        raise SystemExit(f"assemble: no lucidd or lucidd.exe in {lucidd_dir}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tc-deps-", dir=out.parent) as tmp:
        tmpdir = Path(tmp)
        extract_dir = tmpdir / "llama"
        extract_dir.mkdir()
        shutil.unpack_archive(str(llama_archive), str(extract_dir))
        runtime_root = find_runtime_root(extract_dir)
        print(f"ok: llama runtime root {runtime_root.relative_to(extract_dir)}")

        stage = tmpdir / "stage"
        stage.mkdir()
        shutil.copy2(lucidd, stage / lucidd.name)
        copy_tree(runtime_root, stage / "runtime")
        copy_tree(Path(args.licenses), stage / "LICENSES")
        write_source(stage, tag=args.tag, system=args.system, pin=pin,
                     lucid=pins["lucid"], llama=pins["llama_cpp"])
        make_archive(out, stage)

    with zipfile.ZipFile(out) if out.name.endswith(".zip") else tarfile.open(out) as arc:
        names = arc.namelist()
    required = {"lucidd.exe" if args.system == "windows-x64" else "lucidd",
                "SOURCE.txt", "LICENSES"}
    missing = required - {n.rstrip("/") for n in names}
    if missing:
        raise SystemExit(f"assemble: archive is missing {sorted(missing)}")
    print(f"ok: wrote {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
