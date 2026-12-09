--[[
Pebble page turner for KOReader.

A tiny, non-blocking HTTP/1.1 server (with keep-alive) that lets a Pebble
watch (via PebbleKit JS on the phone) turn pages.

    GET /next?n=1   GET /prev?n=1   GET /nextch   GET /prevch
    GET /light      GET /open       GET /status   GET /ping
    GET /wait?v=N&t=25   (long poll, see below)

Every response is a small JSON status object, e.g.
    {"ok":true,"reader":true,"page":12,"total":300,"pct":4,
     "chapter":"Chapter 3","left":5,"title":"Book","light":true,"bat":80,
     "v":1733750000}

"v" is a state version that changes whenever the reading position, the open
book or the frontlight changes (also when you turn pages on the e-reader
itself). /wait answers at once if v differs from the current version;
otherwise it holds the request until the version changes or t seconds
(1-60, default 25) pass. This gives the watch live updates.

Why not the HTTP inspector? It opens a new TCP connection per request, blocks
up to 10 ms per poll and returns no reading state. This server never waits for input,
reuses connections (TCP_NODELAY), responds before the e-ink refresh, and keeps
the autosuspend timer alive while you read with the watch.
--]]

local Device = require("device")
local Event = require("ui/event")
local UIManager = require("ui/uimanager")
local WidgetContainer = require("ui/widget/container/widgetcontainer")
local logger = require("logger")
local socket = require("socket")
local time = require("ui/time")
local T = require("ffi/util").template

local SETTINGS_KEY = "pebbleturner"
local DEFAULT_PORT = 8765
local MAX_CLIENTS = 8
local IDLE_CLOSE = time.s(120)   -- close idle keep-alive connections
local MAX_REQUEST = 8192         -- bytes; anything larger is nonsense for us

local settings = G_reader_settings:readSetting(SETTINGS_KEY, {
    enabled = true,
    port = DEFAULT_PORT,
    keep_awake = true,
})

---------------------------------------------------------------------------
-- Tiny JSON encoder (flat objects only)
---------------------------------------------------------------------------
local function jsonString(s)
    s = tostring(s)
    s = s:gsub('[%c"\\]', function(c)
        if c == '"' then return '\\"'
        elseif c == "\\" then return "\\\\"
        elseif c == "\n" then return "\\n"
        elseif c == "\r" then return "\\r"
        elseif c == "\t" then return "\\t"
        else return string.format("\\u%04x", c:byte()) end
    end)
    return '"' .. s .. '"'
end

