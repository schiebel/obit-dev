#!/usr/bin/env bash
# build-scripts/build-obit.sh
# Configure and build ObitSystem/Obit (the core C library + tasks)

set -euo pipefail
source "$(dirname "$0")/common-env.sh"

COMP_DIR="$SRC_OBIT/ObitSystem/Obit"

if [ ! -d "$COMP_DIR" ]; then
    echo "[build-obit] ERROR: $COMP_DIR not found. Run clone-repo first."
    exit 1
fi

cd "$COMP_DIR"

# Run autoreconf only if configure is missing or stale
if [ ! -f configure ] || [ configure.in -nt configure ] 2>/dev/null; then
    echo "[build-obit] Running autoreconf"
    autoreconf -fiv || true   # some older m4 macros warn; continue
fi

# ---- override dummy_xmlrpc headers -----------------------------------------
DUMMY_DIR="$SRC_OBIT/ObitSystem/Obit/dummy_xmlrpc"
REAL_INC="$XMLRPC_PREFIX/include/xmlrpc-c"
echo "[build-obit] Redirecting dummy_xmlrpc headers → real xmlrpc-c"
for header in xmlrpc.h xmlrpc_client.h; do
    if [ -f "$DUMMY_DIR/$header" ]; then
        cp "$DUMMY_DIR/$header" "$DUMMY_DIR/$header.orig" 2>/dev/null || true
        printf '/* redirected to real xmlrpc-c by build-obit.sh */\n' > "$DUMMY_DIR/$header"
        printf "#include \"${REAL_INC}/base.h\"\n"         >> "$DUMMY_DIR/$header"
        printf "#include \"${REAL_INC}/client.h\"\n"       >> "$DUMMY_DIR/$header"
        printf "#include \"${REAL_INC}/server.h\"\n"       >> "$DUMMY_DIR/$header"
        printf "#include \"${REAL_INC}/server_abyss.h\"\n" >> "$DUMMY_DIR/$header"
        echo "  $header → real xmlrpc-c (absolute paths)"
    fi
done

mkdir -p "$DUMMY_DIR/xmlrpc-c"
for stub in base.h client.h server.h server_abyss.h util.h; do
    printf "/* stub redirected */\n#include \"${REAL_INC}/${stub}\"\n" \
        > "$DUMMY_DIR/xmlrpc-c/$stub"
done
echo "  xmlrpc-c/ stubs → real xmlrpc-c"

# ---- patch ObitPlot.c -------------------------------------------------------
# Modern PLplot removed plwid() in favour of plwidth(). Obit's source still
# calls plwid() with a comment acknowledging the rename. Patch it.
OBITPLOT="$SRC_OBIT/ObitSystem/Obit/src/ObitPlot.c"
if grep -q 'plwid' "$OBITPLOT" 2>/dev/null; then
    echo "[build-obit] Patching ObitPlot.c: plwid → plwidth"
    sed -i.bak 's/plwid (/plwidth (/g' "$OBITPLOT"
fi

echo "[build-obit] Configuring Obit core"
./configure \
    --exec-prefix="$SRC_OBIT" \
    --with-obit="$OBIT_HOME" \
    "$WITH_CFITSIO" \
    "$WITH_FFTW" \
    "$WITH_GSL" \
    "$WITH_GLIB" \
    "$WITH_CURL" \
    "$WITH_XMLRPC" \
    "$WITH_ZLIB" \
    "$WITH_PYTHON" \
    "$WITH_BOOST" \
    --without-plplot \
    --with-wvr="$WVR_PREFIX" \
    OBIT="$OBIT_HOME" \
    OBITINSTALL="$SRC_OBIT" \
    LDFLAGS="$LDFLAGS" \
    CPPFLAGS="$CPPFLAGS" \
    CFLAGS="$CFLAGS" \
    PKG_CONFIG_PATH="$PKG_CONFIG_PATH"

if grep -q "define HAVE_WVR 1" config.log; then
    echo "[build-obit] ALMA WVR library found: WVRCal will be fully functional ✓"
else
    echo "[build-obit] ERROR: configure did not find the WVR library in $WVR_PREFIX"
    echo "[build-obit]        (run 'pixi run build-wvr'; see 'WVR' lines in config.log)"
    exit 1
fi

echo "[build-obit] Building Obit core (NPROC=$NPROC)"
OBIT_CFLAGS="-std=gnu89 -fPIC -I${XMLRPC_PREFIX}/include -Wno-deprecated-declarations -Wno-error -Wno-implicit-function-declaration -Wno-incompatible-pointer-types"

# Step 1: build src and lib only (skip python which needs libObit.so)
make -j1 CFLAGS="$OBIT_CFLAGS" clean
make -j1 CFLAGS="$OBIT_CFLAGS" -C src
make -j1 CFLAGS="$OBIT_CFLAGS" -C lib

