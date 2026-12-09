/*
 * Test the PebbleKit JS (pebble/src/pkjs/index.js) without a phone:
 * fake Pebble, XMLHttpRequest, localStorage and timers.
 *
 *     node tools/test_pkjs.js
 */
'use strict';
var fs = require('fs');
var path = require('path');
var vm = require('vm');

var SRC = fs.readFileSync(path.join(__dirname, '..', 'pebble', 'src', 'pkjs', 'index.js'), 'utf8');

function load(opts) {
  opts = opts || {};
  var env = { now: 0, timers: [], nextId: 1, xhrs: [], sent: [], listeners: {} };

  // ---- fake timers (only advance() moves time)
  function setTimeout_(fn, ms) {
    var id = env.nextId++;
    env.timers.push({ id: id, at: env.now + (ms || 0), fn: fn });
    return id;
  }
  function clearTimeout_(id) {
    env.timers = env.timers.filter(function (t) { return t.id !== id; });
  }
  env.advance = function (ms) {
    var end = env.now + ms;
    for (;;) {
      var due = env.timers.filter(function (t) { return t.at <= end; });
      if (!due.length) break;
      due.sort(function (a, b) { return a.at - b.at || a.id - b.id; });
      var t = due[0];
      clearTimeout_(t.id);
      env.now = Math.max(env.now, t.at);
      t.fn();
    }
    env.now = end;
  };

  // ---- fake XHR
  function FakeXHR() { this.aborted = false; this.done = false; env.xhrs.push(this); }
  FakeXHR.prototype.open = function (m, url) { this.url = url; };
  FakeXHR.prototype.send = function () {};
  FakeXHR.prototype.abort = function () { this.aborted = true; this.done = true; };
  FakeXHR.prototype.respond = function (json) {
    if (this.done) throw new Error('respond on finished xhr ' + this.url);
    this.done = true;
    this.responseText = JSON.stringify(json);
    this.onload();
  };
  FakeXHR.prototype.fail = function () { this.done = true; this.onerror(); };
  env.open = function (re) {
    return env.xhrs.filter(function (x) { return !x.done && (!re || re.test(x.url)); });
  };

  // ---- fake localStorage
  var store = {};
  if (opts.ip !== null) store.reader_ip = opts.ip || '10.0.0.5';
  var localStorage = {
    getItem: function (k) { return store.hasOwnProperty(k) ? store[k] : null; },
    setItem: function (k, v) { store[k] = String(v); },
    removeItem: function (k) { delete store[k]; }
  };
  env.store = store;

  var Pebble = {
    addEventListener: function (name, fn) { env.listeners[name] = fn; },
    sendAppMessage: function (msg, ok) { env.sent.push(msg); ok(); },
    openURL: function () {}
  };
  function Clay() {}
  Clay.prototype.generateUrl = function () { return ''; };
  Clay.prototype.getSettings = function () { return {}; };
  var mods = { '@rebble/clay': Clay, './config': [], 'message_keys': {} };

  var ctx = {
    Pebble: Pebble, XMLHttpRequest: FakeXHR, localStorage: localStorage,
    setTimeout: setTimeout_, clearTimeout: clearTimeout_,
    console: { log: function () {} },
    require: function (m) { return mods[m]; },
    JSON: JSON, Math: Math, String: String, Number: Number, isFinite: isFinite, isNaN: isNaN, parseInt: parseInt
  };
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx, { filename: 'index.js' });
  env.fire = function (name, e) { env.listeners[name](e || {}); };
  env.cmd = function (cmd, seq) { env.fire('appmessage', { payload: { CMD: cmd, N: 1, SEQ: seq } }); };
  return env;
}

// ------------------------------------------------------------------ helpers
var results = [];
function check(name, cond) {
  results.push([name, !!cond]);
  console.log((cond ? 'PASS ' : 'FAIL ') + name);
}
function st(page, v, extra) {
  var o = { ok: true, reader: true, page: page, total: 100, pct: page, chapter: 'Ch ' + Math.ceil(page / 10),
            left: 3, title: 'Book', light: true, bat: 80, v: v };
  for (var k in extra || {}) o[k] = extra[k];
  return o;
}
function last(arr) { return arr[arr.length - 1]; }

// ------------------------------------------------------------------ main flow
var e = load();
e.fire('ready');
var s = e.open(/\/status$/);
check('ready -> GET /status', s.length === 1 && s[0].url === 'http://10.0.0.5:8765/status');
check('no long poll before first status', e.open(/\/wait/).length === 0);
s[0].respond(st(10, 5));
check('status reply sent to watch', e.sent.length === 1 && e.sent[0].PAGE === 10 && e.sent[0].CMD === 0);
e.advance(0);
var w = e.open(/\/wait/);
check('long poll started with v=5', w.length === 1 && /\/wait\?v=5&t=25$/.test(w[0].url));

