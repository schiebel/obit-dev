#!/usr/bin/env python
"""
obit_rpc_probe.py -- find out why Obit's own XML-RPC client (libObit ->
xmlrpc-c -> libcurl) reports "Display unavailable" when ObitView itself is
answering pings from other clients.

Run after `source setup.sh`, from any directory.  ObitView does NOT need to be
running for tests B and C; test A uses it if it is.

  A. curl CLI -> ObitView :8765          (is libcurl + abyss compatible at all?)
  B. Obit client -> fake server :8766    (what, if anything, does Obit send?)
  C. same, but the fake server replies exactly like ObitView

Requires: test image found via $OBIT (set by setup.sh).
"""
import os, sys, socket, threading, subprocess, time, xmlrpc.client

PORT = 8766
SEEN_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"), "obit_rpc_probe_seen.txt")
SERVE_MODE = len(sys.argv) > 1 and sys.argv[1] == "--serve"
OBIT = os.environ.get("OBIT") or ("" if SERVE_MODE else sys.exit("$OBIT is not set -- source setup.sh first"))
TESTIMG_DIR = os.path.join(OBIT, "testData")
log_lock = threading.Lock()
seen = []


def banner(s):
    print("\n" + "=" * 70 + "\n" + s + "\n" + "=" * 70, flush=True)


if not SERVE_MODE:
  # ---------------------------------------------------------------------------
  banner("A. curl CLI -> ObitView on 127.0.0.1:8765")
  body = xmlrpc.client.dumps((42,), "ping")
  try:
      r = subprocess.run(["curl", "-sS", "-m", "5", "-H", "Content-Type: text/xml",
                          "--data-binary", body, "http://127.0.0.1:8765/RPC2"],
                         capture_output=True, text=True)
      print("  rc =", r.returncode)
      print("  stdout:", r.stdout.strip()[:400] or "(empty)")
      if r.stderr.strip():
          print("  stderr:", r.stderr.strip())
  except FileNotFoundError:
      print("  curl CLI not on PATH; skipped")


# ---------------------------------------------------------------------------
def handle(conn, addr):
    conn.settimeout(5)
    data = b""
    try:
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
        if not data:          # readiness probe from the parent: ignore quietly
            return
        head, _, rest = data.partition(b"\r\n\r\n")
        headers = head.decode("latin-1", "replace")
        if "expect: 100-continue" in headers.lower():
            conn.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
        clen = 0
        for line in headers.split("\r\n"):
            if line.lower().startswith("content-length:"):
                clen = int(line.split(":", 1)[1])
        while len(rest) < clen:
            chunk = conn.recv(65536)
            if not chunk:
                break
            rest += chunk
        with log_lock:
            print(f"\n  --- connection from {addr} ---")
            print("  " + headers.replace("\r\n", "\n  "))
            print("  [body]", rest[:600].decode("utf-8", "replace").replace("\n", " "))
        try:
            (params, method) = xmlrpc.client.loads(rest)
        except Exception as e:
            method = None
            with log_lock:
                print(f"  !! body is NOT valid XML-RPC: {e!r}")
        with open(SEEN_FILE, "a") as f:
            f.write(f"{method}\n")
        if method == "ping":
            result = {"Status": {"code": 0, "reason": "OK"}, "Result": "ObitView"}
        else:
            result = {"Status": {"code": 0, "reason": "OK"}, "Result": "OK"}
        payload = xmlrpc.client.dumps((result,), methodresponse=True).encode()
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/xml\r\n"
                     + f"Content-Length: {len(payload)}\r\nConnection: close\r\n\r\n".encode()
                     + payload)
    except Exception as e:
        with log_lock:
            print(f"  !! listener error: {e!r}")
    finally:
        conn.close()


def serve():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", PORT))
    s.listen(5)
    while True:
        c, a = s.accept()
        threading.Thread(target=handle, args=(c, a), daemon=True).start()


if SERVE_MODE:
    serve()            # runs forever; parent kills us
    sys.exit(0)

# Fake server MUST be a separate process: PImage is a C call that holds the
# GIL while it waits for the reply, so an in-process thread could never answer.
server_proc = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), "--serve"])
import atexit; atexit.register(server_proc.terminate)   # never leave the fake server behind
for _ in range(50):
    try:
        socket.create_connection(("127.0.0.1", PORT), timeout=0.2).close(); break
    except OSError:
        time.sleep(0.1)

# sanity: the fake server answers the stdlib client
print("\n  fake-server self-test:",
      xmlrpc.client.ServerProxy(f"http://127.0.0.1:{PORT}/RPC2").ping(42), flush=True)
time.sleep(0.2)
open(SEEN_FILE, "w").close()       # reset the method log

# ---------------------------------------------------------------------------
banner(f"B/C. Obit ODisplay -> fake server 127.0.0.1:{PORT}")
import OErr, OSystem, Image, ODisplay

err = OErr.OErr()
import tempfile
adir = tempfile.mkdtemp(prefix="obitprobe_DA01_")
ObitSys = OSystem.OSystem("Probe", 1, 100, 1, [adir + "/"], 1, [TESTIMG_DIR + "/"], True, False, err)
OErr.printErrMsg(err, "OSystem startup failed")
img = Image.newPFImage("probe", "HGeomTestIn.fits.gz", 1, True, err)   # 64x64, tiny
OErr.printErrMsg(err, "open test image failed")

disp = ODisplay.ODisplay("ObitView", f"http://127.0.0.1:{PORT}/RPC2", err)
OErr.printErr(err); OErr.PClear(err)
print("  ODisplay created; calling PImage ...", flush=True)
ODisplay.PImage(disp, img, err)
time.sleep(0.5)
OErr.printErr(err); OErr.PClear(err)

time.sleep(0.5)
seen = [None if l.strip() == "None" else l.strip() for l in open(SEEN_FILE) if l.strip()]
server_proc.terminate()
banner("Verdict")
if not seen:
    print("  Obit's client NEVER CONNECTED.  The failure is inside libObit's\n"
          "  xmlrpc-c/libcurl transport (no HTTP request left the process).")
elif seen[0] is None:
    print("  Obit connected but sent a malformed request -> xmlrpc-c serialization\n"
          "  problem (look at the [body] above).")
elif seen == ["ping"]:
    print("  Obit sent a valid ping but did not accept the (ObitView-identical) reply\n"
          "  -> response parsing problem in libObit/xmlrpc-c.")
else:
    print(f"  Obit talked fine to the fake server (methods: {seen}).  So the client works;\n"
          "  the difference is in what ObitView's abyss server returns to libcurl.")

OSystem.Shutdown(ObitSys)
