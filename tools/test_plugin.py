"""Run the KOReader plugin's HTTP server outside KOReader and exercise it.

    uv run --with lupa python tools/test_plugin.py

KOReader modules are stubbed; luasocket is emulated on top of Python sockets.
A fake reader (paging document with a TOC) receives the events.
"""
import json
import os
import socket
import threading
import time

try:  # KOReader runs LuaJIT; prefer it when lupa ships it
    from lupa.luajit21 import LuaRuntime
except ImportError:
    from lupa import LuaRuntime

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.join(HERE, "..", "koreader", "pebbleturner.koplugin", "main.lua")
PORT = 18765

# ---------------------------------------------------------------- luasocket shim
socks = {}
next_id = [1]


def _reg(s):
    i = next_id[0]
    next_id[0] += 1
    socks[i] = s
    return i


def py_bind(host, port):
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", int(port)))
    s.listen(16)
    s.setblocking(False)
    return _reg(s)


def py_accept(i):
    try:
        c, addr = socks[i].accept()
    except (BlockingIOError, OSError):
        return None
    c.setblocking(False)
    return _reg(c), addr[0]


def py_receive(i, n):
    try:
        data = socks[i].recv(int(n))
    except BlockingIOError:
        return None, "timeout", ""
    except OSError:
        return None, "closed", ""
    if data == b"":
        return None, "closed", ""
    return data.decode("latin-1"), None, None


def py_send(i, data):
    s = socks[i]
    s.setblocking(True)
    s.settimeout(0.2)
    try:
        s.sendall(data.encode("latin-1"))
        return len(data)
    except OSError:
        return None
    finally:
        s.setblocking(False)


def py_close(i):
    s = socks.pop(i, None)
    if s:
        s.close()


LUA_SOCKET = r"""
local py = ...
local M = {}
local mt = {}
mt.__index = mt
local function wrap(id, ip) return setmetatable({id = id, ip = ip}, mt) end
function M.bind(host, port) return wrap(py.bind(host, port)) end
function M.udp()
  return { setpeername = function() end, getsockname = function() return "192.168.1.42" end, close = function() end }
end
function mt:settimeout() end
function mt:setoption() return 1 end
function mt:getpeername() return self.ip end
function mt:accept()
  local id, ip = py.accept(self.id)
  if not id then return nil, "timeout" end
  return wrap(id, ip)
end
function mt:receive(n)
  local d, e, p = py.receive(self.id, n)
  return d, e, p
end
function mt:send(d) return py.send(self.id, d) end
function mt:close() py.close(self.id) end
return M
"""

STUBS = r"""
local socket_mod = ...
package.loaded["socket"] = socket_mod
calls = {}
package.loaded["device"] = {
  isKindle = function() return false end,
  hasFrontlight = function() return true end,
  getPowerDevice = function() return {
    getCapacity = function() return 81 end,
    isFrontlightOn = function() return light end,
    toggleFrontlight = function() light = not light; table.insert(calls, "light") end,
  } end,
}
light = true
package.loaded["ui/event"] = { new = function(_, name, arg) return {name = name, arg = arg} end }
package.loaded["logger"] = { dbg = function() end, info = function() end, warn = print, err = print }
package.loaded["ffi/util"] = { template = function(s, ...) local a = {...}; return (s:gsub("%%(%d)", function(i) return tostring(a[tonumber(i)]) end)) end }
package.loaded["ui/time"] = { now = function() return py_now() * 1e6 end, s = function(x) return x * 1e6 end }
zmqs = {}
activity = 0
standby_block = 0
package.loaded["ui/uimanager"] = {
  nextTick = function(_, f) f() end,
  insertZMQ = function(_, z) table.insert(zmqs, z) end,
  removeZMQ = function(_, z) for i, v in ipairs(zmqs) do if v == z then table.remove(zmqs, i) end end end,
  show = function() end,
  event_hook = { execute = function() activity = activity + 1 end },
  preventStandby = function() standby_block = standby_block + 1 end,
  allowStandby = function() standby_block = standby_block - 1 end,
}
package.loaded["ui/widget/container/widgetcontainer"] = {
  extend = function(self, o) o.__index = o; return setmetatable(o, {__index = self}) end,
}
G_reader_settings = { readSetting = function(_, k, d) d.port = PORT; return d end, saveSetting = function() end }

-- Fake reader: paging document, 300 pages, chapters every 20 pages.
fake_ui = {
  paging = { current_page = 10 },
  document = { getPageCount = function() return 300 end },
  doc_props = { display_title = "Test Book" },
  toc = {
    getTocTitleByPage = function(_, p) return "Chapter " .. (math.floor((p - 1) / 20) + 1) end,
    getChapterPagesLeft = function(_, p) return 20 - ((p - 1) % 20) - 1 end,
  },
  menu = { registerToMainMenu = function() end },
  handleEvent = function(self, ev)
    table.insert(calls, ev.name .. ":" .. tostring(ev.arg))
    local p = self.paging
    if ev.name == "GotoViewRel" then p.current_page = math.max(1, math.min(300, p.current_page + ev.arg))
    elseif ev.name == "GotoNextChapter" then p.current_page = math.floor((p.current_page - 1) / 20) * 20 + 21
    elseif ev.name == "GotoPrevChapter" then p.current_page = math.max(1, math.floor((p.current_page - 1) / 20) * 20 - 19) end
  end,
}
"""