// page turned on the e-reader
w[0].respond(st(11, 6));
var push = last(e.sent);
check('push on page change', e.sent.length === 2 && push.PAGE === 11 && push.CMD === 0 && push.SEQ === 0 && push.OK === 1);
e.advance(0);
w = e.open(/\/wait/);
check('next poll uses v=6, one in flight', w.length === 1 && /v=6&/.test(w[0].url));

// only the battery changed: no push
w[0].respond(st(11, 7, { bat: 79 }));
check('no push when nothing visible changed', e.sent.length === 2);
e.advance(0);
w = e.open(/\/wait/);

// command from the watch while the poll is open
e.cmd(1, 3);
var c = e.open(/\/next/);
check('command runs in parallel with the poll', c.length === 1 && e.open(/\/wait/).length === 1);
c[0].respond(st(12, 8));
check('command reply sent with its seq', last(e.sent).CMD === 1 && last(e.sent).SEQ === 3 && last(e.sent).PAGE === 12);
var n = e.sent.length;
w[0].respond(st(12, 8));
check('no duplicate push after own command', e.sent.length === n);
e.advance(0);
w = e.open(/\/wait/);
check('poll v follows command reply', w.length === 1 && /v=8&/.test(w[0].url));

// stale poll result while a command is in flight is dropped
e.cmd(1, 4);
c = e.open(/\/next/);
w[0].respond(st(13, 9));           // older than the command's result
check('poll result held back while command runs', e.sent.length === n);
c[0].respond(st(14, 10));
check('command reply page 14', last(e.sent).PAGE === 14 && last(e.sent).SEQ === 4);
check('stale poll result not pushed', e.sent.length === n + 1);
n = e.sent.length;
e.advance(0);
w = e.open(/\/wait/);

// newer poll result while a command is in flight is pushed after the reply
e.cmd(1, 5);
c = e.open(/\/next/);
w[0].respond(st(16, 12));          // touch turn after the command
c[0].respond(st(15, 11));
check('command reply first', e.sent[n].SEQ === 5 && e.sent[n].PAGE === 15);
check('then newer state pushed', e.sent.length === n + 2 && e.sent[n + 1].PAGE === 16 && e.sent[n + 1].SEQ === 0);
n = e.sent.length;
e.advance(0);
w = e.open(/\/wait/);
check('poll continues with v=12', w.length === 1 && /v=12&/.test(w[0].url));

// light toggled on the e-reader
w[0].respond(st(16, 13, { light: false }));
check('push on light change', e.sent.length === n + 1 && last(e.sent).LIGHT === 0);
n = e.sent.length;
e.advance(0);
w = e.open(/\/wait/);

// errors back off 2 s, 5 s, 15 s, 15 s
w[0].fail();
e.advance(1999);
check('backoff 2 s: nothing before', e.open(/\/wait/).length === 0);
e.advance(1);
w = e.open(/\/wait/);
check('backoff 2 s: retried', w.length === 1);
w[0].fail();
e.advance(4999);
check('backoff 5 s: nothing before', e.open(/\/wait/).length === 0);
e.advance(1);
w = e.open(/\/wait/);
check('backoff 5 s: retried', w.length === 1);
w[0].fail();
e.advance(14999);
check('backoff 15 s: nothing before', e.open(/\/wait/).length === 0);
e.advance(1);
w = e.open(/\/wait/);
w[0].fail();
e.advance(15000);
w = e.open(/\/wait/);
check('backoff capped at 15 s', w.length === 1);
check('no pushes from failures', e.sent.length === n);

// success resets the backoff
w[0].respond(st(17, 14));
check('push after recovery', last(e.sent).PAGE === 17);
e.advance(0);
w = e.open(/\/wait/);
w[0].fail();
e.advance(2000);
w = e.open(/\/wait/);
check('backoff reset after success', w.length === 1);

// XHR timeout (no answer in 30 s) -> abort, back off, retry
var held = w[0];
e.advance(29999);
check('poll still open at 29.9 s', !held.done);
e.advance(1);
check('poll aborted at 30 s', held.aborted);
e.advance(4999);                   // second failure in a row: 5 s
check('no retry before 5 s', e.open(/\/wait/).length === 0);
e.advance(1);
w = e.open(/\/wait/);
check('retry after timeout', w.length === 1);

// IP removed -> polling stops
delete e.store.reader_ip;
w[0].fail();
e.advance(60000);
check('polling stops without IP', e.open(/\/wait/).length === 0);

// ------------------------------------------------------------------ old plugin (no "v")
var o = load();
o.fire('ready');
var os = o.open(/\/status$/);
var old = st(10, 0);
delete old.v;
os[0].respond(old);
o.advance(1000);
check('no long poll against a plugin without v', o.open(/\/wait/).length === 0);

// ------------------------------------------------------------------ no IP at all
var z = load({ ip: null });
z.fire('ready');
z.advance(1000);
check('no IP: error to watch, no poll', z.sent.length === 1 && z.sent[0].OK === 0 && z.xhrs.length === 0);

var failed = results.filter(function (r) { return !r[1]; });
console.log('\n' + (results.length - failed.length) + '/' + results.length + ' passed');
process.exit(failed.length ? 1 : 0);
