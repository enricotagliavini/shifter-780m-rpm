# AGENTS.md

Context for AI coding agents working in this repository.

## What this directory is

Packaging for [`shifter-780m`](https://github.com/busterwood/shifter-780m) as a
**Fedora RPM**. `shifter-780m` is a third-party project (a pure-Vulkan LLM +
vision engine for the AMD Radeon 780M) that has **no upstream releases**, so
each RPM version here is pinned to a single git commit and built from source.

This repo contains **the packaging**, not the upstream source tree. The upstream
code is fetched (from a pinned commit) and built by rpmbuild. The one exception
is `serve.py`: a modified version is vendored here to add the OpenAI Responses
API (see Files below).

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
| `shifter-serve` | Entry point that bakes in the installed engine path. The shader path is **not** baked in here: serve.py has no `--spv` option; `/usr/bin/shifter-engine` is a generated wrapper that injects it (see Build below). |
| `llama-server2shifter-780m` | Compatibility wrapper: translates llama-server CLI options to serve.py equivalents, ignores the rest, execs `shifter-serve` (or `$SHIFTER_SERVE`). Installed as `/usr/bin/llama-server2shifter-780m` (`Source2`). |
| `shifter-780m-serve.py` | `Source3`: our replacement for the upstream `serve.py`. Adds the OpenAI Responses API (`/v1/responses`) and keeps the llama.cpp-compatible `GET /slots` endpoint. Installed as `/usr/share/shifter-780m/serve.py`. The tarball's original `serve.py` is also installed, as `/usr/share/shifter-780m/serve-comp.py`, as a fallback (vanilla upstream: no Responses API, no `GET /slots`). Temporary until upstream reworks the serving package (PR #36). |
| `tests/test_responses_api.py` | Self-contained functional tests for the Responses API in `shifter-780m-serve.py`. Stubs the non-vendored upstream modules (`sqref`, `compaction`) and inlines the upstream test harness, so it runs straight from the repo with no build deps (see "Tests" below). **Not** packaged and **not** wired into the RPM `%check`. |
| `shifter-780m-Makefile-LDFLAGS.patch` | `Patch0`: declares `LDFLAGS ?=` and honors `$(LDFLAGS)` in the engine link recipe (the upstream Makefile ignores linker flags). Applied by `%autosetup` in `%prep`. |
| `README.md` | Repo overview: what this repo is, upstream acknowledgment, build instructions, and the licensing note. |
| `LICENSE` | Full text of the GNU GPL v3 (the standard filename GitHub auto-detects). Covers **this repo's own work** (spec, wrappers, docs); the packaged upstream software stays Apache-2.0, which is what the spec's `License:` tag declares. The upstream patches are modifications of upstream code, so they follow the upstream license (Apache-2.0), not the repo GPL — see the Licensing section of `README.md`. |

> Note: this repo follows the **fedpkg** layout — the repo folder itself is the
> source directory. There is no `~/rpmbuild/SOURCES` and nothing should be
> copied there: every `SourceN` / `PatchN` (the tarball, `shifter-serve`,
> `llama-server2shifter-780m`, `shifter-780m-serve.py`, the patches) is resolved
> from this
> folder, either by `fedpkg` directly or by plain `rpmbuild` with `_sourcedir`
> pointed here (see "Build").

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

### Tarball naming (`#local` suffix on Source0)

`Source0` is a URL with a `#local` suffix (the part after `#` is the filename
rpmbuild saves the download as):

`https://github.com/busterwood/shifter-780m/archive/%{commit}.tar.gz#/%{name}-%{version}.tar.gz`

So the tarball lands as `shifter-780m-<YYYYMMDD>.tar.gz` (e.g.
`shifter-780m-20261218.tar.gz`) — version-stable instead of the commit-derived
`%{commit}.tar.gz`. Record that name + its SHA-256 in `sources`:

`shifter-780m-20261218.tar.gz   sha256:<checksum>`

`%autosetup -p1 -n shifter-780m-%{commit}` renames the unwrapped dir explicitly, so it
does not depend on this local name.

## Build

The repo folder is the source directory (fedpkg layout — see the note under
"Files"); `fedpkg` sets `_sourcedir` itself, plain `rpmbuild` needs it passed.
**Before running anything below, the mandatory `rpmlint` gate applies (see
Conventions):**

```sh
# Source-only package (validates %prep / unpacking; no build deps needed):
fedpkg srpm
# ... or plain rpmbuild with the repo as the source directory:
rpmbuild -bs --define "_sourcedir $PWD" shifter-780m.spec

# Full build (needs gcc-c++, make, glslc, vulkan-loader-devel):
fedpkg local
# ... or: rpmbuild -ba --define "_sourcedir $PWD" shifter-780m.spec
```

The spec builds the C++ engine (`make engine`), compiles the GLSL compute
shaders to SPIR-V with `glslc`, and installs:

- `/usr/bin/shifter-engine` — wrapper that execs the engine with the packaged shader directory injected (`--spv`)
- `/usr/libexec/shifter-780m/shifter-engine` — the compiled engine binary
- `/usr/share/shifter-780m/spv/*.spv` — compiled shaders
- `/usr/share/shifter-780m/` — `serve.py` (our replacement, `Source3`), `serve-comp.py` (the tarball's original, kept as a fallback), `compaction.py`, `tools/sqref.py`
- `/usr/bin/shifter-serve` — generic entry point (all models via `--model`)
- `/usr/bin/llama-server2shifter-780m` — llama-server compatibility wrapper

`/usr/bin/shifter-engine` is a generated wrapper, not the binary: the engine
resolves its shaders from `<directory of the binary>/spv` unless `--spv DIR`
is passed (`src/main.cpp`), serve.py has no `--spv` option and never forwards
one to the engine, and this package splits the binary (`/usr/bin`) from the
shaders (`/usr/share/shifter-780m/spv`). The wrapper execs the real binary
with `--spv` appended to the incoming arguments — `exec` keeps PIDs and
signals identical to the bare binary, which matters because serve.py manages
the engine worker by PID — and because the engine's parser lets the last
occurrence of a flag win, the appended `--spv` takes precedence over any
caller-supplied one.

The `sources` file is **not** packaged into the SRPM (it is a fedpkg/mock
companion, not a `%Source`).

## Build dependencies

- `gcc-c++`, `make` — compile the C++ engine
- `glslc` — GLSL→SPIR-V compiler (shaderc); compiles the `.comp` shaders
- `vulkan-loader-devel` — `vulkan/vulkan.h` headers + `libvulkan` (linked with `-lvulkan`)

Runtime deps (`python3dist(numpy|tokenizers|jinja2|pillow)`; `tokenizers < 1`
per upstream).

## Tests

`tests/test_responses_api.py` is a self-contained functional test suite for the
Responses API added in `shifter-780m-serve.py` (24 tests, stdlib `unittest`
only — no build deps, no GPU). Because this repo is packaging-only, the test
does **not** import upstream's `serve` module or its `tests/test_serve_recovery.py`
harness; instead it stubs the non-vendored upstream modules (`sqref`,
`compaction`) in `sys.modules`, loads `shifter-780m-serve.py` as `serve`, and
inlines the `stream_model` / `ok_run` harness. Run it from the repo root:

```sh
python3 -m unittest tests.test_responses_api -v
```

The tests are **not** packaged into the RPM and are deliberately **not** wired
into `%check` (see the `no-%check-section` note under Conventions). They exist
to guard the vendored `serve.py` while it is a temporary replacement; re-run
them whenever you rebase `shifter-780m-serve.py` onto a new upstream commit.

## Usage (after install)

```sh
# Generic entry point (all models via --model):
shifter-serve --model models/Qwen3.6-35B-A3B-SQ4.gguf --port 8000
```

`shifter-serve` has no environment overrides (`MODEL_DIR`/`PORT` are not
honoured) — pass `--model PATH` and `--port N` explicitly. Models are
multi-GB GGUF checkpoints and are **not shipped** — place them anywhere and
point `--model` at them.

## Conventions

- **Edit the spec, not the entry-point script**, unless adding a model wrapper.
- When bumping the commit, keep `commit` + tarball + `sources` checksum in sync.
- **`shifter-780m-serve.py` is a temporary replacement for the upstream `serve.py`** (OpenAI Responses API + `GET /slots`), kept here because upstream is reworking the serving package ([PR #36](https://github.com/busterwood/shifter-780m/pull/36)). It is based on the upstream `serve.py` at the pinned commit: when bumping `commit`, diff the new upstream `serve.py` against ours and rebase if it changed. When PR #36 lands, drop this replacement and package the upstream serving module instead.
- **`rpmlint` is a mandatory gate — run it before any verification.** Run
  `rpmlint shifter-780m.spec` (`dnf install rpmlint` if missing) before
  attempting any verification step, **including SRPM generation**
  (`rpmbuild -bs`, `fedpkg srpm`). Fix every error; review every warning and
  only proceed once each is understood.
  - Accepted warning: `no-%check-section` — intentional, do not "fix" by
    running upstream's test suite in `%check`. The package ships upstream
    code; its tests are upstream's due diligence. The code we own is the spec
    and the vendored `shifter-780m-serve.py`: the spec is verified via
    `rpmlint` and `rpmbuild -bp` / `-bs`, and the vendored `serve.py` via
    `tests/test_responses_api.py`, which runs separately from the repo (see
    "Tests") — deliberately not inside `%check`.
- After rpmlint passes, verify with `rpmbuild -bs --define "_sourcedir $PWD"` (fast, no deps) before a full build; `fedpkg srpm` / `fedpkg local` set the source directory automatically. Never copy sources into `~/rpmbuild/SOURCES` — the repo folder is the source directory.
- **Expected warning under plain `rpmbuild`:** `%source_date_epoch_from_changelog is set, but %changelog has no entries`. The changelog is populated by `%autochangelog`, which is wired up by fedpkg; the real build path (`fedpkg srpm` / `fedpkg local`) emits no warning. Nothing to fix in the spec.
- **Escape macros in comments with `%%`.** rpmbuild expands macros even in `#`
  comments, so `%autorelease`, `%autochangelog`, `%{...}`, etc. must be written
  as `%%autorelease`, `%%autochangelog`, `%%{...}` to keep them literal.
- **Use RPM macros for paths in the spec** — `%{_bindir}`, `%{_datadir}`,
  `%{buildroot}%{_bindir}/...` — never literal `/usr/bin` or `/usr/share`
  (Fedora Packaging Guidelines).
- Follow two guides: the **Fedora RPM Packaging Guidelines** —
  https://docs.fedoraproject.org/en-US/packaging-guidelines/ — and the general
  **RPM Packaging Guide** — https://rpm-packaging-guide.github.io/. In case of
  conflict, the Fedora guidelines take precedence.
