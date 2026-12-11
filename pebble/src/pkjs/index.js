/*
 * KOReader Page Turner - PebbleKit JS (runs on the phone)
 *
 * Watch --AppMessage--> this script --HTTP GET (Wi-Fi)--> KOReader plugin on the e-reader.
 *
 * Live updates: besides the command requests, one long poll (GET /wait) is
 * kept open. The e-reader answers it as soon as its state changes (also when
 * pages are turned on the e-reader itself); this script then pushes a status
 * message (CMD=0, SEQ=0) to the watch.
 */
var Clay = require('@rebble/clay');
var clayConfig = require('./config');
var clay = new Clay(clayConfig, null, { autoHandleEvents: false });

var messageKeys = require('message_keys');

/* Command codes: must match enum in src/c/main.c */
var CMD_STATUS = 0;
var CMD_NEXT = 1;
var CMD_PREV = 2;
var CMD_NEXTCH = 3;
var CMD_PREVCH = 4;
var CMD_LIGHT = 5;
var CMD_OPEN = 6;

var PATHS = {};
PATHS[CMD_STATUS] = '/status';
PATHS[CMD_NEXT] = '/next';
PATHS[CMD_PREV] = '/prev';
PATHS[CMD_NEXTCH] = '/nextch';
PATHS[CMD_PREVCH] = '/prevch';
PATHS[CMD_LIGHT] = '/light';
PATHS[CMD_OPEN] = '/open';

var DEFAULT_PORT = 8765;
var MAX_N = 20;
var TIMEOUT_FIRST_MS = 1500;
var TIMEOUT_RETRY_MS = 2500;
var MAX_STRING_BYTES = 80;
var WAIT_SECONDS = 25;              // server holds /wait this long at most
var WAIT_TIMEOUT_MS = 30000;        // XHR timeout for /wait (> WAIT_SECONDS)
var POLL_BACKOFF_MS = [2000, 5000, 15000];

var LS_IP = 'reader_ip';
var LS_PORT = 'reader_port';

var ERR_NO_IP = 'Set the e-reader IP in the app settings';
var ERR_UNREACHABLE = 'Reader unreachable';
var ERR_BAD_REPLY = 'Invalid reply from e-reader';

/* ------------------------------------------------------------------------ *
 * Settings
 * ------------------------------------------------------------------------ */
