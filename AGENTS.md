# AGENTS.md

Context for AI coding agents working in this repository.

## What this directory is

Packaging for [`shifter-780m`](https://github.com/busterwood/shifter-780m) as a
**Fedora RPM**. `shifter-780m` is a third-party project (a pure-Vulkan LLM +
vision engine for the AMD Radeon 780M) that has **no upstream releases**, so
each RPM version here is pinned to a single git commit and built from source.

This repo contains **only the packaging**, not the upstream source. The upstream
code is fetched (from a pinned commit) and built by rpmbuild.

## Project overview (upstream, for context)

`shifter-780m` runs GGUF checkpoints and an OpenAI-compatible HTTP server on the
AMD Radeon 780M (gfx1103 / Zen 4) using **Vulkan compute shaders** — no ROCm,
HIP, or CUDA. Matrix math and attention run on the GPU as shaders compiled from
GLSL. That is why the build needs `glslc` (GLSL→SPIR-V) and `vulkan-loader-devel`.

## Files

| File | Purpose |
|------|---------|
| `shifter-780m.spec` | The RPM spec: build + install instructions. The one file to edit. |
| `sources` | SHA-256 of the source tarball (fedpkg/mock companion file). |
| `877746fc…tar.gz` | Source tarball for the pinned commit (see "Versioning" below). |
| `shifter-serve` | Entry point that bakes in the installed engine + shader paths. |
| `shifter-serve-qwen4` | Wrapper for Qwen4-35B-A3B (SHI4 + engram). |
| `shifter-serve-qwen4-exl3` | Wrapper for Qwen4-35B-A3B (EXL3 safetensors). |
| `shifter-serve-qwen36` | Wrapper for Qwen3.6-35B-A3B (SQ4). |
| `shifter-serve-inkling` | Wrapper for Inkling-2-Mini (SHI4 + DSpark drafter). |
| `shifter-780m.service` | systemd service unit. |
| `README.packaging.md` | Short index that links to this file (the single source of truth) for the full guide. |

> Note: the wrapper scripts and tarball are shown at the repo root here; keep
> them co-located with the spec when building. rpmbuild finds `Source1..6`
> (the wrappers + service) next to the spec, and the tarball next to the spec
> too.

## Versioning (pinning a commit)

The source is pinned to a git commit, but the RPM **version** is a daily date:

```
%global commit 877746fc88382b90bc7e8eadd6ae5de2eccddee9   # full commit
Version: 20261218                                          # YYYYMMDD, today
Release: %autorelease
```

- Change `commit` to package a different upstream commit (this drives Source0
  and the unpack directory).
- **The version is a daily YYYYMMDD timestamp**, so it only ever increases and
  updates never break — commit SHAs are not ascending, so a commit-based
  version would.
- Bump `commit` to change the source; bump the `Version` date each day. `Release`
  auto-increments via `%autorelease`.
- When changing the commit: update `commit`, drop in the new tarball, and paste
  its SHA-256 into `sources`.

### Tarball naming (important gotcha)

`Source0` is a URL:
`https://github.com/busterwood/shifter-780m/archive/%{commit}.tar.gz`.
**rpmbuild derives the local tarball name from the URL basename**, i.e.
`%{commit}.tar.gz` (no `shifter-780m-` prefix). So the tarball must be named
exactly that. Download it with the same name the URL produces, then record its
SHA-256 in `sources`.

## Build

```sh
# Source-only package (validates %prep / unpacking; no build deps needed):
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

The `sources` file is **not** packaged into the SRPM (it is a fedpkg/mock
companion, not a `%Source`).

## Build dependencies

- `gcc-c++`, `make` — compile the C++ engine
- `glslc` — GLSL→SPIR-V compiler (shaderc); compiles the `.comp` shaders
- `vulkan-loader-devel` — `vulkan/vulkan.h` headers + `libvulkan` (linked with `-lvulkan`)

Runtime deps (`python3dist(numpy|tokenizers|jinja2|pillow)`; `tokenizers < 1`
per upstream).

## Usage (after install)

```sh
# Generic entry point (all models via --model):
shifter-serve --model models/Qwen3.6-35B-A3B-SQ4.gguf --port 8000

# Model wrappers (set the model + companion files for you):
shifter-serve-qwen4        # Qwen4-35B-A3B SHI4 + engram
shifter-serve-qwen4-exl3   # Qwen4-35B-A3B EXL3 safetensors
shifter-serve-qwen36       # Qwen3.6-35B-A3B SQ4
shifter-serve-inkling      # Inkling-2-Mini + DSpark drafter
```

Each wrapper honours `MODEL_DIR` (where to find checkpoints) and `PORT`. Models
are multi-GB GGUF checkpoints and are **not shipped** — place them under
`$MODEL_DIR/models/...`.

## Conventions

- **Edit the spec, not the wrappers**, unless adding a new model wrapper.
- When bumping the commit, keep `commit` + tarball + `sources` checksum in sync.
- Verify with `rpmbuild -bs` (fast, no deps) before a full `rpmbuild -ba`.
- Keep `README.packaging.md` in sync with the spec.
- **Escape macros in comments with `%%`.** rpmbuild expands macros even in `#`
  comments, so `%autorelease`, `%autochangelog`, `%{...}`, etc. must be written
  as `%%autorelease`, `%%autochangelog`, `%%{...}` to keep them literal.
- Follow the **Fedora RPM Packaging guide**: https://rpm-packaging-guide.github.io/
