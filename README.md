# Pebble page turner for KOReader

Turn pages in KOReader with the buttons of your Pebble Time 2. Works on any device that runs
KOReader: Kindle, Kobo, PocketBook, Android, reMarkable, Linux.

```
Pebble ──Bluetooth──▶ phone (Pebble app) ──Wi-Fi──▶ e-reader (KOReader plugin, port 8765)
```

| Folder | What |
|--------|------|
| `koreader/pebbleturner.koplugin` | KOReader plugin: tiny web server that turns pages and returns the reading state |
| `pebble/` | Pebble app "KOReader Page Turner" (C + PebbleKit JS), see `pebble/README.md` |
| `tools/mock_reader.py` | Fake e-reader for testing the app in the emulator |
| `tools/test_plugin.py` | Tests the plugin's server outside KOReader: `uv run --with lupa python tools/test_plugin.py` |
| `tools/test_pkjs.js` | Tests the phone script with fake Pebble/XHR: `node tools/test_pkjs.js` |

## 1. E-reader

1. Copy `koreader/pebbleturner.koplugin` to KOReader's `plugins/` folder on the device
   (Kindle: `koreader/plugins/`, Kobo: `.adds/koreader/plugins/`, Android: `koreader/plugins/` in storage).
2. Restart KOReader.
3. Turn on Wi-Fi. Go to **Settings (gear) → Network → Pebble page turner**. The server is on by default.
   The menu shows the address, e.g. `192.168.1.42  port 8765`.
4. Give the e-reader a fixed IP address in your router (DHCP reservation), so you only enter it once.
5. Test: open `http://<reader-ip>:8765/next` in a browser on your phone. The page turns and you see JSON.

## 2. Build the Pebble app

On this PC the SDK lives in WSL (`Ubuntu-24.04`). Build in a Linux-home copy, not on `/mnt/h`:

```sh
rsync -a --exclude build --exclude node_modules "/mnt/h/MIJN BESTANDEN/MIJN DOCUMENTEN/Loek/pebble pageturner/pebble/" ~/pebble-pageturner/
cd ~/pebble-pageturner && pebble build
```

Test in the emulator with the fake e-reader:

```sh
python3 tools/mock_reader.py &          # port 8765
pebble install --emulator emery
pebble emu-app-config --emulator emery  # set the e-reader IP to 127.0.0.1
```

## 3. Install and configure

1. AirDrop the `.pbw` (or put it in Files) on your iPhone and choose **Share → Pebble**.
2. In the Pebble app, open the settings of *KOReader Page Turner* and enter the e-reader's IP address.
3. If iOS asks for **Local Network** access, allow it (iOS Settings → Privacy & Security → Local Network → Pebble).

## Buttons

| Button | Short | Long |
|--------|-------|------|
| Down | next page | next chapter |
| Select | next page (or open last book) | frontlight on/off |
| Up | previous page | previous chapter |
| Back | previous page | exit app (hold ~1.5 s) |

## Why it is fast

- The connection stays open (keep-alive and TCP_NODELAY), so there is no new connection per press.
- The plugin does not make KOReader wait for requests, and it answers before the e-ink refresh.
- The watch shows the new page right away (optimistic) and corrects it when the e-reader answers.
- Presses that pile up while a request is still in flight are sent as one request (`/next?n=3`).
- Every press counts as activity, so the device does not go to sleep while you read with the Pebble.
- Live updates: the phone keeps one request open to the e-reader (`/wait`). When you turn a page
  on the e-reader itself (touch or its own buttons), the e-reader answers it at once and the
  watch shows the new page within about half a second. This open request does not count as
  activity, so the e-reader still goes to sleep when you stop reading.

## Device notes

- **Kindle:** the plugin opens the port in the Kindle firewall itself.
- **Kobo:** KOReader's standby mode (Auto standby) freezes the CPU, so the server
  would stop answering. The plugin blocks standby while it runs; this costs a little battery.
- **PocketBook:** the system may switch Wi-Fi off aggressively to save power; check its
  Wi-Fi power settings if the watch often shows "Reader unreachable".
- Tested so far: the plugin's server in a test harness and the app in the emulator with the
  fake reader. Not yet on a real device.

## Troubleshooting

- **"Reader unreachable":**
  - Is Wi-Fi on on the e-reader?
  - Are the phone and the e-reader on the same network? A guest network does not work.
  - Does the browser test from step 1.5 work?
- **After sleep:** the plugin restarts by itself. The e-reader needs to have Wi-Fi again first.
