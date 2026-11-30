#!/usr/bin/env bash
# build-scripts/build-wvr.sh
#
# Builds Bojan Nikolic's ALMA WVR libraries (bnmin1 + libair) from the
# tarballs Obit ships in src/Obit/other/tarballs.  Only the WVRCal task uses
# them.  Mirrors Obit's own other/Install3rdParty.sh:
#   * headers go to $PREFIX/include/almawvr (Obit includes almawvr/almaabs_c.h)
#   * tests disabled, so no Boost unit-test/program-options libraries are
#     needed -- only the Boost headers from conda-forge
#
# Output: $BASE/tmp/wvr-install  (passed to Obit configure as --with-wvr)

set -euo pipefail
source "$(dirname "$0")/toolchain.sh"     # consistent CC/CXX/SDK (macOS: xcrun)

BASE="$(pwd)"
TARBALLS="$BASE/src/Obit/other/tarballs"
BNMIN="bnmin1-1.11"
LIBAIR="libair-1.0.1"
BUILD_DIR="$BASE/tmp/wvr-build"
PREFIX="$BASE/tmp/wvr-install"
NPROC="${NPROC:-$(nproc 2>/dev/null || sysctl -n hw.logicalcpu 2>/dev/null || echo 4)}"

for t in "$BNMIN" "$LIBAIR"; do
    [ -f "$TARBALLS/$t.tar.bz2" ] || {
        echo "[build-wvr] ERROR: $TARBALLS/$t.tar.bz2 not found. Run clone-repo first."; exit 1; }
done
[ -d "$CONDA_PREFIX/include/boost" ] || {
    echo "[build-wvr] ERROR: Boost headers not found in $CONDA_PREFIX/include (pixi.toml: boost-cpp)"; exit 1; }

# Fresh build every time: the trees are small and old autotools trees do not
# reconfigure cleanly.
rm -rf "$BUILD_DIR"
mkdir -p "$BUILD_DIR" "$PREFIX"
tar -xjf "$TARBALLS/$BNMIN.tar.bz2"  -C "$BUILD_DIR"
tar -xjf "$TARBALLS/$LIBAIR.tar.bz2" -C "$BUILD_DIR"

# 2010-era C++ against a modern Boost: C++14 (std::auto_ptr is gone in C++17,
# modern Boost needs >= C++11).  Silence the flood of deprecation warnings.
# Also force-include standard headers this old code got transitively from
# older compilers (size_t, memcpy, std::sort, std::numeric_limits, ...).
WVR_INCLUDES="-include stddef.h -include cstdlib -include cstring -include cmath -include algorithm -include limits"
WVR_CXXFLAGS="-std=gnu++14 -O2 -fPIC $WVR_INCLUDES -Wno-deprecated-declarations -Wno-unused-local-typedefs"
case "$(uname -s)" in
    Darwin) RPATH_FLAG="-Wl,-rpath,${CONDA_PREFIX}/lib -Wl,-rpath,${PREFIX}/lib" ;;
    *)      RPATH_FLAG="-Wl,-rpath,${CONDA_PREFIX}/lib -Wl,-rpath,${PREFIX}/lib" ;;
esac

# Source fixes for C++11 and later, applied to every C++ file in both trees:
#   std::make_pair<A,B>(x,y) with explicit template args no longer compiles
#   (C++11 made the parameters forwarding references) -> std::pair<A,B>(x,y)
find "$BUILD_DIR" \( -name '*.cpp' -o -name '*.hpp' -o -name '*.cxx' -o -name '*.hxx' \) \
    -exec grep -l 'make_pair<' {} + 2>/dev/null | while read -r f; do
    sed -i.bak 's/std::make_pair<\([^>]*\)>(/std::pair<\1>(/g; s/\([^:]\)make_pair<\([^>]*\)>(/\1std::pair<\2>(/g' "$f"
    echo "[build-wvr] patched make_pair<> in ${f#$BUILD_DIR/}"
done
#   unqualified bind(...) under "using namespace boost::lambda" now finds
#   std::bind by argument-dependent lookup -> qualify as boost::lambda::bind
find "$BUILD_DIR" \( -name '*.cpp' -o -name '*.hpp' -o -name '*.cxx' -o -name '*.hxx' \) \
    -exec grep -l 'boost/lambda/bind.hpp' {} + 2>/dev/null | while read -r f; do
    sed -i.bak2 '/#include/!s/\([^:[:alnum:]_]\)bind *(/\1boost::lambda::bind(/g' "$f"
    echo "[build-wvr] qualified boost::lambda::bind in ${f#$BUILD_DIR/}"
