# shifter-780m — Pure-Vulkan LLM inference engine + OpenAI-compatible server
#
# Fedora 45 packaging. shifter-780m has no upstream releases, so the source is
# pinned to a git commit via the `commit` global below (used by Source0 and the
# unpack step). The RPM version is a daily YYYYMMDD timestamp (not the commit):
# commit SHAs are not ascending, so a commit-based version would break updates.
# Bump `commit` to change the source; bump the Version date each day.
#
# Uses %%autorelease / %%autochangelog. Packaging follows the Fedora RPM
# Packaging Guidelines (https://docs.fedoraproject.org/en-US/packaging-guidelines/)
# and the general RPM Packaging Guide (https://rpm-packaging-guide.github.io/);
# the Fedora guidelines take precedence in case of conflict.

%global commit 877746fc88382b90bc7e8eadd6ae5de2eccddee9

Name:           shifter-780m
Version:        20261218
Release:        %autorelease
Summary:        Pure-Vulkan LLM inference engine and OpenAI-compatible server for the AMD Radeon 780M
License:        Apache-2.0
URL:            https://github.com/busterwood/shifter-780m
Source0:        https://github.com/busterwood/shifter-780m/archive/%{commit}.tar.gz#/%{name}-%{version}.tar.gz
Source1:        shifter-serve
Source2:        llama-server2shifter-780m
# Our replacement for the upstream serve.py: adds the OpenAI Responses API
# (/v1/responses) and keeps the llama.cpp-compatible GET /slots endpoint.
# Installed in place of the tarball's serve.py (see %%install). Temporary
# until upstream reworks the serving package (PR #36).
Source3:        shifter-780m-serve.py
# The upstream Makefile never references LDFLAGS, so the distro's linker flags
# (hardening, build-id, package notes) are silently dropped from the engine
# link. This patch declares `LDFLAGS ?=` and honors $(LDFLAGS) in the engine
# recipe; rpmbuild exports LDFLAGS, so no %%build change is needed.
Patch0:         shifter-780m-Makefile-LDFLAGS.patch

# Build-time dependencies:
#   gcc-c++, make  -> compile the C++ engine (GNU make)
#   glslc          -> GLSL->SPIR-V compiler (shaderc); compiles the .comp shaders
#   vulkan-loader-devel -> vulkan/vulkan.h headers + libvulkan (linked with -lvulkan)
BuildRequires:  gcc-c++
BuildRequires:  make
BuildRequires:  glslc
BuildRequires:  vulkan-loader-devel

# Runtime dependencies (all imported at runtime by serve.py / compaction.py /
# tools/sqref.py). tokenizers < 1 is required by upstream.
Requires:       python3dist(numpy)
Requires:       python3dist(tokenizers) < 1
Requires:       python3dist(jinja2)
Requires:       python3dist(pillow)

%description
shifter-780m is a pure-Vulkan large language model and vision engine targeted
at the AMD Radeon 780M (gfx1103 / Zen 4). It runs GGUF checkpoints and an
OpenAI-compatible HTTP server without ROCm, HIP, or CUDA: all matrix math and
attention run on the GPU as Vulkan compute shaders (compiled from GLSL).

%prep
# %%autosetup: unpack + apply Patch0 (-p1 for the a/ b/ patch prefixes);
# -n pins the dir to the GitHub archive layout.
%autosetup -p1 -n shifter-780m-%{commit}

%build
# Build the C++ Vulkan engine binary. The upstream Makefile targets
# build/engine (HSA disabled by default, so no ROCm/HIP/CUDA); only that binary
# is needed for the package. CXXFLAGS is passed on the make command line as the
# distro's flags (exported by rpmbuild as $CXXFLAGS — Fedora chooses the
# optimization, hardening, and debug flags) plus -std=c++20, which the distro
# flags lack and the code requires. The command-line value is needed because
# the Makefile's `CXXFLAGS ?=` would otherwise keep rpmbuild's exported value.
%make_build build/engine CXXFLAGS="$CXXFLAGS -std=c++20"
# Compile the GLSL compute shaders to SPIR-V (.spv) using glslc (shaderc).
sh src/shaders/build.sh build/spv

