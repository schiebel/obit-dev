#!/usr/bin/env python
"""
test/run_tests.py -- smoke tests for an obit-dev build.

Run with:   pixi run test            (or: pixi run -e osx-arm test)
Directly:   source setup.sh && python test/run_tests.py [-v] [--viewer]

Each check exercises one piece of the build that has broken before:

  python      Obit / ObitTask / FITSDir / ODisplay import (SWIG bindings,
              libObit.so found at runtime)
  tasks       every tasks/*.c has an executable in $OBIT/bin
  task-run    a task (SubImage) runs through ObitTalk's ObitTask.go()
  aips-io     a fake AIPS disk: FITS -> AIPS copy, catalog, read back
  rpc-client  libObit's XML-RPC client talks to a fake ObitView
              (catches the arm64 curl_easy_setopt long-cast bug that gave
              "ObitDisplayShow: Display unavailable")
  wvr         libair's almaabs_ret() returns sensible coefficients (WVRCal)
  wvrcal      WVRCal is linked against libair
  obittalk    ObitTalk / ObitTalk3 wrappers start python and exit cleanly
  obitview    ObitView binary exists and its shared libraries resolve
  viewer      (only with --viewer, needs a display) start ObitView and
              send it an image over XML-RPC

Exit status is non-zero if any check fails.  No AIPS installation or network
access is needed; scratch files go to a temporary directory.
"""
import ctypes, glob, os, platform, shutil, socket, subprocess, sys, tempfile, time

VERBOSE = "-v" in sys.argv
WITH_VIEWER = "--viewer" in sys.argv
DARWIN = platform.system() == "Darwin"

OBIT = os.environ.get("OBIT")
if not OBIT or not os.path.isdir(OBIT):
    sys.exit("run_tests: $OBIT is not set -- source setup.sh first (pixi run test does this)")
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OBIT_BIN = os.path.join(OBIT, "bin")
SRC_BIN = os.path.abspath(os.path.join(OBIT, "..", "..", "bin"))   # src/Obit/bin (ObitView, ObitTalk)
TESTDATA = os.path.join(OBIT, "testData")
WVR_LIB = os.path.join(REPO, "tmp", "wvr-install", "lib")
WORK = tempfile.mkdtemp(prefix="obit-test-")

results = []   # (name, status, detail)


def record(name, status, detail=""):
    results.append((name, status, detail))
    mark = {"PASS": "PASS", "FAIL": "FAIL", "SKIP": "skip"}[status]
    print(f"  [{mark}] {name:<11} {detail}", flush=True)


def check(name):
    """Decorator: run a check, turning exceptions into FAIL."""
    def deco(fn):
        def run():
            try:
                r = fn()
                if isinstance(r, tuple):
                    record(name, *r)
                else:
                    record(name, "PASS", r or "")
            except Exception as e:
                record(name, "FAIL", f"{type(e).__name__}: {e}")
        run.__name__ = name
        return run
    return deco


