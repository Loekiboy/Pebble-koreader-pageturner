# Pebble page turner for KOReader

Turn pages in KOReader with the buttons of your Pebble watch. Works on any device that runs
KOReader: Kindle, Kobo, PocketBook, Android, reMarkable, Linux.

```
Pebble ──Bluetooth──▶ phone (Pebble app) ──Wi-Fi──▶ e-reader (KOReader plugin, port 8765)
```

There are two things to install:

1. the **KOReader plugin** on your e-reader (section 1);
2. the **Pebble watchapp** on your watch, from the Pebble app store (section 2).

Then you enter the e-reader's address once in the app settings (section 3).

| Folder | What |
|--------|------|
| `koreader/pebbleturner.koplugin` | KOReader plugin: tiny web server that turns pages and returns the reading state |
| `pebble/` | Pebble app "KOReader Page Turner" (C + PebbleKit JS), see `pebble/README.md` |
| `tools/mock_reader.py` | Fake e-reader for testing the app in the emulator |
| `tools/test_plugin.py` | Tests the plugin's server outside KOReader: `uv run --with lupa python tools/test_plugin.py` |
| `tools/test_pkjs.js` | Tests the phone script with fake Pebble/XHR: `node tools/test_pkjs.js` |

## Before you start

You need:

- a Pebble watch connected to the Pebble app on your phone (see [Rebble setup](https://help.rebble.io/setup) if you still need to set that up);
- an e-reader with KOReader installed;
- the phone and the e-reader on the **same Wi-Fi network** (a guest network usually blocks this);
- the e-reader's IP address. You can find it in section 1, step 6.

## 1. Install the KOReader plugin (e-reader)

The plugin is not in an app store; you copy one folder to the e-reader.

### 1.1 Download the plugin

On a computer:

1. Open this repository on GitHub.
2. Click the green **Code** button → **Download ZIP**.
3. Unzip the file.

You now have a folder `koreader/pebbleturner.koplugin`. That folder contains `main.lua` and
`_meta.lua`. **This is the folder you need** — copy the whole folder, not only its files.

> Already cloned the repository? Then you can use `koreader/pebbleturner.koplugin` directly.

### 1.2 Copy it into KOReader's `plugins` folder

Connect the e-reader to your computer with USB (or use its file manager / SFTP) and copy the
`pebbleturner.koplugin` folder into the `plugins` folder of KOReader.

Common locations:

| Device | Plugins folder |
|--------|----------------|
| Kindle | `/mnt/us/koreader/plugins/` |
| Kobo | `/mnt/onboard/.adds/koreader/plugins/` (hidden folder; enable "show hidden files") |
| PocketBook | `applications/koreader/plugins/` (the folder next to KOReader's `reader.lua`) |
| Android | `koreader/plugins/` in the shared storage, e.g. `/sdcard/koreader/plugins/` |
| reMarkable / Linux | the `plugins/` folder inside your KOReader installation (next to `reader.lua`), or `~/.config/koreader/plugins/` |

The result must look like this:

```
.../koreader/plugins/pebbleturner.koplugin/main.lua
.../koreader/plugins/pebbleturner.koplugin/_meta.lua
```

Do **not** create `plugins/koreader/pebbleturner.koplugin`, and do not rename the folder:
KOReader only loads folders that end in `.koplugin`.

### 1.3 Restart KOReader

Fully close KOReader and open it again. A new menu entry should appear.

### 1.4 Turn on Wi-Fi and start the server

1. Turn on Wi-Fi on the e-reader.
2. Open KOReader's menu: **Settings (gear) → Network → Pebble page turner**.
3. Tap **Enable Pebble page turner** so it is checked. It is on by default, but check it if needed.
4. The line below shows the address, for example:

   ```
   Address for the Pebble: 192.168.1.42  port 8765
   ```

5. Write down (or remember) the IP address and the port. You need them in section 3.

If it says **Status: on, but no Wi-Fi**, connect the e-reader to Wi-Fi first.
If the server cannot open the port, choose another port (for example 8766) and use that port in
the app settings too.

### 1.5 Test the plugin from your phone

Connect your phone to the same Wi-Fi network and open this in the phone's browser:

```
http://<reader-ip>:8765/status
```

For example `http://192.168.1.42:8765/status`. You should see a JSON reply with the current
page. You can also open `http://<reader-ip>:8765/next` to turn one page.

If this works, the e-reader side is ready and the watch app can reach it.

### 1.6 Give the e-reader a fixed address (recommended)

The plugin's address can change when the e-reader reconnects to Wi-Fi. In your router, give the
e-reader a **DHCP reservation** (a fixed IP) so you only have to enter the address once.

## 2. Install the watchapp from the Pebble app store

Do this on the phone that is paired with your Pebble.

1. Open the **Pebble app** on your phone.
2. Make sure your watch is connected (the app shows it as connected).
3. Open the app store: tap the **+** button (bottom right) and choose **Apps** /
   **Get Apps** / **Store**. (The exact label depends on your Pebble app version; the **+**
   button is the same place where you browse watchfaces.)
4. Search for **KOReader Page Turner**.
5. Open the listing and tap **Install** (or **Add**).
6. Wait until the app has been installed on the watch. It now appears in the watch's app list.

Open the app on the watch once to check that it starts.

> **Not in the store, or using an older setup?** You can install the `.pbw` file manually:
> put the file on your phone and choose **Share → Pebble**. Developers can also build it
> themselves; see section 5.

## 3. Connect the watchapp to your e-reader

1. On your phone, open the **Pebble app**.
2. Go to **Apps** (or **My Apps**) → **KOReader Page Turner** → **Settings** (gear icon).
3. Enter the e-reader's **IP address** from section 1.4, for example `192.168.1.42`.
   You may also enter `ip:port` in one field.
4. Leave the **Port** at `8765`, unless you changed it in the plugin.
5. Tap **Save**.
6. On iPhone, if iOS asks for **Local Network** access, choose **Allow**. You can check this
   later in iOS **Settings → Privacy & Security → Local Network → Pebble** (it must be on).
7. Open **KOReader Page Turner** on the watch and press a button. The page should turn on the
   e-reader and the watch should show the new page.

The other settings are optional:

- **Short vibration on success** — a short tap for every successful action.
- **Wrist flick = next page** — turn the page by flicking your wrist.
- **Swap buttons** — make UP "next" and DOWN "previous".

## 4. Use it

| Button | Short | Long |
|--------|-------|------|
| Down | next page | next chapter |
| Select | next page (or open last book) | frontlight on/off |
| Up | previous page | previous chapter |
| Back | previous page | exit app (hold ~1.5 s) |

When the e-reader is in the file browser ("No book open"), **Select** opens the last book you read.

## 5. Build the Pebble app (developers only)

You do **not** need this to install the app from the app store. Use it only to modify the app.

You need the Pebble SDK 4.9.x with the `pebble` tool 5.x. See developer.repebble.com.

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

Install on a real watch via the developer connection: see `pebble/README.md`.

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

- **The plugin menu does not appear:** the folder is in the wrong place or has the wrong name.
  It must be `plugins/pebbleturner.koplugin/main.lua`, then restart KOReader completely.
- **"Reader unreachable":**
  - Is Wi-Fi on on the e-reader?
  - Are the phone and the e-reader on the same network? A guest network does not work.
  - Does the browser test from section 1.5 work?
  - Does the IP in the app settings match the address shown by the plugin?
- **iPhone cannot reach the e-reader:** allow **Local Network** access for the Pebble app
  (iOS Settings → Privacy & Security → Local Network → Pebble).
- **After sleep:** the plugin restarts by itself. The e-reader needs to have Wi-Fi again first.