# Step 2: create libObit.so from the static archive so Python SWIG can link
OBIT_LIB="$OBIT_HOME/lib"
if true; then
    echo "[build-obit] Building libObit.so for Python bindings"
    TMPDIR_OBJ="$(mktemp -d)"
    # Extract Obit objects
    mkdir -p "$TMPDIR_OBJ/obit"
    cd "$TMPDIR_OBJ/obit"
    ar x "$OBIT_LIB/libObit.a"
    # Extract each xmlrpc-c static lib into its own subdir to avoid name collisions
    I=0
    for xlib in "${XMLRPC_PREFIX}/lib"/libxmlrpc*.a; do
        I=$((I+1))
        mkdir -p "$TMPDIR_OBJ/xr${I}"
        cd "$TMPDIR_OBJ/xr${I}"
        ar x "$xlib"
    done
    # Link everything into libObit.so.
    # libObit.a unconditionally references PLplot symbols (ObitPlot.c),
    # so we must link -lplplot even when built --without-plplot.
    cd "$TMPDIR_OBJ"
    "$CC" -shared -o "$OBIT_LIB/libObit.so" obit/*.o xr*/*.o \
        -L"${CONDA_PREFIX}/lib" \
        -lplplot \
        ${RPATH_FLAG} \
        -Wl,-undefined,dynamic_lookup
    cd "$OBIT_HOME"
    rm -rf "$TMPDIR_OBJ"
    echo "[build-obit] Created $OBIT_LIB/libObit.so"
fi

# Step 3: now build python (has libObit.so available)
make -j1 CFLAGS="$OBIT_CFLAGS" -C python

# Step 4: build the Obit task executables (BDFIn, Calib, Imager, ...).
# ObitTalk runs tasks as $OBIT/bin/<Task>, reading $OBIT/TDF/<Task>.TDF.
# Tasks link the static libObit.a, which references PLplot even when
# configured --without-plplot (see Step 2), so append -lplplot to LIBS.
# A late "LIBS +=" is safe: make expands LIBS only when the recipe runs.
#
# Obit's configure doesn't detect our xmlrpc-c and falls back to its
# dummy_xmlrpc stub (libObit.so avoids this in Step 2 by linking the real
# objects directly).  Swap the stub for the real xmlrpc-c archives, in
# dependency order and listed twice so single-pass linkers resolve
# cross-archive references, plus libcurl for the client transport.
TASK_MK="$OBIT_HOME/tasks/Makefile"
XR="$XMLRPC_PREFIX/lib"
XMLRPC_REAL=""
for l in xmlrpc_server_abyss xmlrpc_server xmlrpc_abyss xmlrpc_client \
         xmlrpc xmlrpc_util xmlrpc_xmlparse xmlrpc_xmltok; do
    [ -f "$XR/lib$l.a" ] && XMLRPC_REAL="$XMLRPC_REAL $XR/lib$l.a"
done
XMLRPC_REAL="$XMLRPC_REAL $XMLRPC_REAL -L$CONDA_PREFIX/lib -lcurl -lpthread"
if grep -q "dummy_xmlrpc/libxmlrpc.a" "$TASK_MK"; then
    echo "[build-obit] tasks/Makefile: dummy xmlrpc stub -> real xmlrpc-c"
    sed -i.bak "s|\.\./dummy_xmlrpc/libxmlrpc\.a|$XMLRPC_REAL|g" "$TASK_MK"
fi
if ! grep -q "obit-dev: plplot" "$TASK_MK"; then
    printf '\n# obit-dev: plplot needed by libObit.a (ObitPlot.c); rpath for WVR libs (WVRCal)\nLIBS += -L%s/lib -lplplot -Wl,-rpath,%s/lib\n' \
        "$CONDA_PREFIX" "$WVR_PREFIX" >> "$TASK_MK"
fi
mkdir -p "$OBIT_HOME/bin"
echo "[build-obit] Building Obit tasks (NPROC=$NPROC)"
# -k: keep going so one broken task doesn't hide the rest; summarised below.
make -k -j"$NPROC" CFLAGS="$OBIT_CFLAGS" -C tasks || true

N_SRC=$(ls "$OBIT_HOME"/tasks/*.c | wc -l | tr -d ' ')
MISSING=""
for c in "$OBIT_HOME"/tasks/*.c; do
    t="$(basename "$c" .c)"
    [ -x "$OBIT_HOME/bin/$t" ] || MISSING="$MISSING $t"
done
N_MISS=$(echo $MISSING | wc -w | tr -d ' ')
echo "[build-obit] Tasks built: $((N_SRC - N_MISS)) of $N_SRC  -> $OBIT_HOME/bin"
if [ "$N_MISS" -gt 0 ]; then
    echo "[build-obit] WARNING: these tasks failed to build:$MISSING"
    echo "[build-obit]          (run 'make -C $OBIT_HOME/tasks <Task>' to see the error)"
fi
for t in BDFIn Calib Imager; do
    [ -x "$OBIT_HOME/bin/$t" ] || { echo "[build-obit] ERROR: core task $t missing"; exit 1; }
done

echo "[build-obit] Done."