def sh(cmd, timeout=60, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def unresolved_libs(binary):
    """Shared libraries of `binary` that won't be found at run time."""
    if DARWIN:
        out = sh(["otool", "-L", binary]).stdout.splitlines()[1:]
        missing = []
        for line in out:
            lib = line.strip().split(" (")[0]
            if lib.startswith(("/usr/lib/", "/System/", "@")):
                continue           # system libs live in the dyld cache; @rpath checked by dyld
            if not os.path.exists(lib):
                missing.append(lib)
        return missing
    out = sh(["ldd", binary]).stdout
    return [l.split()[0] for l in out.splitlines() if "not found" in l]


# ---------------------------------------------------------------------------
_obit_sys = {}


def obit_system():
    """One OSystem for the whole run, with a fake AIPS disk and a FITS disk."""
    if not _obit_sys:
        import OErr, OSystem
        aips = os.path.join(WORK, "DA01"); fits = os.path.join(WORK, "FITS")
        os.makedirs(aips); os.makedirs(fits)
        shutil.copy(os.path.join(TESTDATA, "HGeomTestIn.fits.gz"), fits)
        err = OErr.OErr()
        sysobj = OSystem.OSystem("ObitTest", 1, 100, 1, [aips + "/"], 1, [fits + "/"],
                                 True, False, err)
        OErr.printErrMsg(err, "OSystem startup failed")
        _obit_sys.update(sys=sysobj, err=err, aips=aips, fits=fits)
    return _obit_sys


@check("python")
def t_python():
    import Obit, ObitTask, FITSDir, ODisplay, OErr, OSystem, Image   # noqa: F401
    return f"Obit bindings import ({os.path.basename(Obit.__file__)})"


@check("tasks")
def t_tasks():
    srcs = sorted(glob.glob(os.path.join(OBIT, "tasks", "*.c")))
    names = [os.path.splitext(os.path.basename(c))[0] for c in srcs]
    missing = [n for n in names if not os.access(os.path.join(OBIT_BIN, n), os.X_OK)]
    if missing:
        return "FAIL", f"{len(missing)} of {len(names)} missing: {' '.join(missing[:12])}"
    return f"{len(names)} of {len(names)} task executables present"


@check("task-run")
def t_task_run():
    from ObitTask import ObitTask
    out = os.path.join(WORK, "subimage_out.fits")
    t = ObitTask("SubImage")
    t.DataType = "FITS"
    t.inFile = os.path.join(TESTDATA, "HGeomTestIn.fits.gz"); t.inDisk = 0
    t.outFile = out; t.outDisk = 0
    t.BLC = [10, 10, 1, 1, 1, 1, 1]; t.TRC = [40, 40, 1, 1, 1, 1, 1]
    log = os.path.join(WORK, "subimage.log")
    t.logFile = log
    stdout = sys.stdout
    if not VERBOSE:
        sys.stdout = open(os.devnull, "w")
    try:
        t.go()
    finally:
        if not VERBOSE:
            sys.stdout.close(); sys.stdout = stdout
    if not os.path.exists(out):
        return "FAIL", f"SubImage produced no output (log: {log})"
    return "SubImage ran via ObitTask.go() and wrote its output"


@check("aips-io")
def t_aips():
    import Image, OErr
    s = obit_system(); err = s["err"]
    fimg = Image.newPFImage("in", "HGeomTestIn.fits.gz", 1, True, err)
    aimg = Image.newPAImage("out", "OBITTEST", "IMAGE", 1, 1, False, err)
    Image.PCopy(fimg, aimg, err)
    OErr.printErrMsg(err, "FITS -> AIPS copy failed")
    back = Image.newPAImage("back", "OBITTEST", "IMAGE", 1, 1, True, err)
    OErr.printErrMsg(err, "AIPS image could not be reopened")
    nx = back.Desc.Dict["inaxes"][:2]
    if nx != fimg.Desc.Dict["inaxes"][:2]:
        return "FAIL", f"size mismatch after AIPS round trip: {nx}"
    cat = [f for f in os.listdir(s["aips"]) if f.startswith("CA")]
    return f"FITS -> AIPS -> read back OK ({nx[0]}x{nx[1]}, catalog {cat[0] if cat else '?'})"


FAKE_VIEWER = r'''
import sys
from xmlrpc.server import SimpleXMLRPCServer
port, log = int(sys.argv[1]), sys.argv[2]
class H:
    def _dispatch(self, method, params):
        with open(log, "a") as f: f.write(method + "\n")
        return {"Status": {"code": 0, "reason": "OK"},
                "Result": "ObitView" if method == "ping" else "OK"}
srv = SimpleXMLRPCServer(("127.0.0.1", port), logRequests=False, allow_none=True)
srv.register_instance(H())
srv.serve_forever()
'''


@check("rpc-client")
def t_rpc():
    import ODisplay, OErr, Image
    s = obit_system(); err = s["err"]
    port = free_port(); log = os.path.join(WORK, "rpc_methods.txt")
    # Separate process: PImage holds the GIL while waiting for the reply.
    srv = subprocess.Popen([sys.executable, "-c", FAKE_VIEWER, str(port), log])
    try:
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close(); break
            except OSError:
                time.sleep(0.1)
        img = Image.newPFImage("rpc", "HGeomTestIn.fits.gz", 1, True, err)
        disp = ODisplay.ODisplay("ObitView", f"http://localhost:{port}/RPC2", err)
        ODisplay.PImage(disp, img, err)
        del disp
        OErr.PClear(err)
        time.sleep(0.3)
    finally:
        srv.terminate(); srv.wait(5)
    methods = open(log).read().split() if os.path.exists(log) else []
    if not methods:
        return "FAIL", "libObit never connected to the XML-RPC server"
    if methods == ["ping"]:
        return "FAIL", ("ping sent but the reply was rejected "
                        "(the 'Display unavailable' bug; check build-xmlrpc.sh patch 5)")
    return f"libObit XML-RPC client OK (methods: {', '.join(methods)})"


class ALMAAbsInput(ctypes.Structure):
    _fields_ = [("antno", ctypes.c_size_t), ("TObs", ctypes.c_double * 4),
                ("el", ctypes.c_double), ("time", ctypes.c_double),
                ("state", ctypes.c_size_t), ("source", ctypes.c_size_t)]


class ALMARes_Basic(ctypes.Structure):
    _fields_ = [("ev", ctypes.c_double), ("c", ctypes.c_double), ("c_err", ctypes.c_double),
                ("dTdL", ctypes.c_double * 4), ("dTdL_err", ctypes.c_double * 4)]


@check("wvr")
def t_wvr():
    libs = glob.glob(os.path.join(WVR_LIB, "libair_cbind*.dylib" if DARWIN else "libair_cbind.so*"))
    if not libs:
        return "FAIL", f"libair_cbind not found in {WVR_LIB} (run pixi run build-wvr)"
    lib = ctypes.CDLL(sorted(libs, key=len)[0])
    lib.almaabs_ret.argtypes = [ctypes.POINTER(ALMAAbsInput), ctypes.c_size_t,
                                ctypes.POINTER(ALMARes_Basic)]
    inp = ALMAAbsInput(0, (ctypes.c_double * 4)(150.0, 100.0, 60.0, 35.0), 0.9, 0.0, 0, 0)
    out = ALMARes_Basic()
    lib.almaabs_ret(ctypes.byref(inp), 1, ctypes.byref(out))
    d = list(out.dTdL)
    # Water-vapour line: sensitivity falls from channel 1 (line centre) outward.
    if not all(x > 0 for x in d) or not (d[0] > d[1] > d[2] > d[3]):
        return "FAIL", f"implausible dT/dL {['%.2f' % x for x in d]}"
    return "almaabs_ret dT/dL = " + ", ".join("%.1f" % x for x in d) + " K/mm"


@check("wvrcal")
def t_wvrcal():
    exe = os.path.join(OBIT_BIN, "WVRCal")
    if not os.path.exists(exe):
        return "FAIL", "WVRCal not built"
    deps = sh(["otool", "-L", exe] if DARWIN else ["ldd", exe]).stdout
    if "libair_cbind" not in deps:
        return "FAIL", "WVRCal is not linked against libair (built without WVR?)"
    missing = unresolved_libs(exe)
    if missing:
        return "FAIL", "unresolved: " + " ".join(missing)
    return "WVRCal linked against libair_cbind"


@check("obittalk")
def t_obittalk():
    done = []
    for w in ("ObitTalk", "ObitTalk3"):
        exe = shutil.which(w) or os.path.join(SRC_BIN, w)
        if not os.path.exists(exe):
            return "FAIL", f"{w} not found (run pixi run build-obittalk)"
        r = sh([exe], input="0\n", timeout=60, cwd=WORK)
        text = r.stdout + r.stderr
        if "Traceback" in text or "not found" in text:
            return "FAIL", f"{w}: " + text.strip().splitlines()[-1][:120]
        done.append(w)
    return " and ".join(done) + " start and exit cleanly"


@check("obitview")
def t_obitview():
    exe = shutil.which("ObitView") or os.path.join(SRC_BIN, "ObitView")
    if not os.path.exists(exe):
        return "SKIP", "ObitView not built (pixi run build-obitview)"
    missing = unresolved_libs(exe)
    if missing:
        return "FAIL", "unresolved libraries: " + " ".join(missing)
    return "ObitView present; shared libraries resolve"


@check("viewer")
def t_viewer():
    if not WITH_VIEWER:
        return "SKIP", "live ObitView test: add --viewer (needs a display)"
    import xmlrpc.client, ODisplay, OErr, Image
    exe = shutil.which("ObitView") or os.path.join(SRC_BIN, "ObitView")
    s = obit_system(); err = s["err"]
    viewer = subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                xmlrpc.client.ServerProxy("http://127.0.0.1:8765/RPC2").ping(42); break
            except Exception:
                if viewer.poll() is not None:
                    return "FAIL", f"ObitView exited (status {viewer.returncode}); is a display available?"
                time.sleep(0.2)
        else:
            return "FAIL", "ObitView did not answer on port 8765"
        img = Image.newPFImage("view", "HGeomTestIn.fits.gz", 1, True, err)
        disp = ODisplay.ODisplay("ObitView", "http://localhost:8765/RPC2", err)
        ODisplay.PImage(disp, img, err)
        bad = OErr.PIsErr(err)
        OErr.PClear(err)
        del disp
        if bad:
            return "FAIL", "ODisplay.PImage reported an error"
        time.sleep(2)   # leave the image visible briefly
        return "ObitView started and displayed an image over XML-RPC"
    finally:
        viewer.terminate()
        try:
            viewer.wait(5)
        except subprocess.TimeoutExpired:
            viewer.kill()


# ---------------------------------------------------------------------------
def main():
    print(f"obit-dev smoke tests  ({platform.system()} {platform.machine()}, "
          f"python {platform.python_version()})")
    print(f"  OBIT = {OBIT}")
    for t in (t_python, t_tasks, t_task_run, t_aips, t_rpc, t_wvr, t_wvrcal,
              t_obittalk, t_obitview, t_viewer):
        t()
    if _obit_sys:
        import OSystem
        OSystem.Shutdown(_obit_sys["sys"])
    n = {s: sum(1 for r in results if r[1] == s) for s in ("PASS", "FAIL", "SKIP")}
    print(f"\n{n['PASS']} passed, {n['FAIL']} failed, {n['SKIP']} skipped")
    if n["FAIL"] == 0:
        shutil.rmtree(WORK, ignore_errors=True)
    else:
        print(f"scratch files kept in {WORK}")
    sys.exit(1 if n["FAIL"] else 0)


if __name__ == "__main__":
    main()