local function jsonEncode(t)
    local parts = {}
    for k, v in pairs(t) do
        local tv = type(v)
        local enc
        if tv == "boolean" then enc = v and "true" or "false"
        elseif tv == "number" then
            enc = (v == math.floor(v)) and string.format("%d", v) or string.format("%.3f", v)
        elseif tv == "string" then enc = jsonString(v)
        end
        if enc then parts[#parts + 1] = jsonString(k) .. ":" .. enc end
    end
    return "{" .. table.concat(parts, ",") .. "}"
end

-- Cut a UTF-8 string to at most max_bytes without splitting a character.
local function utf8Cut(s, max_bytes)
    if not s or #s <= max_bytes then return s end
    local cut = max_bytes
    while cut > 0 do
        local b = s:byte(cut + 1)
        if not b or b < 0x80 or b >= 0xC0 then break end
        cut = cut - 1
    end
    return s:sub(1, cut) .. "…"
end

---------------------------------------------------------------------------
-- State version (module-level: plugin instances come and go with ReaderUI)
---------------------------------------------------------------------------
-- Start from the clock so a restarted KOReader does not reuse an old value.
local state_version = os.time()

local function bumpVersion()
    state_version = state_version + 1
end

-- Strict query parsing: "key=" must start the query or follow "&".
local function queryNum(query, key)
    return tonumber(("&" .. (query or "")):match("&" .. key .. "=(%-?%d+)"))
end

local WAIT_DEFAULT, WAIT_MIN, WAIT_MAX = 25, 1, 60

---------------------------------------------------------------------------
-- Non-blocking keep-alive HTTP server (registered as a UIManager "ZMQ")
---------------------------------------------------------------------------
local Server = {}
Server.__index = Server

function Server.new(port, handler)
    return setmetatable({ port = port, handler = handler, clients = {} }, Server)
end

function Server:start()
    local sock, err = socket.bind("*", self.port)
    if not sock then return false, err end
    sock:settimeout(0)
    self.sock = sock
    return true
end

function Server:stop()
    for _, c in ipairs(self.clients) do pcall(c.sock.close, c.sock) end
    self.clients = {}
    if self.sock then
        pcall(self.sock.close, self.sock)
        self.sock = nil
    end
end

function Server:_drop(i)
    pcall(self.clients[i].sock.close, self.clients[i].sock)
    table.remove(self.clients, i)
end

-- Run the handler and send the response. Returns false if the connection
-- must be closed.
function Server:_respond(c, path, query, keep_alive)
    local ok, result = pcall(self.handler, path, query, c.ip)
    local status, body
    if ok then
        status, body = "200 OK", jsonEncode(result)
    else
        logger.warn("PebbleTurner: handler error:", result)
        status, body = "500 Internal Server Error", jsonEncode({ ok = false, err = "intern" })
    end
    return self:_send(c, status, body, keep_alive)
end

function Server:_send(c, status, body, keep_alive)
    local resp = table.concat({
        "HTTP/1.1 ", status, "\r\n",
        "Content-Type: application/json; charset=utf-8\r\n",
        "Cache-Control: no-store\r\n",
        "Access-Control-Allow-Origin: *\r\n",
        "Connection: ", keep_alive and "keep-alive" or "close", "\r\n",
        "Content-Length: ", #body, "\r\n\r\n", body,
    })
    -- Responses are tiny; a short blocking send is fine.
    c.sock:settimeout(0.2)
    local sent = c.sock:send(resp)
    c.sock:settimeout(0)
    return sent ~= nil and keep_alive
end

-- Parse as many complete requests as are in the buffer.
-- Returns false if the connection must be closed.
-- A /wait request whose version is current parks the connection (c.park);
-- nothing more is read from the buffer until it has been answered.
function Server:_process(c)
    while not c.park do
        local head_end = c.buf:find("\r\n\r\n", 1, true)
        if not head_end then
            return #c.buf <= MAX_REQUEST
        end
        local head = c.buf:sub(1, head_end - 1)
        local method, target, version = head:match("^(%u+) (%S+) HTTP/(%d%.%d)")
        if not method then return false end
        local lower = head:lower()
        local body_len = tonumber(lower:match("\r\ncontent%-length:%s*(%d+)")) or 0
        if #c.buf < head_end + 3 + body_len then
            return #c.buf <= MAX_REQUEST -- wait for the body
        end
        c.buf = c.buf:sub(head_end + 4 + body_len)

        local keep_alive
        if version == "1.0" then
            keep_alive = lower:find("\r\nconnection:%s*keep%-alive") ~= nil
        else
            keep_alive = lower:find("\r\nconnection:%s*close") == nil
        end

        local path, query = target:match("^([^?]*)%??(.*)$")
        path = path:gsub("/+$", "")
        query = query or ""
        local keep
        if method == "OPTIONS" then
            keep = self:_send(c, "204 No Content", "", keep_alive)
        elseif path == "/wait" and queryNum(query, "v") == state_version then
            local t = queryNum(query, "t") or WAIT_DEFAULT
            t = math.max(WAIT_MIN, math.min(WAIT_MAX, t))
            c.park = {
                v = state_version,
                deadline = time.now() + time.s(t),
                path = path, query = query, keep_alive = keep_alive,
            }
            keep = true
        else
            keep = self:_respond(c, path, query, keep_alive)
        end
        if not keep then return false end
    end
    return #c.buf <= MAX_REQUEST
end

-- Answer a parked /wait if the state changed or its time is up.
-- Returns false if the connection must be closed.
function Server:_checkPark(c, now)
    local p = c.park
    if state_version == p.v and now < p.deadline then return true end
    c.park = nil
    c.last = now
    if not self:_respond(c, p.path, p.query, p.keep_alive) then return false end
    return self:_process(c) -- pipelined requests that arrived meanwhile
end

-- Called by UIManager every loop iteration (at most every 50 ms).
-- Never blocks. Returns nil: actions are executed inline.
function Server:waitEvent()
    if not self.sock then return end
    local now = time.now()

    -- Accept all pending connections.
    while true do
        local client = self.sock:accept()
        if not client then break end
        if #self.clients >= MAX_CLIENTS then
            -- Drop the oldest connection, preferring one that is not parked.
            local victim = 1
            for i, c in ipairs(self.clients) do
                if not c.park then victim = i; break end
            end
            self:_drop(victim)
        end
        client:settimeout(0)
        client:setoption("tcp-nodelay", true)
        client:setoption("keepalive", true)
        local ip = client:getpeername()
        table.insert(self.clients, { sock = client, buf = "", last = now, ip = ip })
    end

    -- Read from all clients. Parked clients are read too (to notice when the
    -- phone hangs up), but their buffer is only processed after the answer.
    for i = #self.clients, 1, -1 do
        local c = self.clients[i]
        local data, err, partial = c.sock:receive(4096)
        local chunk = data or partial
        local keep = true
        if chunk and #chunk > 0 then
            c.buf = c.buf .. chunk
            c.last = now
            keep = self:_process(c)
        end
        local idle = not c.park and (now - c.last) > IDLE_CLOSE
        if err == "closed" or not keep or idle then
            self:_drop(i)
        end
    end

    -- Answer parked /wait requests whose state changed or timed out. Runs
    -- after the requests above, so a page turn made by /next (or by a touch
    -- since the previous loop) is reported in this same iteration.
    for i = #self.clients, 1, -1 do
        local c = self.clients[i]
        if c.park and not self:_checkPark(c, now) then
            self:_drop(i)
        end
    end
end

---------------------------------------------------------------------------
-- Kindle firewall (other devices have none)
---------------------------------------------------------------------------
local function firewall(open, port)
    if not Device:isKindle() then return end
    local rules = {
        string.format("INPUT -p tcp --dport %d -m conntrack --ctstate NEW,ESTABLISHED -j ACCEPT", port),
        string.format("OUTPUT -p tcp --sport %d -m conntrack --ctstate ESTABLISHED -j ACCEPT", port),
    }
    for _, rule in ipairs(rules) do
        -- Always remove first so we never stack duplicate rules.
        os.execute("iptables -D " .. rule .. " 2>/dev/null")
        if open then os.execute("iptables -I " .. rule) end
    end
end

local function localIp()
    local udp = socket.udp()
    if not udp then return nil end
    -- No packet is sent: connecting a UDP socket only selects a route.
    udp:setpeername("192.0.2.1", 9)
    local ip = udp:getsockname()
    udp:close()
    if ip == "0.0.0.0" then return nil end
    return ip
end

---------------------------------------------------------------------------
-- Plugin
---------------------------------------------------------------------------
-- The plugin is instantiated per ReaderUI / FileManager; the server is
-- module-level so it survives switching between them.
local server = nil
local active = nil -- the plugin instance whose self.ui receives commands

local PebbleTurner = WidgetContainer:extend{
    name = "pebbleturner",
    is_doc_only = false,
}

function PebbleTurner:init()
    active = self
    bumpVersion() -- a reader or the file manager just appeared
    self.ui.menu:registerToMainMenu(self)
    if settings.enabled and not server then
        UIManager:nextTick(function() PebbleTurner.startServer() end)
    end
end

function PebbleTurner:onCloseWidget()
    if active == self then active = nil end
    bumpVersion()
end

-- Live updates: these events also fire when pages are turned on the
-- e-reader itself. They only bump the version (cheap); the server answers
-- parked /wait requests in its next poll. Never return true here, or the
-- event would stop propagating to other modules.
function PebbleTurner:onPageUpdate() bumpVersion() end            -- paging docs (PDF, CBZ, ...)
function PebbleTurner:onPosUpdate() bumpVersion() end             -- rolling docs (EPUB, ...)
function PebbleTurner:onUpdatePos() bumpVersion() end             -- re-layout (total may change)
function PebbleTurner:onReaderReady() bumpVersion() end
function PebbleTurner:onCloseDocument() bumpVersion() end
function PebbleTurner:onFrontlightStateChanged() bumpVersion() end
function PebbleTurner:onFrontlightTurnedOn() bumpVersion() end
function PebbleTurner:onFrontlightTurnedOff() bumpVersion() end

-- For tests and other plugins.
function PebbleTurner.getVersion() return state_version end
PebbleTurner.bumpVersion = bumpVersion

function PebbleTurner.startServer()
    if server then return true end
    local s = Server.new(settings.port, function(path, query, ip)
        return PebbleTurner.handle(path, query, ip)
    end)
    local ok, err = s:start()
    if not ok then
        logger.err("PebbleTurner: cannot bind port", settings.port, err)
        local InfoMessage = require("ui/widget/infomessage")
        UIManager:show(InfoMessage:new{
            text = T("Pebble page turner: cannot open port %1.\n\n%2", settings.port, tostring(err)),
        })
        return false
    end
    firewall(true, settings.port)
    server = s
    UIManager:insertZMQ(server)
    -- Kobo & co: standby freezes the CPU, so packets would go unanswered.
    UIManager:preventStandby()
    logger.info("PebbleTurner: listening on port", settings.port)
    return true
end

function PebbleTurner.stopServer()
    if not server then return end
    UIManager:removeZMQ(server)
    UIManager:allowStandby()
    server:stop()
    firewall(false, server.port)
    server = nil
    logger.info("PebbleTurner: stopped")
end

-- Sockets die with Wi-Fi during sleep; rebuild them on wake.
function PebbleTurner:onSuspend()
    if server then PebbleTurner.stopServer() end
end

function PebbleTurner:onResume()
    if settings.enabled and not server then
        UIManager:nextTick(function() PebbleTurner.startServer() end)
    end
end

-- No standby handlers: standby is prevented while the server runs.

function PebbleTurner:onExit()
    PebbleTurner.stopServer()
end

---------------------------------------------------------------------------
-- Request handling
---------------------------------------------------------------------------
local function queryInt(query, key, default, lo, hi)
    local v = tonumber(query:match("[?&]?" .. key .. "=(%-?%d+)"))
    if not v then return default end
    return math.max(lo, math.min(hi, v))
end

local function status(ui)
    local powerd = Device:getPowerDevice()
    local st = { ok = true, reader = false, v = state_version }
    if powerd then
        local okb, bat = pcall(powerd.getCapacity, powerd)
        if okb and bat then st.bat = bat end
        if Device:hasFrontlight() then
            local okl, on = pcall(powerd.isFrontlightOn, powerd)
            if okl then st.light = on and true or false end
        end
    end
    local doc = ui and ui.document
    if not doc then return st end
    st.reader = true

    local page
    if ui.paging then
        page = ui.paging.current_page
    elseif doc.getCurrentPage then
        page = doc:getCurrentPage()
    end
    local total = doc:getPageCount()
    if page and total and total > 0 then
        st.page, st.total = page, total
        st.pct = math.floor(page * 100 / total + 0.5)
        if ui.toc then
            local okc, chapter = pcall(ui.toc.getTocTitleByPage, ui.toc, page)
            if okc and chapter and chapter ~= "" then st.chapter = utf8Cut(chapter, 80) end
            local okl, left = pcall(ui.toc.getChapterPagesLeft, ui.toc, page)
            if okl and left then st.left = left end
        end
    end
    local props = ui.doc_props
    local title = props and (props.display_title or props.title)
    if title and title ~= "" then st.title = utf8Cut(title, 80) end
    return st
end

local READER_ACTIONS = {
    ["/next"]   = function(ui, q) ui:handleEvent(Event:new("GotoViewRel", queryInt(q, "n", 1, 1, 20))) end,
    ["/prev"]   = function(ui, q) ui:handleEvent(Event:new("GotoViewRel", -queryInt(q, "n", 1, 1, 20))) end,
    ["/nextch"] = function(ui) ui:handleEvent(Event:new("GotoNextChapter")) end,
    ["/prevch"] = function(ui) ui:handleEvent(Event:new("GotoPrevChapter")) end,
}

function PebbleTurner.handle(path, query, ip)
    local ui = active and active.ui
    path = path:gsub("/+$", "")
    if path == "/wait" then
        -- Background long poll: not user activity, or the device would
        -- never go to sleep.
        return status(ui)
    end
    if settings.keep_awake then
        -- Counts as user activity for autosuspend / screensaver timers.
        UIManager.event_hook:execute("InputEvent")
    end
    if path == "" or path == "/ping" or path == "/status" then
        return status(ui)
    end

    local action = READER_ACTIONS[path]
    if action then
        if not (ui and ui.document) then
            local st = status(ui)
            st.ok, st.err = false, "No book open"
            return st
        end
        action(ui, query)
        -- Usually PageUpdate/PosUpdate already did this; make sure.
        bumpVersion()
        -- The page is already changed in memory; the e-ink refresh follows
        -- after we answer, so the watch gets feedback immediately.
        return status(ui)
    elseif path == "/light" then
        if not Device:hasFrontlight() then
            local st = status(ui)
            st.ok, st.err = false, "No frontlight"
            return st
        end
        local powerd = Device:getPowerDevice()
        local was_on = powerd:isFrontlightOn()
        powerd:toggleFrontlight()
        bumpVersion()
        local st = status(ui)
        st.light = not was_on -- the toggle may ramp; report the target state
        return st
    elseif path == "/open" then
        if ui and not ui.document then
            UIManager:nextTick(function()
                if active and active.ui and not active.ui.document then
                    active.ui:handleEvent(Event:new("OpenLastDoc"))
                end
            end)
        end
        return status(ui)
    end
    local st = status(ui)
    st.ok, st.err = false, "Unknown command"
    return st
end

---------------------------------------------------------------------------
-- Menu (Settings → Network)
---------------------------------------------------------------------------
function PebbleTurner:addToMainMenu(menu_items)
    menu_items.pebbleturner = {
        text = "Pebble page turner",
        sorting_hint = "network",
        sub_item_table = {
            {
                text = "Enable Pebble page turner",
                checked_func = function() return server ~= nil end,
                keep_menu_open = true,
                callback = function(touchmenu_instance)
                    if server then
                        settings.enabled = false
                        PebbleTurner.stopServer()
                    else
                        settings.enabled = true
                        PebbleTurner.startServer()
                    end
                    G_reader_settings:saveSetting(SETTINGS_KEY, settings)
                    touchmenu_instance:updateItems()
                end,
            },
            {
                text_func = function()
                    if not server then return "Status: off" end
                    local ip = localIp()
                    if not ip then return "Status: on, but no Wi-Fi" end
                    return T("Address for the Pebble: %1  port %2", ip, settings.port)
                end,
                keep_menu_open = true,
                callback = function(touchmenu_instance)
                    touchmenu_instance:updateItems()
                end,
            },
            {
                text = "Keep device awake while in use",
                help_text = "Every Pebble button press counts as activity, so the device does not go to sleep while you read. Standby is always blocked while the server runs.",
                checked_func = function() return settings.keep_awake end,
                callback = function()
                    settings.keep_awake = not settings.keep_awake
                    G_reader_settings:saveSetting(SETTINGS_KEY, settings)
                end,
            },
            {
                text_func = function() return T("Port: %1", settings.port) end,
                keep_menu_open = true,
                callback = function(touchmenu_instance)
                    local InputDialog = require("ui/widget/inputdialog")
                    local dialog
                    dialog = InputDialog:new{
                        title = "Port (1024-65535)",
                        input = tostring(settings.port),
                        input_type = "number",
                        buttons = {{
                            { text = "Cancel", id = "close", callback = function() UIManager:close(dialog) end },
                            { text = "Save", is_enter_default = true, callback = function()
                                local port = tonumber(dialog:getInputText())
                                if port and port >= 1024 and port <= 65535 then
                                    local was_running = server ~= nil
                                    PebbleTurner.stopServer()
                                    settings.port = port
                                    G_reader_settings:saveSetting(SETTINGS_KEY, settings)
                                    if was_running then PebbleTurner.startServer() end
                                end
                                UIManager:close(dialog)
                                touchmenu_instance:updateItems()
                            end },
                        }},
                    }
                    UIManager:show(dialog)
                    dialog:onShowKeyboard()
                end,
            },
        },
    }
end

return PebbleTurner
