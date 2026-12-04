#!/usr/bin/env bash
# build-scripts/vendor-tarballs.sh
#
# Copies the third-party tarballs that are downloaded from outside GitHub
# (SourceForge) from the tmp/ cache into vendor/, and (re)writes
# vendor/SHA256SUMS.  Commit vendor/ afterwards; from then on the build uses
# these copies and verifies every tarball against SHA256SUMS.
#
# Run after a successful build (so tmp/ holds the downloads):
#     pixi run vendor-tarballs
#     git add vendor && git commit -m "vendor SWIG and OpenMotif tarballs"

set -euo pipefail
BASE="$(pwd)"
TARBALLS="swig-3.0.12.tar.gz motif-2.3.8.tar.gz"

mkdir -p "$BASE/vendor"
for t in $TARBALLS; do
    if [ -f "$BASE/vendor/$t" ]; then
        echo "[vendor] vendor/$t already present"
    elif [ -f "$BASE/tmp/$t" ]; then
        cp "$BASE/tmp/$t" "$BASE/vendor/$t"
        echo "[vendor] copied tmp/$t -> vendor/$t"
    else
        echo "[vendor] ERROR: $t is in neither vendor/ nor tmp/." >&2
        echo "[vendor]        Run the build first (pixi run build-all) so it gets downloaded." >&2
        exit 1
    fi
done

python - "$BASE/vendor" <<'PY'
import hashlib, os, sys
d = sys.argv[1]
names = sorted(n for n in os.listdir(d) if n.endswith((".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")))
with open(os.path.join(d, "SHA256SUMS"), "w") as out:
    for n in names:
        h = hashlib.sha256(open(os.path.join(d, n), "rb").read()).hexdigest()
        out.write(f"{h}  {n}\n")
        print(f"[vendor] {h}  {n}")
PY
echo "[vendor] Wrote vendor/SHA256SUMS. Now: git add vendor && git commit"
