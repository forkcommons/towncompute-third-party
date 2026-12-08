#!/usr/bin/env python3
"""Assemble one TownCompute third-party archive.

Usage:
    python -I scripts/assemble.py --pins pins.toml --system <system> --tag <tag>
        --lucidd-dir <dir> --llama-archive <file> [--llama-archive <file> ...]
        [--cudart-archive <file> ...]
        --licenses <dir> --out <archive>

Steps:
  1. verify each llama.cpp archive's SHA-256 against the pins.toml entry with
     the same filename (fail on mismatch);
  2. verify each cudart companion archive's SHA-256 against its owning asset's
     `cudart_sha256` (fail on mismatch or when it is not supplied);
  3. extract each llama.cpp archive and find the folder holding llama-server,
     then extract the owning asset's cudart archive into the SAME runtime_dir;
  4. stage lucidd, the runtime folder (`runtime/` by default, or the pin's
     `runtime_dir`, e.g. `runtime-cpu/`, `runtime-vulkan/` and `runtime-cuda/`),
     LICENSES/ and SOURCE.txt;
  5. write a .zip (Windows) or .tar.gz archive with those entries at its root.

Pass --llama-archive once per flavor. Linux x86_64 passes both the CPU and the
Vulkan archive; Windows passes both the Vulkan and CUDA archives. Pass
--cudart-archive once for every supplied asset that pins a cudart companion
(today only windows-x86_64-cuda); an asset that pins one is refused if its
cudart archive is missing.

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


def find_cudart_root(extract_dir: Path) -> Path:
    """Return the directory that holds the CUDA runtime DLLs, else the root."""
    for candidate in extract_dir.rglob("*"):
        if candidate.is_file() and candidate.name.lower().startswith("cudart64_"):
            return candidate.parent
    return extract_dir


def copy_tree(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        target = dst / item.name
        if item.is_dir():
            shutil.copytree(item, target, dirs_exist_ok=True)
        else:
            shutil.copy2(item, target)


def write_source(dst: Path, *, tag: str, system: str, pins: list[dict],
                 lucid: dict, llama: dict) -> None:
    built = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    run = os.environ.get("GITHUB_RUN_ID", "local")
    runtimes = ""
    for pin in pins:
        runtimes += (
            f"\n  runtime dir: {pin.get('runtime_dir', 'runtime')}"
            f"\n  backend: {pin['backend']}"
            f"\n  asset: {pin['filename']}"
            f"\n  sha256: {pin['sha256']}\n"
        )
        if pin.get("cudart_filename"):
            runtimes += (
                f"  cudart asset: {pin['cudart_filename']}"
                f"\n  cudart sha256: {pin['cudart_sha256']}\n"
            )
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
  license: {llama['license']} (full text: LICENSES/llama.cpp-MIT.txt)
{runtimes}"""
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
    parser.add_argument("--llama-archive", action="append", required=True)
    parser.add_argument("--cudart-archive", action="append", default=[])
    parser.add_argument("--licenses", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    with open(args.pins, "rb") as fh:
        pins = tomllib.load(fh)
    if not any(a.get("system") == args.system for a in pins.get("asset", [])):
        raise SystemExit(f"assemble: no [[asset]] for system {args.system}")

    assets_by_filename = {a["filename"]: a for a in pins.get("asset", [])}
    archives: list[tuple[Path, dict]] = []
    for raw in args.llama_archive:
        archive = Path(raw)
        if not archive.is_file():
            raise SystemExit(f"assemble: missing {archive}")
        asset = assets_by_filename.get(archive.name)
        if asset is None:
            raise SystemExit(
                f"assemble: {archive.name} is not an [[asset]] in {args.pins}"
            )
        if asset.get("system") != args.system:
            raise SystemExit(
                f"assemble: {archive.name} belongs to system "
                f"{asset.get('system')}, not {args.system}"
            )
        actual = sha256_file(archive)
        if actual != asset["sha256"]:
            raise SystemExit(
                f"assemble: sha256 mismatch for {archive.name}: "
                f"got {actual}, expected {asset['sha256']}"
            )
        print(f"ok: {archive.name} sha256 {actual}")
        archives.append((archive, asset))

    cudart_by_filename = {
        a["cudart_filename"]: a
        for a in pins.get("asset", [])
        if a.get("cudart_filename")
    }
    cudarts: list[tuple[Path, dict]] = []
    supplied_ids = {asset["platform_id"] for _, asset in archives}
    cudart_owner_ids: set[str] = set()
    for raw in args.cudart_archive:
        archive = Path(raw)
        if not archive.is_file():
            raise SystemExit(f"assemble: missing {archive}")
        owner = cudart_by_filename.get(archive.name)
        if owner is None:
            raise SystemExit(
                f"assemble: {archive.name} is not a pinned cudart archive in {args.pins}"
            )
        if owner.get("system") != args.system:
            raise SystemExit(
                f"assemble: {archive.name} belongs to system "
                f"{owner.get('system')}, not {args.system}"
            )
        if owner["platform_id"] not in supplied_ids:
            raise SystemExit(
                f"assemble: {archive.name} needs its llama.cpp archive "
                f"{owner['filename']} in the same run"
            )
        actual = sha256_file(archive)
        if actual != owner["cudart_sha256"]:
            raise SystemExit(
                f"assemble: sha256 mismatch for {archive.name}: "
                f"got {actual}, expected {owner['cudart_sha256']}"
            )
        print(f"ok: {archive.name} sha256 {actual}")
        cudarts.append((archive, owner))
        cudart_owner_ids.add(owner["platform_id"])

    for _, asset in archives:
        if asset.get("cudart_filename") and asset["platform_id"] not in cudart_owner_ids:
            raise SystemExit(
                f"assemble: {asset['filename']} pins cudart archive "
                f"{asset['cudart_filename']} but it was not supplied"
            )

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
        stage = tmpdir / "stage"
        stage.mkdir()
        shutil.copy2(lucidd, stage / lucidd.name)
        for archive, asset in archives:
            extract_dir = tmpdir / f"llama-{asset['platform_id']}"
            extract_dir.mkdir()
            shutil.unpack_archive(str(archive), str(extract_dir))
            runtime_root = find_runtime_root(extract_dir)
            runtime_dir = asset.get("runtime_dir", "runtime")
            print(
                f"ok: {archive.name} runtime root "
                f"{runtime_root.relative_to(extract_dir)} -> {runtime_dir}/"
            )
            copy_tree(runtime_root, stage / runtime_dir)
        for archive, owner in cudarts:
            extract_dir = tmpdir / f"cudart-{owner['platform_id']}"
            extract_dir.mkdir()
            shutil.unpack_archive(str(archive), str(extract_dir))
            runtime_dir = owner.get("runtime_dir", "runtime")
            cudart_root = find_cudart_root(extract_dir)
            print(
                f"ok: {archive.name} cudart root "
                f"{cudart_root.relative_to(extract_dir) or Path('.')} -> {runtime_dir}/"
            )
            copy_tree(cudart_root, stage / runtime_dir)
        copy_tree(Path(args.licenses), stage / "LICENSES")
        write_source(stage, tag=args.tag, system=args.system,
                     pins=[a for _, a in archives],
                     lucid=pins["lucid"], llama=pins["llama_cpp"])
        make_archive(out, stage)

    if out.name.endswith(".zip"):
        with zipfile.ZipFile(out) as arc:
            names = arc.namelist()
    else:
        with tarfile.open(out) as arc:
            names = arc.getnames()
    required = {"lucidd.exe" if args.system == "windows-x64" else "lucidd",
                "SOURCE.txt", "LICENSES"}
    missing = required - {n.rstrip("/") for n in names}
    if missing:
        raise SystemExit(f"assemble: archive is missing {sorted(missing)}")
    print(f"ok: wrote {out} ({out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
