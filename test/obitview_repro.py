#!/usr/bin/env python
"""
obitview_repro.py -- reproduce the ObitTalk -> ObitView "Display unavailable"
and ObitView AIPS-load problems without an AIPS installation.

Obit creates AIPS-format data directories and catalogs on its own, so this
script builds a throwaway "AIPS disk" from a FITS test image in the Obit repo
and then exercises each display path separately.

Usage (from any directory, with ObitView already running):

    source /path/to/obit-dev/setup.sh
    python obitview_repro.py [workdir]

workdir defaults to ~/obit-repro.  It is created if missing.
"""
import os, sys, shutil, socket, xmlrpc.client

WORK = os.path.abspath(os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/obit-repro"))
# $OBIT (= .../src/Obit/ObitSystem/Obit) is exported by setup.sh, so the
# script can run from any directory.
OBIT = os.environ.get("OBIT")
if not OBIT:
    sys.exit("$OBIT is not set -- source the obit-dev setup.sh first")
TESTIMG = os.path.join(OBIT, "testData/AGNVLA.fits.gz")  # 500x300 M87

AIPSDIR = os.path.join(WORK, "DA01")
FITSDIR = os.path.join(WORK, "FITS")
USER = 100


def banner(s):
    print("\n" + "=" * 70 + "\n" + s + "\n" + "=" * 70, flush=True)


# --------------------------------------------------------------------------
banner("0. Environment")
for v in ("http_proxy", "HTTP_PROXY", "https_proxy", "all_proxy", "no_proxy", "NO_PROXY"):
    if os.environ.get(v):
        print(f"  {v}={os.environ[v]}   <-- libcurl will honour this!")
print("  python:", sys.executable)
print("  localhost resolves to:", sorted({a[4][0] for a in socket.getaddrinfo("localhost", 8765)}))

# --------------------------------------------------------------------------
banner("1. Raw XML-RPC ping (stdlib client; no Obit/xmlrpc-c/curl involved)")
for url in ("http://localhost:8765/RPC2", "http://127.0.0.1:8765/RPC2"):
    try:
        print(f"  {url}: ping(42) ->", xmlrpc.client.ServerProxy(url).ping(42))
    except Exception as e:
        print(f"  {url}: FAILED: {e!r}")
PING_OK = False
for url in ("http://localhost:8765/RPC2", "http://127.0.0.1:8765/RPC2"):
    try:
        xmlrpc.client.ServerProxy(url).ping(42); PING_OK = True
    except Exception:
        pass
if not PING_OK:
    print("  !! Nothing answering on 8765. Start ObitView and look for\n"
          "     'Running XML-RPC server...port 8765' in its terminal.\n"
          "     Continuing: step 2 still builds the fake AIPS disk; steps 3-5 are skipped.")

# --------------------------------------------------------------------------
banner("2. Build a fake AIPS disk + FITS disk")
os.makedirs(AIPSDIR, exist_ok=True)
os.makedirs(FITSDIR, exist_ok=True)
if not os.path.exists(TESTIMG):
    sys.exit(f"  test image not found: {TESTIMG}")
shutil.copy(TESTIMG, os.path.join(FITSDIR, "AGNVLA.fits.gz"))
print("  AIPS disk 1:", AIPSDIR)
print("  FITS disk 1:", FITSDIR)

import OErr, OSystem, Image, ODisplay

err = OErr.OErr()
ObitSys = OSystem.OSystem("Repro", 1, USER, 1, [AIPSDIR + "/"], 1, [FITSDIR + "/"], True, False, err)
OErr.printErrMsg(err, "OSystem startup failed")

fimg = Image.newPFImage("FITS in", "AGNVLA.fits.gz", 1, True, err)
OErr.printErrMsg(err, "Could not open FITS test image")

aimg = Image.newPAImage("AIPS out", "M87REPRO", "IMAGE", 1, 1, False, err)
OErr.printErrMsg(err, "Could not create AIPS image")
Image.PCopy(fimg, aimg, err)
OErr.printErrMsg(err, "FITS->AIPS copy failed")
print("  AIPS catalog now contains:", sorted(os.listdir(AIPSDIR)))
print(f"  -> In ObitView you can now try File > Open AIPS with directory {AIPSDIR}/,\n"
      f"     user {USER}, name M87REPRO, class IMAGE, seq 1  (the segfault test)")


# --------------------------------------------------------------------------
def show(label, url, img):
    banner(label)
    d = ODisplay.ODisplay("ObitView", url, err)
    ODisplay.PImage(d, img, err)
    OErr.printErr(err)      # prints the full message stack, incl. 'Display unavailable'
    OErr.PClear(err)
    del d                   # only ONE ODisplay may exist at a time


if not PING_OK:
    OSystem.Shutdown(ObitSys)
    sys.exit("\nObitView not reachable; skipped display tests 3-5.")

show("3. ODisplay.PImage(FITS image) via localhost  [Obit client + curl transport]",
     "http://localhost:8765/RPC2", fimg)
show("4. ODisplay.PImage(AIPS image) via localhost  [ObitView opens the AIPS file itself]",
     "http://localhost:8765/RPC2", aimg)
show("5. ODisplay.PImage(AIPS image) via 127.0.0.1  [Obit writes /tmp FITS and ships it]",
     "http://127.0.0.1:8765/RPC2", aimg)

OSystem.Shutdown(ObitSys)
print("\nDone.")
