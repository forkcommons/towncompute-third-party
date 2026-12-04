#!/usr/bin/env python3
"""Print one pinned value from pins.toml.

Usage:
    python -I scripts/pin_field.py pins.toml <system> <field>

<system> is a [[asset]] system (windows-x64, linux-x64, macos-arm64) or the
literal `*` for values that do not belong to one system. <field> is one of:

    filename, sha256, size_bytes, backend, platform_id, system  (asset fields)
    lucid_repo, lucid_commit, llama_repo, llama_build            (globals)

Exits non-zero with a message on an unknown system or field.
"""

from __future__ import annotations

import sys
import tomllib


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    pins_path, system, field = argv[1], argv[2], argv[3]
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

    asset_fields = ("filename", "sha256", "size_bytes", "backend", "platform_id", "system")
    if field not in asset_fields:
        print(f"unknown field: {field}", file=sys.stderr)
        return 2
    if system == "*":
        print("asset fields need a system, not '*'", file=sys.stderr)
        return 2
    for asset in pins.get("asset", []):
        if asset.get("system") == system:
            value = asset.get(field)
            if value is None:
                print(f"asset {system} has no {field}", file=sys.stderr)
                return 1
            print(value)
            return 0
    print(f"no [[asset]] for system {system}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
