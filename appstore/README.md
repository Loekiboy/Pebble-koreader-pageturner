# Rebble App Store submission

Everything needed to publish **KOReader Page Turner** on the Pebble app store
(Rebble Developer Portal: <https://dev-portal.rebble.io/>).

## Files

```
appstore/
  README.md                          this checklist
  listing.md                         copy-paste text for every portal field
  KOReader-Page-Turner-1.0.0.pbw     upload binary (built from the current source)
  assets/
    icon-large-144.png               store large icon, 144×144
    icon-small-48.png                store small icon, 48×48
    icon-512.png                     master icon, for future use
    banner-720x320.png               marketing banner, 720×320
    banner-1440x640.png              same banner at 2x
  src/                               device pictures and frames the banner is built from
  screenshots/
    basalt.png                       144×168
    chalk.png                        180×180
    diorite.png                      144×168
    emery.png                        200×228
    flint.png                        144×168
    gabbro.png                       260×260
```

All images are PNG. The screenshots are real screenshots from the Pebble
emulator with `tools/mock_reader.py` as the e-reader.

## Upload checklist

1. Go to <https://dev-portal.rebble.io/> and sign in (create a developer account
   if you have none).
2. Click **Add a Watchapp**.
3. **Basic details**
   - Title: `KOReader Page Turner`
   - App type: **Watch App**
   - Category: **Remotes**
   - Source URL: `https://github.com/Loekiboy/Pebble-koreader-pageturner`
   - Website: `https://github.com/Loekiboy/Pebble-koreader-pageturner`
   - Support email: leave empty to use your developer account email, or fill in
     your own support address.
   - Large icon: `assets/icon-large-144.png`
   - Small icon: `assets/icon-small-48.png`
4. Click **Create**.
5. **Release**
   - Upload `KOReader-Page-Turner-1.0.0.pbw`.
   - Release notes: use the text in `listing.md`.
   - Save, then click **Publish** next to the release.
6. **Asset collections** — create one for every supported platform:
   `basalt`, `chalk`, `diorite`, `emery`, `flint`, `gabbro`.
   For each collection:
   - Description: use the text in `listing.md` (same for every platform).
   - Screenshots: upload the matching `screenshots/<platform>.png` (at least
     one; maximum 5).
   - Marketing banner: `assets/banner-720x320.png`.
7. When every collection is complete, click **Publish** on the listing.
8. Reload the page to get the public app store link and the deep link for the
   Pebble app. Put the public link in the project README.

## Notes

- **Do not upload the `.pbw` from `pebble/build/`** unless it was built after the
  last source change. The copy in `appstore/` is built from the current source.
- The UUID is `ecff4e24-c550-4e2c-a604-9510e5c4eac9`. Keep it unchanged for
  updates; a new UUID would create a second app instead of updating this one.
- For a new version, bump `version` in `pebble/package.json`, rebuild, and upload
  the new `.pbw` under **New Release**. The version must be higher than the last
  published release.
- Supported platforms are `basalt`, `chalk`, `diorite`, `emery`, `flint`,
  `gabbro`. `aplite` (original Pebble/Steel) is not supported.
- No timeline pins, location, health data, microphone, or companion app are used.
  The app only makes HTTP requests to an e-reader on the local Wi-Fi network.

## Rebuilding the assets

```sh
uv run --with pillow python tools/make_store_icons.py    # icon-512, icon-large-144, icon-small-48
uv run --with pillow python tools/make_device_frames.py  # appstore/src/*_original.* -> transparent frames + frames.json
uv run --with pillow python tools/make_store_banner.py   # banner-720x320, banner-1440x640
```

The icons and banner only use colours from the Pebble 64-colour palette (the
device pictures keep their own colours). The banner uses Bahnschrift from
`C:/Windows/Fonts`.

The screenshots were made with the Pebble emulator:

```sh
# in pebble/, with the SDK installed and tools/mock_reader.py running on port 8765
pebble build
pebble install --emulator emery
pebble screenshot --emulator emery ../appstore/screenshots/emery.png
# repeat for basalt, chalk, diorite, flint and gabbro
```