function sanitizeHost(value) {
  if (value === null || value === undefined) {
    return { host: '', port: null };
  }
  var s = String(value).trim();
  s = s.replace(/^[a-z]+:\/\//i, '');   // strip http://
  s = s.replace(/[\/?#].*$/, '');        // strip path / query
  var port = null;
  var m = s.match(/^([^:\[\]]+):(\d{1,5})$/);
  if (m) {
    s = m[1];
    port = parseInt(m[2], 10);
  }
  if (!/^[A-Za-z0-9.\-]+$/.test(s)) {
    s = '';
  }
  return { host: s, port: port };
}

function parsePort(value) {
  var p = parseInt(value, 10);
  if (isNaN(p) || p < 1 || p > 65535) {
    return DEFAULT_PORT;
  }
  return p;
}

function loadSettings() {
  var ip = localStorage.getItem(LS_IP);
  var port = localStorage.getItem(LS_PORT);
  if (!ip) {
    // Fall back to what Clay stored itself
    try {
      var clayStored = JSON.parse(localStorage.getItem('clay-settings')) || {};
      if (clayStored.ReaderIP) {
        ip = clayStored.ReaderIP;
      }
      if (!port && clayStored.ReaderPort) {
        port = clayStored.ReaderPort;
      }
    } catch (e) {
      // ignore
    }
  }
  var h = sanitizeHost(ip);
  return {
    host: h.host,
    port: h.port || parsePort(port)
  };
}

function saveSettings(host, port) {
  localStorage.setItem(LS_IP, host || '');
  localStorage.setItem(LS_PORT, String(port || DEFAULT_PORT));
}

/* ------------------------------------------------------------------------ *
 * String helpers
 * ------------------------------------------------------------------------ */
function cleanString(value) {
  if (value === null || value === undefined) {
    return '';
  }
  var s = String(value);
  s = s.replace(/[\u0000-\u001F\u007F-\u009F]/g, ' '); // control characters
  s = s.replace(/[\uD800-\uDFFF]/g, '');               // emoji etc.: not in Pebble fonts
  s = s.replace(/\s+/g, ' ').trim();
  return s;
}

function utf8Len(code) {
  if (code < 0x80) return 1;
  if (code < 0x800) return 2;
  return 3; // BMP only (surrogates were removed by cleanString)
}

/* Truncate to maxBytes of UTF-8 without cutting a character; adds "..." when shortened. */
function truncateUtf8(s, maxBytes) {
  var total = 0;
  var i;
  for (i = 0; i < s.length; i++) {
    total += utf8Len(s.charCodeAt(i));
  }
  if (total <= maxBytes) {
    return s;
  }
  var limit = maxBytes - 3;
  var bytes = 0;
  var out = '';
  for (i = 0; i < s.length; i++) {
    var len = utf8Len(s.charCodeAt(i));
    if (bytes + len > limit) {
      break;
    }
    out += s.charAt(i);
    bytes += len;
  }
  return out.replace(/\s+$/, '') + '...';
}

function safeString(value) {
  return truncateUtf8(cleanString(value), MAX_STRING_BYTES);
}

function toInt(value) {
  if (value === null || value === undefined || value === '') {
    return null;
  }
  var n = Number(value);
  if (!isFinite(n)) {
    return null;
  }
  n = Math.round(n);
  if (n > 2147483647) n = 2147483647;
  if (n < -2147483648) n = -2147483648;
  return n;
}

function translateError(err) {
  var e = cleanString(err);
  var map = {
    'no book open': 'No book open',
    'not in reader': 'No book open',
    'busy': 'E-reader is busy'
  };
  if (map[e.toLowerCase()]) {
    return map[e.toLowerCase()];
  }
  return e ? truncateUtf8(e, MAX_STRING_BYTES) : 'Failed';
}

/* ------------------------------------------------------------------------ *
 * Sending to the watch (sequential, retry once)
 * ------------------------------------------------------------------------ */
var outQueue = [];
var outBusy = false;

function sendToWatch(msg) {
  outQueue.push(msg);
  pumpOut();
}

function pumpOut() {
  if (outBusy || outQueue.length === 0) {
    return;
  }
  outBusy = true;
  var msg = outQueue[0];
  var tries = 0;

  function finish() {
    outQueue.shift();
    outBusy = false;
    pumpOut();
  }

  function attempt() {
    tries++;
    Pebble.sendAppMessage(msg, finish, function (e) {
      console.log('sendAppMessage failed (try ' + tries + '): ' + JSON.stringify(e));
      if (tries < 2) {
        setTimeout(attempt, 300);
      } else {
        finish();
      }
    });
  }
  attempt();
}

/* ------------------------------------------------------------------------ *
 * HTTP
 * ------------------------------------------------------------------------ */
/* Returns a function that cancels the request (the callback is then not called). */
function httpGetJson(url, timeoutMs, callback) {
  var done = false;
  var xhr = new XMLHttpRequest();

  var timer = setTimeout(function () {
    if (done) return;
    done = true;
    try { xhr.abort(); } catch (e) { /* ignore */ }
    callback('timeout', null);
  }, timeoutMs);

  function cancel() {
    if (done) return;
    done = true;
    clearTimeout(timer);
    try { xhr.abort(); } catch (e) { /* ignore */ }
  }

  xhr.onload = function () {
    if (done) return;
    done = true;
    clearTimeout(timer);
    var json = null;
    try {
      json = JSON.parse(xhr.responseText);
    } catch (e) {
      json = null;
    }
    if (json && typeof json === 'object') {
      callback(null, json);
    } else {
      callback('badreply', null);
    }
  };

  xhr.onerror = function () {
    if (done) return;
    done = true;
    clearTimeout(timer);
    callback('error', null);
  };

  try {
    xhr.open('GET', url, true);
    xhr.send();
  } catch (e) {
    if (!done) {
      done = true;
      clearTimeout(timer);
      callback('error', null);
    }
  }
  return cancel;
}

function buildUrl(settings, cmd, n) {
  var path = PATHS[cmd] || '/status';
  var url = 'http://' + settings.host + ':' + settings.port + path;
  if (cmd === CMD_NEXT || cmd === CMD_PREV) {
    url += '?n=' + Math.max(1, Math.min(MAX_N, n || 1));
  }
  return url;
}

/* Turn the e-reader JSON into an AppMessage for the watch */
function buildReply(item, json) {
  var msg = {
    CMD: item.cmd,
    SEQ: item.seq,
    OK: json.ok ? 1 : 0
  };

  var reader;
  if (json.reader !== undefined && json.reader !== null) {
    reader = !!json.reader;
  } else {
    reader = (json.page !== undefined && json.page !== null);
  }
  msg.READER = reader ? 1 : 0;

  var page = toInt(json.page);
  var total = toInt(json.total);
  var pct = toInt(json.pct);
  var left = toInt(json.left);
  var bat = toInt(json.bat);
  if (page !== null) msg.PAGE = page;
  if (total !== null) msg.TOTAL = total;
  if (pct === null && page !== null && total) {
    pct = Math.round(page * 100 / total);
  }
  if (pct !== null) msg.PCT = Math.max(0, Math.min(100, pct));
  if (left !== null && left >= 0) msg.LEFT = left;
  if (bat !== null) msg.BAT = Math.max(0, Math.min(100, bat));
  if (json.light !== undefined && json.light !== null) msg.LIGHT = json.light ? 1 : 0;

  var chapter = safeString(json.chapter);
  var title = safeString(json.title);
  if (chapter) msg.CHAPTER = chapter;
  if (title) msg.TITLE = title;

  if (!json.ok) {
    msg.ERR = translateError(json.err);
  }
  return msg;
}

function errorReply(item, text) {
  // No READER key: the watch treats this as "reader not reachable"
  return { CMD: item.cmd, SEQ: item.seq, OK: 0, ERR: text };
}

/* ------------------------------------------------------------------------ *
 * Request queue (sequential, coalescing consecutive next/prev)
 * ------------------------------------------------------------------------ */
var requestQueue = [];
var requestBusy = false;

function enqueueRequest(cmd, n, seq) {
  n = Math.max(1, Math.min(MAX_N, n || 1));
  var tail = requestQueue.length ? requestQueue[requestQueue.length - 1] : null;

  if (tail && (cmd === CMD_NEXT || cmd === CMD_PREV) && tail.cmd === cmd && tail.n + n <= MAX_N) {
    tail.n += n;
    tail.seq = Math.max(tail.seq, seq);
  } else if (cmd === CMD_STATUS && tail && tail.cmd === CMD_STATUS) {
    tail.seq = Math.max(tail.seq, seq);
  } else {
    requestQueue.push({ cmd: cmd, n: n, seq: seq });
  }
  processQueue();
}

function processQueue() {
  if (requestBusy || requestQueue.length === 0) {
    return;
  }
  requestBusy = true;
  var item = requestQueue.shift();

  function done(reply, json) {
    noteSent(reply);
    if (json) {
      noteCommandReply(json);
    }
    sendToWatch(reply);
    requestBusy = false;
    processQueue();
    if (json && numberOrNull(json.v) !== null) {
      startPolling(); // only plugins that report "v" support /wait
    }
    flushPendingPush();
  }

  var settings = loadSettings();
  if (!settings.host) {
    done(errorReply(item, ERR_NO_IP));
    return;
  }

  var url = buildUrl(settings, item.cmd, item.n);
  httpGetJson(url, TIMEOUT_FIRST_MS, function (err, json) {
    if (!err) {
      done(buildReply(item, json), json);
      return;
    }
    console.log('Request ' + url + ' failed: ' + err + ', retrying');

    // Retry once. After a *timeout* the e-reader may already have executed an
    // action (page turn, light toggle); repeating it would turn twice, so in
    // that case only ask for the status (the watch then shows the real page).
    var retryUrl = url;
    if (err === 'timeout' && item.cmd !== CMD_STATUS) {
      retryUrl = buildUrl(settings, CMD_STATUS, 1);
    }
    httpGetJson(retryUrl, TIMEOUT_RETRY_MS, function (err2, json2) {
      if (!err2) {
        done(buildReply(item, json2), json2);
      } else if (err2 === 'badreply') {
        done(errorReply(item, ERR_BAD_REPLY));
      } else {
        done(errorReply(item, ERR_UNREACHABLE));
      }
    });
  });
}

/* ------------------------------------------------------------------------ *
 * Live updates (long poll on /wait)
 *
 * Pushes carry CMD=0 and SEQ=0. The watch treats SEQ as "this answers my
 * commands up to SEQ"; 0 acknowledges nothing, so a push can never end the
 * optimistic display of a page turn that is still on its way. While a
 * command is pending the watch stores the pushed data but keeps showing
 * its optimistic page until the command's own reply arrives.
 * ------------------------------------------------------------------------ */
var lastV = null;          // newest state version seen (from any reply)
var lastCmdV = null;       // version in the newest command reply
var cmdReplyCount = 0;     // number of command replies received
var lastSentSig = null;    // what the watch was last told (see signature)
var pendingPush = null;    // poll result held back while a command runs

var pollRunning = false;   // loop active (in flight or waiting to retry)
var pollToken = null;      // identifies the poll in flight (null: none)
var pollCancel = null;     // cancels the XHR in flight
var pollTimer = null;      // retry / next-poll timer
var pollFailures = 0;

function numberOrNull(v) {
  return (typeof v === 'number' && isFinite(v)) ? v : null;
}

/* The fields that matter on the watch screen (battery alone is not worth a push). */
function signature(msg) {
  if (msg.READER === undefined) {
    return 'err';
  }
  return [msg.READER, msg.PAGE, msg.TOTAL, msg.CHAPTER, msg.TITLE, msg.LIGHT, msg.OK].join('|');
}

function noteSent(msg) {
  lastSentSig = signature(msg);
}

function noteCommandReply(json) {
  var v = numberOrNull(json.v);
  cmdReplyCount++;
  if (v !== null) {
    lastCmdV = v;
    // Replies on parallel connections can arrive out of order; never step
    // back (the poll itself always takes the server's value).
    if (lastV === null || v > lastV) {
      lastV = v;
    }
  }
}

/* json comes from /wait. stale: an older state than a command reply already sent. */
function pushIfChanged(json) {
  if (!json.ok) {
    return;
  }
  var msg = buildReply({ cmd: CMD_STATUS, seq: 0 }, json);
  var sig = signature(msg);
  if (sig === lastSentSig) {
    return;
  }
  lastSentSig = sig;
  sendToWatch(msg);
}

function handlePollResult(json, cmdCountAtStart) {
  var v = numberOrNull(json.v);
  // A command reply that arrived while this poll was open may be newer.
  if (cmdReplyCount !== cmdCountAtStart && v !== null && lastCmdV !== null && v < lastCmdV) {
    return;
  }
  if (requestBusy || requestQueue.length) {
    pendingPush = json; // the command reply goes first; decide afterwards
    return;
  }
  pushIfChanged(json);
}

function flushPendingPush() {
  if (!pendingPush || requestBusy || requestQueue.length) {
    return;
  }
  var json = pendingPush;
  pendingPush = null;
  var v = numberOrNull(json.v);
  if (v !== null && lastCmdV !== null && v < lastCmdV) {
    return; // the command reply that was just sent is newer
  }
  pushIfChanged(json);
}

function schedulePoll(delayMs) {
  if (pollTimer) {
    clearTimeout(pollTimer);
  }
  pollTimer = setTimeout(function () {
    pollTimer = null;
    pollOnce();
  }, delayMs);
}

function stopPolling() {
  pollRunning = false;
  pollToken = null;
  if (pollTimer) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
  if (pollCancel) {
    pollCancel();
    pollCancel = null;
  }
}

/* New address: drop the open poll and start over with a fresh version. */
function restartPolling() {
  stopPolling();
  lastV = null;
  lastCmdV = null;
  pendingPush = null;
}

function startPolling() {
  if (pollRunning) {
    return;
  }
  pollRunning = true;
  pollFailures = 0;
  schedulePoll(0);
}

function pollOnce() {
  if (!pollRunning || pollToken) {
    return; // stopped, or a poll is already in flight
  }
  var settings = loadSettings();
  if (!settings.host) {
    stopPolling();
    return;
  }
  var url = 'http://' + settings.host + ':' + settings.port + '/wait?v=' +
    (lastV === null ? -1 : lastV) + '&t=' + WAIT_SECONDS;
  var cmdCountAtStart = cmdReplyCount;
  var token = {};
  pollToken = token;
  var cancel = httpGetJson(url, WAIT_TIMEOUT_MS, function (err, json) {
    if (pollToken !== token) {
      return; // stopped or superseded
    }
    pollToken = null;
    pollCancel = null;
    if (err) {
      var delay = POLL_BACKOFF_MS[Math.min(pollFailures, POLL_BACKOFF_MS.length - 1)];
      pollFailures++;
      console.log('Live update poll failed: ' + err + ', retry in ' + delay + ' ms');
      schedulePoll(delay);
      return;
    }
    pollFailures = 0;
    var v = numberOrNull(json.v);
    if (v === null) {
      // Plugin without /wait support: it would answer at once, forever.
      console.log('E-reader does not support live updates');
      stopPolling();
      return;
    }
    lastV = v;
    handlePollResult(json, cmdCountAtStart);
    schedulePoll(0);
  });
  if (pollToken === token) {
    pollCancel = cancel; // still in flight (it may have failed synchronously)
  }
}

/* ------------------------------------------------------------------------ *
 * Pebble events
 * ------------------------------------------------------------------------ */
function payloadValue(payload, name) {
  if (payload[name] !== undefined) {
    return payload[name];
  }
  var num = messageKeys[name];
  if (num !== undefined && payload[num] !== undefined) {
    return payload[num];
  }
  if (num !== undefined && payload[String(num)] !== undefined) {
    return payload[String(num)];
  }
  return undefined;
}

Pebble.addEventListener('ready', function () {
  console.log('KOReader Page Turner JS ready');
  // Fill the watch screen as soon as possible
  enqueueRequest(CMD_STATUS, 1, 0);
});

Pebble.addEventListener('appmessage', function (e) {
  var payload = e.payload || {};
  var cmd = payloadValue(payload, 'CMD');
  if (cmd === undefined) {
    return;
  }
  cmd = toInt(cmd);
  if (cmd === null || PATHS[cmd] === undefined) {
    return;
  }
  var n = toInt(payloadValue(payload, 'N')) || 1;
  var seq = toInt(payloadValue(payload, 'SEQ')) || 0;
  enqueueRequest(cmd, n, seq);
});

Pebble.addEventListener('showConfiguration', function () {
  Pebble.openURL(clay.generateUrl());
});

Pebble.addEventListener('webviewclosed', function (e) {
  if (!e || !e.response) {
    return;
  }
  var raw;
  try {
    raw = clay.getSettings(e.response, false);
  } catch (err) {
    console.log('Could not parse settings: ' + err);
    return;
  }

  function val(key) {
    var v = raw[key];
    if (v !== null && typeof v === 'object' && v.value !== undefined) {
      return v.value;
    }
    return v;
  }
  function bool(key) {
    var v = val(key);
    return (v === true || v === 1 || v === '1' || v === 'true') ? 1 : 0;
  }

  var h = sanitizeHost(val('ReaderIP'));
  var port = h.port || parsePort(val('ReaderPort'));
  saveSettings(h.host, port);
  restartPolling(); // the next successful status starts it again

  sendToWatch({
    VibrateOnSuccess: bool('VibrateOnSuccess'),
    GestureMode: parseInt(val('GestureMode'), 10) || 0,
    TurnSensitivity: parseInt(val('TurnSensitivity'), 10) || 4,
    ShakeSensitivity: parseInt(val('ShakeSensitivity'), 10) || 3,
    SwapButtons: bool('SwapButtons')
  });

  // Refresh with the (possibly new) address
  enqueueRequest(CMD_STATUS, 1, 0);
});
