#!/usr/bin/env bash
# build-scripts/get-tarball.sh
#
# Sourced by build scripts that need a third-party source tarball.
#
#   get_tarball <file name> <download URL>
#
# Sets TARBALL to the path of a verified copy, looking in order at:
#   1. vendor/<file name>      committed to the obit-dev repository
#   2. tmp/<file name>         previously downloaded
#   3. <download URL>          downloaded into tmp/
# If vendor/SHA256SUMS lists the file, its SHA-256 must match (a corrupt
# tmp/ download is deleted so the next run fetches it again).
#
# To refresh vendor/ from the tmp/ cache:  pixi run vendor-tarballs

_gt_sha256() {
    python - "$1" <<'PY'
import hashlib, sys
h = hashlib.sha256()
with open(sys.argv[1], "rb") as f:
    for chunk in iter(lambda: f.read(1 << 20), b""):
        h.update(chunk)
print(h.hexdigest())
PY
}

get_tarball() {
    local name="$1" url="$2"
    local base="${BASE:-$(pwd)}"
    local vendored="$base/vendor/$name" cached="$base/tmp/$name"
    local sums="$base/vendor/SHA256SUMS"

    if [ -f "$vendored" ]; then
        TARBALL="$vendored"
        echo "[get-tarball] Using vendored copy: vendor/$name"
    elif [ -f "$cached" ]; then
        TARBALL="$cached"
        echo "[get-tarball] Using cached copy: tmp/$name"
    else
        mkdir -p "$base/tmp"
        echo "[get-tarball] Downloading $name"
        echo "[get-tarball]   from $url"
        if ! curl -fsSL --retry 3 -o "$cached.part" "$url"; then
            rm -f "$cached.part"
            echo "[get-tarball] ERROR: download failed. Put a copy of $name in vendor/ or tmp/ and rerun." >&2
            exit 1
        fi
        mv "$cached.part" "$cached"
        TARBALL="$cached"
    fi

    local expected actual
    expected="$(awk -v n="$name" '$2 == n || $2 == "*"n {print $1}' "$sums" 2>/dev/null | head -1)"
    actual="$(_gt_sha256 "$TARBALL")"
    if [ -z "$expected" ]; then
        echo "[get-tarball] NOTE: no checksum for $name in vendor/SHA256SUMS (sha256 $actual)"
    elif [ "$expected" != "$actual" ]; then
        echo "[get-tarball] ERROR: SHA-256 mismatch for $TARBALL" >&2
        echo "[get-tarball]   expected $expected" >&2
        echo "[get-tarball]   got      $actual" >&2
        [ "$TARBALL" = "$cached" ] && rm -f "$cached" && echo "[get-tarball]   deleted the bad download; rerun to fetch again" >&2
        exit 1
    else
        echo "[get-tarball] SHA-256 OK ✓"
    fi
}