%install
# Engine binary. The real binary goes to libexec; /usr/bin/shifter-engine
# becomes the wrapper generated below, which injects the packaged SPIR-V
# shader directory into every invocation.
install -Dm0755 build/engine %{buildroot}%{_libexecdir}/shifter-780m/shifter-engine
# Engine wrapper. The engine resolves its shaders from <directory of the
# binary>/spv unless --spv DIR is passed (src/main.cpp), and serve.py neither
# accepts nor forwards --spv — so without this the engine would look for an
# spv directory next to the binary and fail. The wrapper execs the real engine
# with --spv appended to the incoming arguments: `exec` keeps PIDs and signals
# identical to the bare binary (serve.py manages the worker by PID), and since
# the engine's parser lets the last occurrence of a flag win, the appended
# --spv also takes precedence over any caller-supplied one.
install -d %{buildroot}%{_bindir}
cat > %{buildroot}%{_bindir}/shifter-engine <<'ENGINE_WRAPPER'
#!/bin/sh
exec %{_libexecdir}/shifter-780m/shifter-engine "$@" --spv %{_datadir}/shifter-780m/spv
ENGINE_WRAPPER
chmod 0755 %{buildroot}%{_bindir}/shifter-engine
# Compiled SPIR-V shaders (found at runtime via the engine wrapper's --spv).
mkdir -p %{buildroot}%{_datadir}/shifter-780m/spv
install -Dm0644 build/spv/*.spv %{buildroot}%{_datadir}/shifter-780m/spv/
# Python application modules (serve.py imports sqref + compaction at runtime).
# serve.py is our replacement (Source3), not the tarball's copy: it adds the
# OpenAI Responses API (/v1/responses) and keeps the GET /slots endpoint.
# Temporary until upstream reworks the serving package (PR #36).
install -Dm0644 %{SOURCE3} %{buildroot}%{_datadir}/shifter-780m/serve.py
# The tarball's original serve.py, kept alongside under a different name as a
# fallback in case the replacement misbehaves. Nothing execs it — run it
# directly (python3 serve-comp.py) if you need to fall back. It is the vanilla
# upstream script: no Responses API and no GET /slots (those live only in our
# replacement).
install -Dm0644 serve.py %{buildroot}%{_datadir}/shifter-780m/serve-comp.py
install -Dm0644 compaction.py %{buildroot}%{_datadir}/shifter-780m/compaction.py
install -Dm0644 tools/sqref.py %{buildroot}%{_datadir}/shifter-780m/tools/sqref.py
# Entry-point wrapper bakes in the installed engine + shader paths.
install -Dm0755 %{SOURCE1} %{buildroot}%{_bindir}/shifter-serve
# llama-server compatibility wrapper: translates llama-server CLI options to
# serve.py equivalents and execs shifter-serve, so scripts written for
# llama-server can switch backends without code changes.
install -Dm0755 %{SOURCE2} %{buildroot}%{_bindir}/llama-server2shifter-780m

%files
%{_bindir}/shifter-engine
%{_bindir}/shifter-serve
%{_bindir}/llama-server2shifter-780m
%dir %{_datadir}/shifter-780m
%{_datadir}/shifter-780m/serve.py
%{_datadir}/shifter-780m/serve-comp.py
%{_datadir}/shifter-780m/compaction.py
%{_datadir}/shifter-780m/tools/sqref.py
%{_datadir}/shifter-780m/spv/*.spv
%dir %{_libexecdir}/shifter-780m
%{_libexecdir}/shifter-780m/shifter-engine
%doc README.md SERVING.md
%license LICENSE

%autochangelog
