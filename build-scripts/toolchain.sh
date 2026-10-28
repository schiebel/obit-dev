#!/usr/bin/env bash
# build-scripts/toolchain.sh
#
# Sourced by every build script (directly, or via common-env.sh) BEFORE any
# compiler is used.  Picks ONE consistent C/C++ toolchain and exports
#   CC, CXX, AR, RANLIB   (and SDKROOT on macOS)
# then proves it can compile *and link* a C and a C++ program.
#
# Why: on macOS, "gcc"/"g++"/"ld" found first on PATH can come from Xcode.app,
# the Command Line Tools, MacPorts (/opt/local), Homebrew or /usr/local, and
# SDKROOT may point at yet another install.  Mixing them fails at link time,
# e.g. an older ld reading a newer SDK:
#     tapi error: malformed file ... libSystem.B.tbd: unknown architecture arm64e.x1
# or configure's "C compiler cannot create executables".
#
# macOS: compiler, linker and SDK all come from the developer directory chosen
#        by `xcode-select` (or $DEVELOPER_DIR), resolved through xcrun.  An
#        inherited SDKROOT is replaced by that install's SDK.
# Linux: the conda-forge compilers activated by pixi (gcc_linux-64 sets CC/CXX).
#
# Overrides (use only if you know you need them):
#   OBIT_CC / OBIT_CXX   explicit compiler paths
#   OBIT_SDKROOT         explicit macOS SDK path

if [ -n "${OBIT_TOOLCHAIN_DONE:-}" ]; then
    return 0 2>/dev/null || exit 0
fi

_tc_fail() {
    echo "[toolchain] ERROR: $*" >&2
    exit 1
}

case "$(uname -s)" in
Darwin)
    command -v xcrun >/dev/null 2>&1 || \
        _tc_fail "xcrun not found. Install the Command Line Tools: xcode-select --install"

    # Resolve WITHOUT any inherited SDKROOT, which xcrun would otherwise echo back.
    _tc_dev="$(xcode-select -p 2>/dev/null || true)"
    _tc_cc="${OBIT_CC:-$(env -u SDKROOT xcrun --find clang 2>/dev/null || true)}"
    _tc_cxx="${OBIT_CXX:-$(env -u SDKROOT xcrun --find clang++ 2>/dev/null || true)}"
    _tc_sdk="${OBIT_SDKROOT:-$(env -u SDKROOT xcrun --sdk macosx --show-sdk-path 2>/dev/null || true)}"
    [ -x "$_tc_cc" ]  || _tc_fail "xcrun could not find clang (developer dir: ${_tc_dev:-unset}).
  If Xcode was just installed/updated, run: sudo xcodebuild -license accept"
    [ -x "$_tc_cxx" ] || _tc_fail "xcrun could not find clang++ (developer dir: ${_tc_dev:-unset})"
    [ -d "$_tc_sdk" ] || _tc_fail "xcrun could not find a macOS SDK (developer dir: ${_tc_dev:-unset})"

    if [ -n "${SDKROOT:-}" ] && [ "$SDKROOT" != "$_tc_sdk" ]; then
        echo "[toolchain] NOTE: overriding inherited SDKROOT=$SDKROOT"
        echo "[toolchain]       (it does not belong to the selected toolchain; set OBIT_SDKROOT to force it)"
    fi
    export SDKROOT="$_tc_sdk"
    export CC="$_tc_cc"
    export CXX="$_tc_cxx"
    export AR="$(env -u SDKROOT xcrun --find ar 2>/dev/null || echo ar)"
    export RANLIB="$(env -u SDKROOT xcrun --find ranlib 2>/dev/null || echo ranlib)"
    unset CONDA_BUILD_SYSROOT 2>/dev/null || true
    echo "[toolchain] developer dir: ${_tc_dev:-unset}"
    echo "[toolchain] SDKROOT:       $SDKROOT"
    ;;
*)
    export CC="${OBIT_CC:-${CC:-gcc}}"
    export CXX="${OBIT_CXX:-${CXX:-g++}}"
    command -v "$CC"  >/dev/null 2>&1 || _tc_fail "C compiler '$CC' not found"
    command -v "$CXX" >/dev/null 2>&1 || _tc_fail "C++ compiler '$CXX' not found"
    ;;
esac

echo "[toolchain] CC:  $CC"
echo "[toolchain]      $("$CC" --version 2>&1 | head -1)"
echo "[toolchain] CXX: $CXX"

# ---- preflight: compile AND link a C and a C++ program ----------------------
_tc_dir="$(mktemp -d "${TMPDIR:-/tmp}/obit-toolchain.XXXXXX")"
printf '#include <stdio.h>\nint main(void){puts("ok");return 0;}\n' > "$_tc_dir/t.c"
printf '#include <iostream>\nint main(){std::cout<<"ok"<<std::endl;return 0;}\n' > "$_tc_dir/t.cpp"
if ! "$CC" "$_tc_dir/t.c" -o "$_tc_dir/tc" > "$_tc_dir/c.log" 2>&1 || ! "$_tc_dir/tc" >/dev/null 2>&1; then
    cat "$_tc_dir/c.log" >&2
    rm -rf "$_tc_dir"
    _tc_fail "the C compiler cannot build a trivial program (see messages above).
  On macOS this usually means the compiler, linker and SDK come from different
  Xcode / Command Line Tools installs.  Check:
      xcode-select -p ; xcrun --show-sdk-path ; ls /Library/Developer/CommandLineTools/SDKs
  and select one install with:  sudo xcode-select -s <Xcode.app or CommandLineTools>"
fi
if ! "$CXX" "$_tc_dir/t.cpp" -o "$_tc_dir/tcxx" > "$_tc_dir/cxx.log" 2>&1 || ! "$_tc_dir/tcxx" >/dev/null 2>&1; then
    cat "$_tc_dir/cxx.log" >&2
    rm -rf "$_tc_dir"
    _tc_fail "the C++ compiler cannot build a trivial program (see messages above)."
fi
rm -rf "$_tc_dir"
echo "[toolchain] C and C++ compile+link check passed ✓"

OBIT_TOOLCHAIN_DONE=1   # not exported: guards double-sourcing in one shell
unset _tc_dev _tc_cc _tc_cxx _tc_sdk _tc_dir
