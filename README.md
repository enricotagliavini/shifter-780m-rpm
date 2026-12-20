# shifter-780m — Fedora RPM packaging

This repository contains the **Fedora RPM packaging** for
[shifter-780m](https://github.com/busterwood/shifter-780m), a pure-Vulkan large
language model and vision engine for the AMD Radeon 780M (gfx1103 / Zen 4).
shifter-780m runs GGUF checkpoints and an OpenAI-compatible HTTP server using
only Vulkan compute shaders — no ROCm, HIP, or CUDA.

This repo holds **the packaging**: the spec file, entry-point wrappers,
patches, and a modified `serve.py`. The upstream source is otherwise not
vendored here; it is fetched from a pinned upstream git commit and built by
rpmbuild. The one exception is `serve.py`: this repo replaces the upstream
script with a version that adds the OpenAI Responses API (see *Modified
`serve.py`* below). See [`shifter-780m.spec`](shifter-780m.spec) for the build
recipe and [`AGENTS.md`](AGENTS.md) for packaging conventions.

## Acknowledgments

A very big thank you to [busterwood](https://github.com/busterwood) for
creating and maintaining
[shifter-780m](https://github.com/busterwood/shifter-780m). All credit for the
engine, the server, and the shaders belongs to the upstream project — this
repository merely makes it installable as a Fedora package.

## Building

The recommended way to build the RPM is `fedpkg mockbuild`, which builds in a
clean mock chroot:

```sh
fedpkg --release f45 mockbuild
```

`fedpkg localbuild` can also be used, if you prefer building directly on your
system. Build dependencies (`gcc-c++`, `make`, `glslc`,
`vulkan-loader-devel`) are pulled in automatically by mock.

## Modified `serve.py`

Upstream's `serve.py` exposes the OpenAI Chat Completions API
(`/v1/chat/completions`) and the Completions API (`/v1/completions`), but not
the newer **Responses API** (`/v1/responses`). This repository ships a
modified `serve.py` — `shifter-780m-serve.py` in the source tree, installed as
`/usr/share/shifter-780m/serve.py` — that replaces the upstream script and adds
Responses API support, along with a llama.cpp-compatible `GET /slots` endpoint
that upstream lacks. The unmodified upstream script is kept as a fallback: it
is installed alongside, as `/usr/share/shifter-780m/serve-comp.py` (vanilla
upstream — no Responses API, no `GET /slots`), in case the replacement
misbehaves.

This is a **temporary measure**. Upstream is reworking the Python serving
package into a `shifter_serve/` module
([PR #36](https://github.com/busterwood/shifter-780m/pull/36)), which will
change this code substantially. Until that lands, carrying the change as a
patch or sending it upstream would be wasted effort, so it is maintained here
as a drop-in replacement instead. Nothing else about the package changes: the
script is installed exactly where the upstream one would be.

The Responses API implementation is covered by a self-contained test suite in
[`tests/test_responses_api.py`](tests/test_responses_api.py) (24 tests, stdlib
`unittest` only — no build deps, no GPU). It runs straight from the repo with
`python3 -m unittest tests.test_responses_api`. The tests are not packaged into
the RPM.

## llama-server compatibility layer

This package installs `llama-server2shifter-780m`, a drop-in replacement for
`llama-server` that starts the shifter-780m OpenAI-compatible server instead.
It lets AI servers that only speak the llama.cpp / `llama-server` CLI use
shifter-780m as a backend without any code changes.

The wrapper translates the `llama-server` options that have a `serve.py`
equivalent (`-m/--model`, `--host`, `--port`, `-c/--ctx-size` → `--capacity`,
`-mm/--mmproj`, `--ple/--shard` → `--engram`, `-a/--alias` → `--name`,
draft-model options, …) and silently ignores everything else, so stray values
never leak through. Native `serve.py` options can be passed through verbatim
after a bare `--`. Run `llama-server2shifter-780m --help` for the full list.

**Limitations:** not every `llama-server` option maps. shifter-780m serves one
request at a time (`--parallel` has no equivalent), loads local GGUF
checkpoints only (`-hf`/`--hf-repo` is ignored), and sampling options belong
in the per-request API body, not the server command line.

### Example: Lemonade

The [Lemonade AI server](https://lemonade-server.ai/) has no shifter-780m
backend, but with the compatibility layer it can run shifter-780m models
through its llama.cpp backend. The trick is to point one of the otherwise
unused backend binaries at the wrapper — here the CPU slot — and then load
models with `--llamacpp cpu`:

```sh
lemonade config | grep llama | grep bin
  llamacpp.cpu_bin                          /usr/bin/llama-server2shifter-780m
  llamacpp.cuda_bin                         builtin
  llamacpp.rocm_bin                         /usr/bin/llama-server
  llamacpp.vulkan_bin                       /usr/local/bin/llama-server-vulkan
```

```sh
lemonade load user.shifter-Qwen4-35B-A3B-exl3 --llamacpp-args='--ple /var/cache/lemonade/shifter-models/chrisjaustin_Qwen4-35B-A3B-SHI4-GGUF/Qwen4-35B-A3B-engram-Q8_0.gguf' --ctx-size 120000 --llamacpp cpu --save-options
```

## Licensing

This repository contains works under more than one license. The terms below
apply:

- **Upstream software** ([shifter-780m](https://github.com/busterwood/shifter-780m)
  and its dependencies) remains governed exclusively by its original license
  (Apache License 2.0 for shifter-780m). Nothing in this repository alters,
  relicenses, or supersedes any third-party license; all rights in the
  upstream code remain with its authors.

- **The `LICENSE` file in this repository** (GNU General Public License,
  version 3) applies **only to the original work authored for this
  repository** — the spec file, the entry-point and compatibility wrappers,
  and the accompanying documentation. It does not apply to any third-party
  software fetched, built, or referenced by the packaging.

- **Derivative works of upstream software** — the
  `shifter-780m-Makefile-LDFLAGS.patch` patch and our modified
  `shifter-780m-serve.py` (a replacement for the upstream `serve.py`) — are
  modifications of the upstream codebase, not independent works. They therefore
  follow the license of the software they modify (Apache License 2.0), and are
  distributed on that basis.

This notice is provided for clarity and convenience and does not modify any
license terms. In case of doubt, the terms of the applicable original license
govern.