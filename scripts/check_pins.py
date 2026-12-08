#!/usr/bin/env python3
"""Compare pins.toml with LUCID's pinned llama.cpp table.

Usage:
    python -I scripts/check_pins.py pins.toml <lucid>/crates/lucidd/src/runtime_manager.rs

The Rust source is parsed textually: every top-level `PinnedLlamaAsset { ... }`
block (matched with balanced braces), any nested `PinnedAuxArchive { ... }`
companion block (`cudart`), and the `PINNED_LLAMA_CPP_TAG` constant. The script
fails when:

  * pins.toml and LUCID name a different llama.cpp build;
  * a pins entry is missing from LUCID's table or differs in any field;
  * a pins entry's cudart fields (cudart_filename, cudart_sha256,
    cudart_size_bytes) differ from LUCID's nested aux block, or one side has a
    cudart archive and the other does not;
  * LUCID's table has a platform that pins.toml does not list (asset or
    alternate), so a new LUCID build cannot slip by unnoticed.

Main and companion hashes are parsed from separate slices of the block, so a
cudart sha256/size can never be mistaken for the llama.cpp archive's.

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
AUX_FIELD_RES = {
    "filename": re.compile(r'filename\s*:\s*"([^"]+)"'),
    "sha256": re.compile(r'sha256\s*:\s*"([0-9a-fA-F]{64})"'),
    "size_bytes": re.compile(r"size_bytes\s*:\s*([0-9][0-9_]*)"),
}
CUDART_MARK = "cudart: Some(PinnedAuxArchive {"


def iter_asset_bodies(text: str):
    """Yield the body of each top-level `PinnedLlamaAsset { ... }` block."""
    marker = "PinnedLlamaAsset {"
    idx = 0
    while True:
        start = text.find(marker, idx)
        if start < 0:
            return
        body_start = start + len(marker)
        depth = 1
        i = body_start
        while i < len(text) and depth:
            char = text[i]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            i += 1
        yield text[body_start:i - 1]
        idx = i


def parse_fields(body: str, regexes: dict[str, re.Pattern]) -> dict[str, object] | None:
    rec: dict[str, object] = {}
    for key, regex in regexes.items():
        match = regex.search(body)
        if not match:
            return None
        value = match.group(1)
        rec[key] = int(value.replace("_", "")) if key == "size_bytes" else value.lower()
    return rec


def parse_rust(path: str) -> tuple[str, dict[str, dict[str, object]]]:
    text = open(path, encoding="utf-8").read()
    tag_match = TAG_RE.search(text)
    if not tag_match:
        raise SystemExit(f"check-pins: no PINNED_LLAMA_CPP_TAG in {path}")
    tag = tag_match.group(1)

    assets: dict[str, dict[str, object]] = {}
    for body in iter_asset_bodies(text):
        aux_at = body.find(CUDART_MARK)
        main_body = body if aux_at < 0 else body[:aux_at]
        rec = parse_fields(main_body, FIELD_RES)
        if rec is None:
            # The `pub struct PinnedLlamaAsset {` definition, not a table entry.
            continue
        if aux_at < 0:
            rec["cudart"] = None
        else:
            aux_body = body[aux_at + len(CUDART_MARK):]
            aux = parse_fields(aux_body, AUX_FIELD_RES)
            if aux is None:
                raise SystemExit(
                    f"check-pins: incomplete cudart block for {rec['platform_id']} in {path}"
                )
            rec["cudart"] = aux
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
                continue

            pin_aux = {
                "filename": entry.get("cudart_filename"),
                "sha256": entry.get("cudart_sha256"),
                "size_bytes": entry.get("cudart_size_bytes"),
            }
            pin_has_aux = any(v is not None for v in pin_aux.values())
            rust_aux = rust_rec.get("cudart")
            if pin_has_aux and rust_aux is None:
                failures.append(f"{label}: cudart block in pins.toml but not in LUCID")
            elif rust_aux is not None and not pin_has_aux:
                failures.append(f"{label}: cudart block in LUCID but not in pins.toml")
            elif rust_aux is not None:
                aux_mismatched = [
                    f"cudart_{key}: pins.toml={pin_aux[key]!r} LUCID={rust_aux.get(key)!r}"
                    for key in ("filename", "sha256", "size_bytes")
                    if pin_aux[key] != rust_aux.get(key)
                ]
                if aux_mismatched:
                    failures.extend(f"{label}: {m}" for m in aux_mismatched)
                else:
                    ok(f"{label}: filename, backend, sha256 and size match LUCID "
                       f"(cudart included)")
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
