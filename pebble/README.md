# KOReader Page Turner (Pebble)

A Pebble watchapp that works as a page-turn remote for **KOReader** on any e-reader (Kindle, Kobo, PocketBook, Android, ...).
You turn pages with the watch buttons. The watch shows the page number, progress,
chapter and the e-reader's battery level.

Made for the **Pebble Time 2** (platform `emery`, 200×228, color) with an iPhone.
The app also runs on `basalt` (Pebble Time), `chalk` (Time Round), `diorite` (Pebble 2),
`flint` (Pebble 2 Duo) and `gabbro` (Round 2). The layout adapts to the screen.

## How it works

```
Pebble  --AppMessage (Bluetooth)-->  Pebble app on the phone (PebbleKit JS)
        --HTTP GET (Wi-Fi)-->  KOReader plugin on the e-reader (port 8765)
```

The plugin on the e-reader (folder `../koreader/`) starts a small web server. The phone calls
it, for example `http://192.168.1.42:8765/next?n=1`. The e-reader replies with JSON.
The phone forwards the fields to the watch.

Live updates: after the first status the phone also keeps one long poll open,
`/wait?v=<version>&t=25`. Every reply carries a state version `v`. The e-reader holds
`/wait` until `v` changes (page turned, book opened or closed, light toggled, also on the
e-reader itself) or 25 s pass. If the page, chapter, book or light changed, the phone pushes
a status message to the watch. Commands use their own requests and never wait for the poll.

## Buttons

| Button                | Short                       | Long (0.5 s)          |
|-----------------------|-----------------------------|-----------------------|
| DOWN                  | next page                   | next chapter          |
| SELECT (middle)       | next page *                 | frontlight on/off     |
| UP                    | previous page               | previous chapter      |
| BACK                  | previous page               | exit the app (hold 0.5 s)     |

\* When the e-reader is in the file browser ("No book open"), SELECT opens the last book you read.

- The **Swap buttons** setting swaps the UP and DOWN functions.
- The page number changes as soon as you press. Until the e-reader has replied, it is
  shown in gray and the connection dot turns into a yellow ring. After that the watch shows the
  real page.
- Presses that pile up while a request is still in flight are sent as one request (for example `/next?n=3`).
- While the app is open, the watch asks for the status every 60 seconds.

## Screen

- Top bar: connection dot on the left (green = connected, yellow ring = connecting or
  turning, red cross = unreachable), the time in the middle and the e-reader's battery on the right.
- Large page number, with "of 152 · 28%" below it.
- Thin progress bar.
- Chapter title (up to two lines).
- "5 pages left in chapter". Short messages such as "Light on" also appear here.
- On an error the screen shows "Reader unreachable" and the watch vibrates twice.

## Settings

Open the settings in the Pebble app on your phone: *Apps → KOReader Page Turner → Settings*.

| Setting                          | Default   | Description |
|----------------------------------|-----------|-------------|
| E-reader IP address              | (empty)   | Shown in KOReader → Settings → Network → Pebble page turner. You may also enter `ip:port`. |
| Port                             | 8765      | Port of the plugin. |
| Short vibration on success       | off       | A short 30 ms tap on each successful action. On an error the watch always vibrates twice. |
| Gesture = next page              | Off       | **Wrist turn**: quickly rotate your forearm (30–70°, set with **Wrist turn sensitivity**, default 4 ≈ 40°). **Shake**: shake your wrist; set how hard with **Shake sensitivity** (1–5). After each gesture the watch ignores new ones for 1 s. |
| Swap buttons                     | off       | UP becomes "next", DOWN becomes "previous". |

The watch stores the vibration, wrist-flick and button settings itself. The IP address and
port stay on the phone (localStorage).

## Install

The normal way to install is from the **Pebble app store** (Rebble). You do not need the SDK
for this.

1. Open the **Pebble app** on your phone and make sure the watch is connected.
2. Tap the **+** button (bottom right) and choose **Apps** / **Get Apps**.
3. Search for **KOReader Page Turner**, open the listing and tap **Install**.
4. Wait until the app appears on the watch.

