#!/usr/bin/env python3
"""Mock of the KOReader "pebbleturner" plugin, for testing the Pebble app
in the emulator without an e-reader.

    python3 mock_reader.py [port]        (default 8765)

Supports the same endpoints and JSON as the real plugin, including the
"v" state version and the /wait long poll. Test helpers:

    /touch?d=1     turn the page on the "e-reader" (not via the watch); d<0 goes back
    /close         simulate the file browser (no book open)
    /setbat?v=100  set the battery level
"""
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

CHAPTERS = [  # (first page, title)
    (1, "Prologue"),
    (9, "Chapter 1: The Long Road North"),
    (41, "Chapter 2: A Lantern in the Fog"),
    (88, "Chapter 3: What the River Remembers"),
    (140, "Epilogue"),
]
TOTAL = 152
state = {"page": 42, "reader": True, "light": True, "bat": 78}
version = [int(time.time())]
changed = threading.Condition()


def bump():
    """Call with `changed` held."""
    version[0] += 1
    changed.notify_all()


def chapter_of(page):
    idx = 0
    for i, (start, _) in enumerate(CHAPTERS):
        if page >= start:
            idx = i
    return idx


def status():
    st = {"ok": True, "reader": state["reader"], "bat": state["bat"], "light": state["light"],
          "v": version[0]}
    if state["reader"]:
        p = state["page"]
        i = chapter_of(p)
        nxt = CHAPTERS[i + 1][0] if i + 1 < len(CHAPTERS) else TOTAL + 1
        st.update(page=p, total=TOTAL, pct=round(p * 100 / TOTAL),
                  chapter=CHAPTERS[i][1], left=nxt - p - 1,
                  title="The Cartographer's Daughter")
    return st


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)

        def qint(key, default):
            try:
                return int(q.get(key, [default])[0])
            except ValueError:
                return default
        n = max(1, min(20, qint("n", 1)))
        path = u.path.rstrip("/")
        st = None
        with changed:
            if path == "/wait":
                t = max(1, min(60, qint("t", 25)))
                v = qint("v", -1)
                deadline = time.monotonic() + t
                while version[0] == v:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        break
                    changed.wait(left)
            elif path in ("/next", "/prev", "/nextch", "/prevch") and not state["reader"]:
                st = status(); st.update(ok=False, err="No book open")
            elif path == "/next":
                state["page"] = min(TOTAL, state["page"] + n); bump()
            elif path == "/prev":
                state["page"] = max(1, state["page"] - n); bump()
            elif path == "/nextch":
                i = chapter_of(state["page"])
                if i + 1 < len(CHAPTERS):
                    state["page"] = CHAPTERS[i + 1][0]
                bump()
            elif path == "/prevch":
                i = chapter_of(state["page"])
                state["page"] = CHAPTERS[max(0, i - 1)][0]; bump()
            elif path == "/light":
                state["light"] = not state["light"]; bump()
            elif path == "/open":
                state["reader"] = True; bump()
            elif path == "/close":  # test helper: simulate file browser
                state["reader"] = False; bump()
            elif path == "/touch":  # test helper: page turned on the e-reader itself
                if state["reader"]:
                    d = max(-20, min(20, qint("d", 1)))
                    state["page"] = max(1, min(TOTAL, state["page"] + d))
                bump()
            elif path == "/setbat":  # test helper: /setbat?v=100
                state["bat"] = qint("v", 100); bump()
            elif path not in ("", "/status", "/ping"):
                st = status(); st.update(ok=False, err="Unknown command")
            body = json.dumps(st or status()).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        sys.stderr.write("mock-reader: %s\n" % (fmt % args))


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    print("mock reader on port", port, flush=True)
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    srv.serve_forever()
