# shifter-780m — Pure-Vulkan LLM inference engine + OpenAI-compatible server
#
# Fedora 45 packaging. shifter-780m has no upstream releases, so each version
# is pinned to a git commit (see the global commit macros below). Bump `commit`
# to change the source; `short_commit` is the abbreviated form shown in `rpm -q`.

%global commit 877746fc88382b90bc7e8eadd6ae5de2eccddee9
%global short_commit 877746f

Name:           shifter-780m
Version:        0.0.0.%{short_commit}
Release:        1%{?dist}
Summary:        Pure-Vulkan LLM inference engine and OpenAI-compatible server for the AMD Radeon 780M
License:        Apache-2.0
URL:            https://github.com/busterwood/shifter-780m
Source0:        https://github.com/busterwood/shifter-780m/archive/%{commit}.tar.gz
Source1:        shifter-serve
Source2:        shifter-serve-qwen4
Source3:        shifter-serve-qwen4-exl3
Source4:        shifter-serve-qwen36
Source5:        shifter-serve-inkling
Source6:        shifter-780m.service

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
%setup -q -n shifter-780m-%{commit}

%build
# Build the C++ Vulkan engine binary. The upstream Makefile targets
# build/engine (HSA disabled by default, so no ROCm/HIP/CUDA); only that binary
# is needed for the package. CXXFLAGS is passed explicitly because rpmbuild
# exports a CXXFLAGS lacking the -std=c++20 the code requires, and the
# Makefile's `CXXFLAGS ?=` would otherwise keep rpmbuild's value.
%make_build build/engine CXXFLAGS="-O2 -g -std=c++20 -Wall -Wextra -Wshadow -Wno-missing-field-initializers"
# Compile the GLSL compute shaders to SPIR-V (.spv) using glslc (shaderc).
sh src/shaders/build.sh build/spv

%install
# Engine binary.
install -Dm0755 build/engine %{buildroot}/usr/bin/shifter-engine
# Compiled SPIR-V shaders (discovered at runtime via the engine's --spv flag).
mkdir -p %{buildroot}/%{_datadir}/shifter-780m/spv
install -Dm0644 build/spv/*.spv %{buildroot}/%{_datadir}/shifter-780m/spv/
# Python application modules (serve.py imports sqref + compaction at runtime).
install -Dm0644 serve.py %{buildroot}/%{_datadir}/shifter-780m/serve.py
install -Dm0644 compaction.py %{buildroot}/%{_datadir}/shifter-780m/compaction.py
install -Dm0644 tools/sqref.py %{buildroot}/%{_datadir}/shifter-780m/tools/sqref.py
# Entry-point wrapper bakes in the installed engine + shader paths.
install -Dm0755 %{SOURCE1} %{buildroot}/usr/bin/shifter-serve
# Per-model convenience wrappers (mirror upstream scripts/serve-*.sh).
install -Dm0755 %{SOURCE2} %{buildroot}/usr/bin/shifter-serve-qwen4
install -Dm0755 %{SOURCE3} %{buildroot}/usr/bin/shifter-serve-qwen4-exl3
install -Dm0755 %{SOURCE4} %{buildroot}/usr/bin/shifter-serve-qwen36
install -Dm0755 %{SOURCE5} %{buildroot}/usr/bin/shifter-serve-inkling
# systemd service unit.
install -Dm0644 %{SOURCE6} %{buildroot}/%{_libdir}/systemd/system/shifter-780m.service

%files
/usr/bin/shifter-engine
/usr/bin/shifter-serve
/usr/bin/shifter-serve-qwen4
/usr/bin/shifter-serve-qwen4-exl3
/usr/bin/shifter-serve-qwen36
/usr/bin/shifter-serve-inkling
%{_libdir}/systemd/system/shifter-780m.service
%dir /usr/share/shifter-780m
/usr/share/shifter-780m/serve.py
/usr/share/shifter-780m/compaction.py
/usr/share/shifter-780m/tools/sqref.py
/usr/share/shifter-780m/spv/*.spv
%doc README.md SERVING.md
%license LICENSE

%changelog
* Fri Dec 18 2026 Fedora Packager <packager@example.com> - 0.0.0.877746f-1
- Initial Fedora package for shifter-780m (commit 877746f, master).
- Builds the Vulkan engine and SPIR-V shaders; installs the OpenAI-compatible
  serve.py server with a systemd unit and per-model wrapper scripts.
