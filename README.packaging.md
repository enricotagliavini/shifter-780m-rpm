# shifter-780m RPM packaging

Files for building a Fedora 45 RPM of
[`shifter-780m`](https://github.com/busterwood/shifter-780m) — a
pure-Vulkan LLM + vision engine for the AMD Radeon 780M (gfx1103).

This repo ships **only the packaging**: the upstream source is not included and
is fetched from a pinned git commit and built with rpmbuild.

## Packaging guide

[`AGENTS.md`](./AGENTS.md) is the single source of truth for this repository —
the file list, versioning, build, usage, and conventions all live there. Read it
before making any changes. This file is kept intentionally short and defers to
it, to avoid duplicating that content.