Now open the app's settings in the Pebble app (**Apps → KOReader Page Turner → Settings**) and
enter the e-reader's IP address; see the [main README](../README.md) for the complete setup.

If the app is not in the store yet, install the `.pbw` manually: put it on your phone and
choose **Share → Pebble**.

## Build from source

You need the Pebble SDK 4.9.x with the `pebble` tool 5.x. See developer.repebble.com.

On this PC the SDK lives in WSL (Ubuntu-24.04). Build in a copy in the Linux home
(`~/pebble-pageturner`), not on `/mnt/h`: the drvfs mount breaks npm package unpacking.

```sh
cd ~/pebble-pageturner
pebble package install @rebble/clay   # once; already listed in package.json
pebble build
```

After building, install the `.pbw` on your iPhone (AirDrop, or save it in Files) and choose
**Share → Pebble**. The Pebble app then installs it on the watch.

Via the developer connection:

1. In the Pebble app: Settings → Phone → Connectivity → turn on **Use LAN developer connection**.
2. Devices tab → menu (⋯) on your watch → turn on **Dev Connection**. Note the IP address.
3. Computer and iPhone must be on the same Wi-Fi network.
4. Run:

```sh
pebble install --phone 192.168.1.23     # the iPhone's IP from step 2
pebble logs --phone 192.168.1.23        # optional: view watch and JS logs
```

Testing in the emulator:

```sh
pebble install --emulator emery
pebble emu-app-config --emulator emery    # open the settings page
```

## Notes

- **iOS and http:** the phone uses plain `http://` to an IP address on your own
  network, without https. The code needs nothing special for this. If it still fails,
  check that the Pebble app on the iPhone has **Local Network** access:
  iOS Settings → Privacy & Security → Local Network → Pebble on.
  Phone and e-reader must be on the same Wi-Fi network. Guest networks with
  "client isolation" block the connection.
- The e-reader turns Wi-Fi off when it sleeps. The plugin counts every press as activity
  and blocks KOReader's standby mode while it runs, so this only happens after real idle time.
- **Timeouts:** the phone waits 1.5 s for the e-reader and then retries once. If the first
  attempt was a page turn that only replied late, the retry asks for the status instead,
  so the e-reader never turns two pages by accident.
- **Live updates:** if `/wait` fails the phone retries after 2 s, 5 s, then every 15 s.
  It stops when no IP is set, and is not used with an older plugin (no `v` in the reply).
  On iOS the phone script may be paused when the Pebble app is in the background; the watch
  then gets the current page with the next button press.
- **Clay:** the settings page uses `@rebble/clay`. The old `pebble-clay` package does not
  know the `flint` and `gabbro` platforms.

## Files

```
package.json             project settings, messageKeys, platforms
wscript                  standard SDK build script
src/c/main.c             watchapp (C)
src/pkjs/index.js        phone side: AppMessage <-> HTTP, live update poll
src/pkjs/config.js       settings page (Clay)
resources/images/icon.png  menu icon 25×25
```

## AppMessage keys

Watch to phone: `CMD` (0=status, 1=next, 2=prev, 3=nextch, 4=prevch, 5=light,
6=open), `N` (number of pages, 1..20) and `SEQ` (sequence number).

Phone to watch: `CMD`, `SEQ`, `OK`, `READER`, `PAGE`, `TOTAL`, `PCT`,
`CHAPTER`, `LEFT`, `TITLE`, `LIGHT`, `BAT`, `ERR`. If `READER` is missing and
`OK` is 0, the e-reader was unreachable.

Live update pushes are status messages with `CMD` 0 and `SEQ` 0. `SEQ` 0 acknowledges no
command, so a push never ends the optimistic display of a page turn that is still on its way.

Settings: `ReaderIP`, `ReaderPort`, `VibrateOnSuccess`, `GestureMode`, `TurnSensitivity`, `ShakeSensitivity`, `SwapButtons`.
