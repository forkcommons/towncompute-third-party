#!/usr/bin/env python3
"""Print one pinned value from pins.toml.

Usage:
    python -I scripts/pin_field.py pins.toml <system> <field> [<backend>]

<system> is a [[asset]] system (windows-x64, linux-x64, macos-arm64) or the
literal `*` for values that do not belong to one system. <field> is one of:

    filename, sha256, size_bytes, backend, platform_id, runtime_dir, system,
    cudart_filename, cudart_sha256, cudart_size_bytes          (asset fields)
    lucid_repo, lucid_commit, llama_repo, llama_build        (globals)
    backends                       (one backend per [[asset]] for the system)

<backend> is optional. When a system has more than one asset (linux-x64 and
windows-x64 ship more than one), it selects the asset whose `backend` matches;
without it the first matching asset is printed. `backends` prints every
backend for the system, one per line, for the workflow's download loop.

Exits non-zero with a message on an unknown system, backend or field.
"""

from __future__ import annotations

import sys

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore[no-redef]


def main(argv: list[str]) -> int:
    # Write LF only on every platform: the workflow captures this output with
    # bash command substitution on Windows, where a trailing CR would corrupt
    # the value (e.g. "vulkan\r" matches no backend).
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(newline="\n")
    if len(argv) not in (4, 5):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    pins_path, system, field = argv[1], argv[2], argv[3]
    backend = argv[4] if len(argv) == 5 else None
    with open(pins_path, "rb") as fh:
        pins = tomllib.load(fh)

    globals_map = {
        "lucid_repo": pins["lucid"]["repo"],
        "lucid_commit": pins["lucid"]["commit"],
        "llama_repo": pins["llama_cpp"]["repo"],
        "llama_build": pins["llama_cpp"]["build"],
    }
    if field in globals_map:
        print(globals_map[field])
        return 0

    asset_fields = (
        "filename", "sha256", "size_bytes", "backend", "platform_id",
        "runtime_dir", "system",
        "cudart_filename", "cudart_sha256", "cudart_size_bytes",
    )
    if field != "backends" and field not in asset_fields:
        print(f"unknown field: {field}", file=sys.stderr)
        return 2
    if system == "*":
        print("asset fields need a system, not '*'", file=sys.stderr)
        return 2
    if field == "backends":
        backends = [
            asset["backend"]
            for asset in pins.get("asset", [])
            if asset.get("system") == system
        ]
        if not backends:
            print(f"no [[asset]] for system {system}", file=sys.stderr)
            return 1
        print("\n".join(backends))
        return 0
    for asset in pins.get("asset", []):
        if asset.get("system") != system:
            continue
        if backend is not None and asset.get("backend") != backend:
            continue
        value = asset.get(field)
        if value is None:
            print(f"asset {system} has no {field}", file=sys.stderr)
            return 1
        print(value)
        return 0
    suffix = f" (backend {backend})" if backend is not None else ""
    print(f"no [[asset]] for system {system}{suffix}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