def main():
    lua = LuaRuntime(unpack_returned_tuples=True)
    lua.globals().PORT = PORT
    lua.globals().py_now = time.monotonic  # wall clock (os.clock is CPU time on Linux)
    py = lua.table_from({"bind": py_bind, "accept": py_accept, "receive": py_receive,
                         "send": py_send, "close": py_close})
    sock_mod = lua.execute(LUA_SOCKET, py)
    lua.execute(STUBS, sock_mod)
    src = open(PLUGIN, encoding="utf-8").read()
    Plugin = lua.execute(src)
    inst = lua.eval("function(P) local o = setmetatable({ui = fake_ui}, P); o:init(); return o end")(Plugin)
    g = lua.globals()
    assert len(g.zmqs) == 1, "server not registered"
    assert g.standby_block == 1, "standby not prevented"
    poll = lua.eval("function() for _, z in ipairs(zmqs) do z:waitEvent() end end")

    lock = threading.Lock()
    stop = [False]

    def loop():  # emulate UIManager's 50 ms ZMQ polling
        while not stop[0]:
            with lock:
                poll()
            time.sleep(0.05)

    threading.Thread(target=loop, daemon=True).start()

    results = []

    def check(name, cond):
        results.append((name, bool(cond)))
        print(("PASS " if cond else "FAIL ") + name)

    import http.client
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=2)

    def get(path, c=conn):
        t0 = time.perf_counter()
        c.request("GET", path)
        r = c.getresponse()
        body = json.loads(r.read())
        return r, body, (time.perf_counter() - t0) * 1000

    r, st, ms = get("/status")
    check("status ok", r.status == 200 and st["ok"] and st["page"] == 10 and st["total"] == 300)
    check("status fields", st["chapter"] == "Chapter 1" and st["left"] == 10 and st["title"] == "Test Book" and st["bat"] == 81)
    sock_before = conn.sock
    r, st, ms = get("/next")
    check("next -> 11", st["page"] == 11)
    check("keep-alive reuses connection", conn.sock is sock_before)
    r, st, _ = get("/next?n=3")
    check("next n=3 -> 14", st["page"] == 14)
    r, st, _ = get("/prev?n=2")
    check("prev n=2 -> 12", st["page"] == 12)
    r, st, _ = get("/next?n=999")
    check("n clamped to 20 -> 32", st["page"] == 32)
    r, st, _ = get("/nextch")
    check("nextch -> 41", st["page"] == 41 and st["chapter"] == "Chapter 3")
    r, st, _ = get("/prevch")
    check("prevch -> 21", st["page"] == 21)
    r, st, _ = get("/light")
    check("light toggles off", st["light"] is False)
    r, st, _ = get("/bogus")
    check("unknown command", st["ok"] is False and st["err"] == "Unknown command")

    lat = [get("/next")[2] for _ in range(20)]
    lat.sort()
    print("latency ms (incl. up to 50 ms poll): median %.1f max %.1f" % (lat[10], lat[-1]))
    check("latency under 120 ms", lat[-1] < 120)

    # Pipelined requests in one packet
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(b"GET /next HTTP/1.1\r\nHost: x\r\n\r\nGET /next HTTP/1.1\r\nHost: x\r\n\r\n")
    time.sleep(0.3)
    data = s.recv(4096).decode()
    check("pipelined: two responses", data.count("HTTP/1.1 200") == 2)
    s.close()

    # Request split over several packets
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(b"GET /status HT")
    time.sleep(0.12)
    s.sendall(b"TP/1.1\r\nHost: x\r\n")
    time.sleep(0.12)
    s.sendall(b"Connection: close\r\n\r\n")
    time.sleep(0.3)
    data = s.recv(4096).decode()
    check("split request handled + Connection: close", "200 OK" in data and "Connection: close" in data)
    s.close()

    # Garbage must not crash the server
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(b"\x00\x01garbage\r\n\r\n")
    time.sleep(0.2)
    s.close()
    r, st, _ = get("/status", http.client.HTTPConnection("127.0.0.1", PORT, timeout=2))
    check("survives garbage", st["ok"])

    check("activity hook fired", g.activity > 20)

    # ------------------------------------------------------------ live updates
    r, st, _ = get("/status")
    check("status has v", isinstance(st.get("v"), int))
    v0 = st["v"]
    r, st, _ = get("/next")
    check("v changes on /next", st["v"] != v0)

    def wait_conn():
        return http.client.HTTPConnection("127.0.0.1", PORT, timeout=70)

    # stale v -> immediate answer
    r, st, ms = get("/wait?v=%d&t=25" % v0, wait_conn())
    check("wait with stale v returns at once (%.0f ms)" % ms, ms < 150 and st["ok"] and st["v"] != v0)

    def start_wait(v, t=25):
        """Fire a /wait in a thread; returns (thread, box)."""
        box = {}

        def run():
            c = wait_conn()
            t0 = time.perf_counter()
            c.request("GET", "/wait?v=%d&t=%d" % (v, t))
            resp = c.getresponse()
            box["body"] = json.loads(resp.read())
            box["t"] = time.perf_counter()
            box["elapsed"] = box["t"] - t0
            c.close()
        th = threading.Thread(target=run, daemon=True)
        th.start()
        return th, box

    # current v -> parks; /next on another connection wakes it
    r, st, _ = get("/status")
    v1, page1 = st["v"], st["page"]
    th, box = start_wait(v1)
    time.sleep(0.4)
    check("wait with current v blocks", "body" not in box)
    t_turn = time.perf_counter()
    r, st, _ = get("/next")
    th.join(3)
    lag = (box.get("t", 99) - t_turn) * 1000
    check("wait returns after /next (%.0f ms after)" % lag,
          "body" in box and box["body"]["page"] == page1 + 1 and lag < 150)

    # touch page turn on the e-reader: KOReader broadcasts PageUpdate
    r, st, _ = get("/status")
    v2, page2 = st["v"], st["page"]
    act_before = g.activity
    th, box = start_wait(v2)
    time.sleep(0.4)
    check("wait still parked before touch", "body" not in box)
    check("parked wait does not fire activity hook", g.activity == act_before)
    with lock:
        lua.execute("fake_ui.paging.current_page = fake_ui.paging.current_page + 1")
        lua.eval("function(o) o:onPageUpdate(fake_ui.paging.current_page) end")(inst)
    t_turn = time.perf_counter()
    th.join(3)
    lag = (box.get("t", 99) - t_turn) * 1000
    check("wait returns after touch turn (%.0f ms after)" % lag,
          "body" in box and box["body"]["page"] == page2 + 1 and lag < 150)
    check("answered wait did not fire activity hook", g.activity == act_before)

    # rolling documents send PosUpdate instead
    r, st, _ = get("/status")
    th, box = start_wait(st["v"])
    time.sleep(0.2)
    with lock:
        lua.eval("function(o) o:onPosUpdate(123) end")(inst)
    th.join(3)
    check("PosUpdate wakes wait", "body" in box)

    # timeout -> current status after t seconds
    r, st, _ = get("/status")
    th, box = start_wait(st["v"], t=1)
    th.join(5)
    el = box.get("elapsed", 99)
    check("wait times out after t=1 (%.2f s)" % el,
          "body" in box and 0.9 <= el < 1.4 and box["body"]["v"] == st["v"] and box["body"]["page"] == st["page"])

    # pipelined request behind a parked wait is answered only after it
    r, st, _ = get("/status")
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(("GET /wait?v=%d&t=1 HTTP/1.1\r\nHost: x\r\n\r\n"
               "GET /status HTTP/1.1\r\nHost: x\r\n\r\n" % st["v"]).encode())
    time.sleep(0.4)
    s.settimeout(0.05)
    try:
        early = s.recv(4096)
    except socket.timeout:
        early = b""
    s.settimeout(3)
    time.sleep(1.0)
    late = s.recv(8192).decode()
    check("pipelined request waits behind parked wait",
          early == b"" and late.count("HTTP/1.1 200") == 2)
    s.close()

    # a parked client that hangs up is dropped
    r, st, _ = get("/status")
    s = socket.create_connection(("127.0.0.1", PORT))
    s.sendall(("GET /wait?v=%d&t=30 HTTP/1.1\r\nHost: x\r\n\r\n" % st["v"]).encode())
    time.sleep(0.2)
    with lock:
        n_before = lua.eval("#zmqs[1].clients")
    s.close()
    time.sleep(0.2)
    with lock:
        n_after = lua.eval("#zmqs[1].clients")
    check("closed parked client is dropped", n_after == n_before - 1)

    # No book open
    with lock:
        lua.execute("fake_ui.document = nil")
    r, st, _ = get("/next", http.client.HTTPConnection("127.0.0.1", PORT, timeout=2))
    check("no book -> error", st["ok"] is False and st["reader"] is False and st["err"] == "No book open")

    stop[0] = True
    with lock:
        lua.eval("function(P) P.stopServer() end")(Plugin)
    check("server stopped", len(g.zmqs) == 0)
    check("standby allowed again", g.standby_block == 0)

    failed = [n for n, ok in results if not ok]
    print("\n%d/%d passed" % (len(results) - len(failed), len(results)))
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
