#!/usr/bin/env python3
"""Compare pins.toml with LUCID's pinned llama.cpp table.

Usage:
    python -I scripts/check_pins.py pins.toml <lucid>/crates/lucidd/src/runtime_manager.rs

The Rust source is parsed textually: every `PinnedLlamaAsset { ... }` block and
the `PINNED_LLAMA_CPP_TAG` constant. The script fails when:

  * pins.toml and LUCID name a different llama.cpp build;
  * a pins entry is missing from LUCID's table or differs in any field;
  * LUCID's table has a platform that pins.toml does not list (asset or
    alternate), so a new LUCID build cannot slip by unnoticed.

Prints one `ok:` line per checked item. Exit code 0 only when all checks pass.
"""

from __future__ import annotations

import re
import sys
import tomllib

TAG_RE = re.compile(r'PINNED_LLAMA_CPP_TAG\s*:\s*&str\s*=\s*"([^"]+)"')
FIELD_RES = {
    "platform_id": re.compile(r'platform_id\s*:\s*"([^"]+)"'),
    "backend": re.compile(r'backend\s*:\s*"([^"]+)"'),
    "filename": re.compile(r'filename\s*:\s*"([^"]+)"'),
    "sha256": re.compile(r'sha256\s*:\s*"([0-9a-fA-F]{64})"'),
    "size_bytes": re.compile(r"size_bytes\s*:\s*([0-9][0-9_]*)"),
}


def parse_rust(path: str) -> tuple[str, dict[str, dict[str, object]]]:
    text = open(path, encoding="utf-8").read()
    tag_match = TAG_RE.search(text)
    if not tag_match:
        raise SystemExit(f"check-pins: no PINNED_LLAMA_CPP_TAG in {path}")
    tag = tag_match.group(1)

    assets: dict[str, dict[str, object]] = {}
    for block in text.split("PinnedLlamaAsset {")[1:]:
        body = block.split("}", 1)[0]
        rec: dict[str, object] = {}
        for key, regex in FIELD_RES.items():
            match = regex.search(body)
            if not match:
                break
            value = match.group(1)
            rec[key] = int(value.replace("_", "")) if key == "size_bytes" else value.lower()
        else:
            assets[str(rec["platform_id"])] = rec
    if not assets:
        raise SystemExit(f"check-pins: no PinnedLlamaAsset entries in {path}")
    return tag, assets


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    pins_path, rust_path = argv[1], argv[2]
    with open(pins_path, "rb") as fh:
        pins = tomllib.load(fh)

    tag, rust_assets = parse_rust(rust_path)
    failures: list[str] = []

    def ok(msg: str) -> None:
        print(f"ok: {msg}")

    pin_build = pins["llama_cpp"]["build"]
    if pin_build == tag:
        ok(f"llama.cpp build {pin_build} matches LUCID's PINNED_LLAMA_CPP_TAG")
    else:
        failures.append(f"build: pins.toml={pin_build} LUCID={tag}")

    stated: dict[str, dict[str, object]] = {}
    for kind in ("asset", "alternate"):
        for entry in pins.get(kind, []):
            pid = str(entry["platform_id"])
            if pid in stated:
                failures.append(f"{pid}: listed twice in pins.toml")
            stated[pid] = entry
            label = f"{pid} ({kind})"
            rust_rec = rust_assets.get(pid)
            if rust_rec is None:
                failures.append(f"{label}: not in LUCID's table")
                continue
            mismatched = [
                f"{key}: pins.toml={entry.get(key)!r} LUCID={rust_rec.get(key)!r}"
                for key in ("backend", "filename", "sha256", "size_bytes")
                if entry.get(key) != rust_rec.get(key)
            ]
            if mismatched:
                failures.extend(f"{label}: {m}" for m in mismatched)
            else:
                ok(f"{label}: filename, backend, sha256 and size match LUCID")

    for pid in sorted(set(rust_assets) - set(stated)):
        failures.append(f"{pid}: in LUCID's table but not in pins.toml")

    if failures:
        print("check-pins: FAILED", file=sys.stderr)
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return 1
    print(f"check-pins: all {len(stated)} llama.cpp entries match LUCID at the given runtime_manager.rs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