done

COMMON_ARGS=(
    --prefix="$PREFIX"
    --includedir="$PREFIX/include/almawvr"
    --disable-pybind
    --disable-buildtests
    --enable-shared --disable-static
    --with-boost="$CONDA_PREFIX"
    --with-boost-libdir="$CONDA_PREFIX/lib"
    CC="$CC" CXX="$CXX"
    CPPFLAGS="-I$CONDA_PREFIX/include"
    CXXFLAGS="$WVR_CXXFLAGS"
    CFLAGS="-O2 -fPIC"
    LDFLAGS="-L$CONDA_PREFIX/lib -L$PREFIX/lib $RPATH_FLAG"
    PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig:$CONDA_PREFIX/lib/pkgconfig"
)

# ---- bnmin1 (minimiser library used by libair) -----------------------------
echo "[build-wvr] Building $BNMIN"
cd "$BUILD_DIR/$BNMIN"
# Old config.guess/config.sub don't know arm64 macOS; use the env's copies.
for f in config.guess config.sub; do
    for d in config .; do
        [ -f "$d/$f" ] && cp "$CONDA_PREFIX/share/libtool/build-aux/$f" "$d/$f" 2>/dev/null || true
    done
done
# In-class "static const double x=..;" was a GNU extension; C++11 needs constexpr.
sed -i.bak 's/static const double lkl_h=/static constexpr double lkl_h=/' src/priors.hxx
./configure "${COMMON_ARGS[@]}" --disable-pda
make -j"$NPROC"
make install

# ---- libair (ALMA WVR retrieval; cbind gives the C API Obit uses) ----------
echo "[build-wvr] Building $LIBAIR"
cd "$BUILD_DIR/$LIBAIR"
for f in config.guess config.sub; do
    for d in config .; do
        [ -f "$d/$f" ] && cp "$CONDA_PREFIX/share/libtool/build-aux/$f" "$d/$f" 2>/dev/null || true
    done
done
# std::isnan<double> is no longer a function template in modern libstdc++/libc++.
sed -i.bak 's/std::isnan<double>/[](double v){ return std::isnan(v); }/g' src/apps/dtdlcoeffs.cpp
# libc++ (macOS) compares const elements in std::min_element, so the member
# operator< must be const (libstdc++ happens not to need it).
sed -i.bak 's/bool operator< (  const RadioIter \& other )$/bool operator< (  const RadioIter \& other ) const/' src/radiometer_utils.cpp
grep -q 'const RadioIter & other ) const' src/radiometer_utils.cpp || {
    echo "[build-wvr] ERROR: could not patch RadioIter::operator< in src/radiometer_utils.cpp"; exit 1; }
# model_water.cpp gives WaterModel<...>::n_bump/tau_bump explicit
# specializations *after* the header's inline code has instantiated them;
# clang rejects that.  All four values are 0.001, so replace them with one
# generic definition in the header (identical behaviour, valid everywhere).
python - <<'PYFIX'
import re
cpp, hpp = "src/model_water.cpp", "src/model_water.hpp"
c = open(cpp).read()
c2 = re.sub(r"\n\s*template<> const double WaterModel<\w+>::(n_bump|tau_bump)=0\.001;", "", c)
assert c2 != c, "model_water.cpp: specializations not found"
open(cpp, "w").write(c2)
h = open(hpp).read()
if "obit-dev: generic bump" not in h:
    i = h.rindex("\n}")            # closing brace of namespace LibAIR
    h = (h[:i] + "\n  // obit-dev: generic bump definitions (were explicit specializations)\n"
         "  template<class AM> const double WaterModel<AM>::n_bump=0.001;\n"
         "  template<class AM> const double WaterModel<AM>::tau_bump=0.001;\n" + h[i:])
    open(hpp, "w").write(h)
PYFIX
./configure "${COMMON_ARGS[@]}" \
    --with-boost-program-options=no \
    --with-boost-unit-test-framework=no
make -j"$NPROC"
make install

# ---- check ------------------------------------------------------------------
[ -f "$PREFIX/include/almawvr/almaabs_c.h" ] || {
    echo "[build-wvr] ERROR: almaabs_c.h was not installed"; exit 1; }
ls "$PREFIX"/lib/libair_cbind.* >/dev/null 2>&1 || {
    echo "[build-wvr] ERROR: libair_cbind was not installed"; exit 1; }
echo "[build-wvr] Done. Installed to $PREFIX"
