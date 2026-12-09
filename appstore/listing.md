# Store listing — copy-paste fields

Use this with the checklist in `README.md`.

## Basic details

| Portal field | Value |
|--------------|-------|
| App type | Watch App |
| Title | `KOReader Page Turner` |
| Category | `Remotes` |
| Website | `https://github.com/Loekiboy/Pebble-koreader-pageturner` |
| Source URL | `https://github.com/Loekiboy/Pebble-koreader-pageturner` |
| Support email | leave empty (uses your developer account email) |
| Visibility | Public |
| Uses timeline | No |

### Icons

| Portal field | File | Size |
|--------------|------|------|
| Large icon | `assets/icon-large-144.png` | 144×144 |
| Small icon | `assets/icon-small-48.png` | 48×48 |

## Asset collections

Create a collection for each platform. Use the same description and banner for
all of them, and the matching screenshot.

| Platform | Watch | Screenshot | Size |
|----------|-------|------------|------|
| `basalt` | Pebble Time / Time Steel | `screenshots/basalt.png` | 144×168 |
| `chalk` | Pebble Time Round | `screenshots/chalk.png` | 180×180 |
| `diorite` | Pebble 2 | `screenshots/diorite.png` | 144×168 |
| `emery` | Pebble Time 2 | `screenshots/emery.png` | 200×228 |
| `flint` | Pebble 2 Duo | `screenshots/flint.png` | 144×168 |
| `gabbro` | Round 2 | `screenshots/gabbro.png` | 260×260 |

All collections use:

- **Description:** the text below.
- **Marketing banner:** `assets/banner-720x320.png` (720×320).
- **Screenshots:** one per collection (the portal allows up to 5).

Description length: 1398 characters (limit 1600).

---

## Description

```
KOReader Page Turner turns your Pebble into a remote control for KOReader on Kindle, Kobo, PocketBook, Android, reMarkable and Linux.

Turn pages without touching the e-reader:
- DOWN / SELECT: next page
- UP: previous page
- hold DOWN / UP: next or previous chapter
- hold SELECT: frontlight on or off
- SELECT when no book is open: open the last book

The watch shows the current page, progress, chapter, pages left in the chapter and the e-reader's battery. It updates within about a second when you turn a page on the e-reader itself. Every press counts as activity, so the e-reader stays awake while you read. The connection uses keep-alive, so there is almost no delay per press.

What you need:
- A Pebble watch paired with the Pebble app.
- KOReader on your e-reader.
- The free Pebble page turner plugin for KOReader. It is open source; copy its folder to KOReader's plugins folder.
- The phone and e-reader on the same Wi-Fi network.

Setup: install the plugin, enter the e-reader's IP address in this app's settings, and start reading. The plugin's menu shows the address. Everything runs on your own local network. No account, no cloud service, and no reading data leaves your devices.

Supported watches: Pebble Time, Pebble Time Round, Pebble 2, Pebble Time 2, Pebble 2 Duo and Round 2.

Open source. Setup guide and source code: https://github.com/Loekiboy/Pebble-koreader-pageturner
```

## Release 1.0.0

**Release notes:**

```
First release. Page turning, chapters, frontlight, open last book, live status, e-reader battery, wrist flick and button swap.
```

**Binary:** `KOReader-Page-Turner-1.0.0.pbw`

**SHA-256:** `a14caabe3985d15ae893373abd29b7dc1d7e1c5e87cb12daf1dcda41214d5360`

## Build details

| Field | Value |
|-------|-------|
| Display name | `KOReader Page Turner` |
| UUID | `ecff4e24-c550-4e2c-a604-9510e5c4eac9` |
| Version | `1.0.0` |
| SDK | Pebble SDK 4.33.1 (`sdkVersion` 3) |
| Platforms | `basalt`, `chalk`, `diorite`, `emery`, `flint`, `gabbro` |
| Aplite (Pebble Classic / Steel) | not supported |
| Companion app | none |
| Timeline | not used |
| Capabilities | `configurable` (settings page) |

## Short text for social posts

```
KOReader Page Turner is now on the Pebble app store: turn pages on your Kindle, Kobo, PocketBook or Android e-reader from your Pebble, with page number, chapter, progress and battery on your wrist.
```

## Privacy summary

The watchapp talks to the Pebble app over Bluetooth. The Pebble app makes HTTP
requests only to the IP address the user enters, on the local Wi-Fi network. No
analytics, accounts, cloud services or reading data are used or uploaded.
