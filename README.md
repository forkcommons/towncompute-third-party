# towncompute-third-party

Pinned third-party parts shipped by the TownCompute installers (Windows, Linux,
macOS): the LUCID inference daemon (`lucidd`) and the llama.cpp runtime LUCID
expects.

Every installer downloads the same release archive for its system and checks its
SHA-256, so all three ship the same LUCID commit and the same llama.cpp build.
The one source of truth is [`pins.toml`](pins.toml).

## What is pinned

| Part | Pin | License |
| --- | --- | --- |
| LUCID (`lucidd`) | [`scottconverse/phase`](https://github.com/scottconverse/phase) commit `c8d18cd` (upstream `v0.3.10` plus the Fork Commons fixes) | AGPL-3.0-or-later |
| llama.cpp runtime | [`ggml-org/llama.cpp`](https://github.com/ggml-org/llama.cpp) release `b13526` | MIT |

The exact source URLs and commits for each archive are in its `SOURCE.txt`;
the license texts are in its `LICENSES/` folder. LUCID library crates are
Apache-2.0; the `lucidd` binary is AGPL-3.0-or-later.

The llama.cpp asset and SHA-256 for each system are copied from LUCID's own
table in `crates/lucidd/src/runtime_manager.rs` at the pinned commit. Do not
choose a different llama.cpp build: LUCID refuses an unpinned runtime and
checks the binary hashes for split-model (`ggml-rpc-server`) work.

| Archive system | llama.cpp asset(s) | Backend |
| --- | --- | --- |
| `windows-x64` | `llama-b13526-bin-win-vulkan-x64.zip` + `llama-b13526-bin-win-cuda-13.5-x64.zip` (+ `cudart-llama-bin-win-cuda-13.5-x64.zip`) | Vulkan and CUDA, both shipped |
| `linux-x64` | `llama-b13526-bin-ubuntu-x64.tar.gz` + `llama-b13526-bin-ubuntu-vulkan-x64.tar.gz` | CPU and Vulkan, both shipped |
| `macos-arm64` | `llama-b13526-bin-macos-arm64.tar.gz` | Metal |

On Windows the archive holds `runtime/` (the Vulkan build) and `runtime-cuda/`
(the CUDA 13.5 build plus the `cudart` DLLs extracted beside it). The installer
picks one: CUDA on an NVIDIA GPU with the CUDA runtime, Vulkan otherwise.

Linux ships both builds because a host's backend is only known at install
time. The TownCompute installer picks Vulkan when a Vulkan-capable GPU device
is present and CPU otherwise, and points LUCID at the chosen `llama-server`.
One archive (rather than a separate `linux-x64-vulkan` archive) keeps the
downloader, the SHA-256 check and `deploy/third-party.lock` at one entry per
system; the two llama.cpp tarballs add about 60 MB compressed.

`pins.toml` also lists the flavors LUCID knows but the installers do not ship
yet: Linux CUDA and Linux aarch64 CPU.

## Archive layout

Each `towncompute-deps-<tag>-<system>.(zip|tar.gz)` contains:

```
lucidd(.exe)        the LUCID daemon
runtime/            llama-server and its shared libraries (Windows Vulkan, macOS)
runtime-cuda/       llama.cpp CUDA 13.5 build plus cudart DLLs (Windows)
runtime-cpu/        llama.cpp CPU build (Linux)
runtime-vulkan/     llama.cpp Vulkan build (Linux)
LICENSES/           AGPL-3.0-or-later.txt, llama.cpp-MIT.txt
SOURCE.txt          exact source URLs, commits and checksums
```

The folder each llama.cpp archive is copied to is the pin's `runtime_dir`;
it defaults to `runtime` when omitted.

## Making a new release

1. Update `pins.toml`: the LUCID commit and, if llama.cpp changed, every asset
   (name, backend, size, SHA-256) copied from LUCID's `runtime_manager.rs`.
2. Add or update the license texts in `licenses/`.
3. Check that `pins.toml` still matches LUCID's table:
   ```sh
   python -I scripts/check_pins.py pins.toml <lucid-checkout>/crates/lucidd/src/runtime_manager.rs
   ```
4. Commit, then tag `deps-<lucid commit>-llama-<build>` (for the current pins:
   `deps-c8d18cd-llama-b13526`) and push the tag. When the pins stay the same
   and only the build changes, add `-2`, `-3` and so on: a published tag never
   moves.
5. `.github/workflows/build.yml` builds `lucidd` on each runner, verifies the
   `rev-parse HEAD` equals the pinned commit, downloads the pinned llama.cpp
   archive(s) for the system (both on Linux), verifies each SHA-256, assembles
   the three archives and publishes
   them with one `SHA256SUMS` as a GitHub Release.
6. In TownCompute, update `deploy/third-party.lock` with the new tag, archive
   names and SHA-256 values from `SHA256SUMS`.

The workflow also runs by hand (`workflow_dispatch`) with a tag input; a manual
run builds the archives as artifacts but only a pushed `deps-*` tag publishes
the release.

## Checks

- `scripts/check_pins.py` — `pins.toml` equals LUCID's pinned llama.cpp table.
- `scripts/assemble.py` — verifies each downloaded archive's SHA-256 before it
  builds a release archive.
- The Linux job builds on Ubuntu 22.04 and fails when a program in the archive
  needs a newer system library than Debian 12 has.
- The workflow fails on any checksum mismatch, checkout mismatch, or missing
  `lucidd`/`llama-server`.

## License

The scripts and configuration in this repository are provided under
AGPL-3.0-or-later. The archives it publishes contain third-party programs under
their own licenses: LUCID under AGPL-3.0-or-later and llama.cpp under MIT.
