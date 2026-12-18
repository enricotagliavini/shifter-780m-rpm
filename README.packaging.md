# shifter-780m RPM packaging

Files needed to build a Fedora 45 RPM for
[`shifter-780m`](https://github.com/busterwood/shifter-780m), a
pure-Vulkan LLM + vision engine for the AMD Radeon 780M (gfx1103).

## Files

| File | Purpose |
|------|---------|
| `shifter-780m.spec` | The RPM spec (build + install instructions). |
| `sources` | SHA-256 of the source tarball (per the RPM packaging guide). |
| `877746fc…tar.gz` | Source tarball for the pinned commit. |
| `shifter-serve` | Entry point that bakes in the engine + shader paths. |
| `shifter-serve-qwen4` | Wrapper for Qwen4-35B-A3B (SHI4). |
| `shifter-serve-qwen4-exl3` | Wrapper for Qwen4-35B-A3B (EXL3). |
| `shifter-serve-qwen36` | Wrapper for Qwen3.6-35B-A3B (SQ4). |
| `shifter-serve-inkling` | Wrapper for Inkling-2-Mini (SHI4 + DSpark). |
| `shifter-780m.service` | systemd service unit. |

## Versioning

shifter-780m has no upstream releases. The source is pinned to a git commit, but
the RPM **version** is a daily YYYYMMDD timestamp (not the commit) — commit SHAs
are not ascending, so a commit-based version would break updates:

```
%global commit 877746fc88382b90bc7e8eadd6ae5de2eccddee9   # full commit
Version: 20261218                                          # YYYYMMDD, today
Release: %autorelease
```

To package a different commit, change `commit` and update the tarball and the
`sources` checksum accordingly. Bump the `Version` date each day; `Release`
auto-increments via `%autorelease`.

The tarball is named after the URL basename, i.e.
`<commit>.tar.gz` (no `shifter-780m-` prefix): `Source0` in the spec is the
GitHub archive URL `…/archive/%{commit}.tar.gz`, and rpmbuild looks for the
local tarball under that exact basename. Download it with the same name the URL
would produce, then paste its SHA-256 into `sources`.

## Build

```sh
# Source-only package (validates %prep / unpacking, no build deps needed):
rpmbuild -bs shifter-780m.spec

# Full build (needs gcc-c++, make, glslc, vulkan-loader-devel):
rpmbuild -ba shifter-780m.spec
```

The spec builds the C++ engine (`make engine`), compiles the GLSL compute
shaders to SPIR-V with `glslc`, and installs:

- `/usr/bin/shifter-engine` — the compiled engine binary
- `/usr/share/shifter-780m/spv/*.spv` — compiled shaders
- `/usr/share/shifter-780m/` — `serve.py`, `compaction.py`, `tools/sqref.py`
- `/usr/bin/shifter-serve*` — entry point + model wrappers
- `/usr/lib64/systemd/system/shifter-780m.service` — service unit

## Usage

```sh
# Generic entry point (all models via --model):
shifter-serve --model models/Qwen3.6-35B-A3B-SQ4.gguf --port 8000

# Model wrappers (set the model + companion files for you):
shifter-serve-qwen4        # Qwen4-35B-A3B SHI4 + engram
shifter-serve-qwen4-exl3   # Qwen4-35B-A3B EXL3 safetensors
shifter-serve-qwen36       # Qwen3.6-35B-A3B SQ4
shifter-serve-inkling      # Inkling-2-Mini + DSpark drafter
```

Each wrapper honours `MODEL_DIR` (where to find checkpoints) and `PORT` (server
port). Models are not shipped (they are multi-GB GGUF checkpoints); place them
under `$MODEL_DIR/models/...` per [`SERVING.md`](https://github.com/busterwood/shifter-780m/blob/master/SERVING.md).
