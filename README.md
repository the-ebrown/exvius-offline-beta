# Exvius Custom

**Custom-modded fork of [Elvlin/exvius-offline-beta](https://github.com/Elvlin/exvius-offline-beta) with custom house rules, units, and items.**

**[Download Exvius Custom APK](https://github.com/the-ebrown/exvius-offline-beta/releases/download/v0.2.13-custom.11/exvius-custom-v0.2.13-custom.11.apk)**

[View Releases](https://github.com/the-ebrown/exvius-offline-beta/releases)

This is an unofficial fan project. It is not affiliated with Square Enix or gumi.

## Install (Side-by-Side Safe)

1. [Download the Exvius Custom APK](https://github.com/the-ebrown/exvius-offline-beta/releases/download/v0.2.13-custom.11/exvius-custom-v0.2.13-custom.11.apk) from the [Releases page](https://github.com/the-ebrown/exvius-offline-beta/releases).
2. Install it on an **Android 7.0 or newer device/emulator with 64-bit ARM support**.
3. Open **Exvius Custom** (the crimson Neo Vision icon) with an internet connection. A fresh install downloads base game packs from upstream plus any custom data packs from this repository (~21–24 GB free space recommended).

`Exvius Custom` uses its own isolated package ID (`com.exvius.vision.ebrown`), so it installs safely alongside both stable `Exvius Offline` and `Exvius Offline (beta)` with completely separate storage and save slots.

## Saves

- Compatible with Exvius Offline saves via **Save management > Export save** and **Import save**.
- [`save/exvius-beta-test-save.zip`](save/exvius-beta-test-save.zip) is a fresh test save with maxed gil, Lapis, summon tickets, and raid coins.

## Building & Publishing Releases

1. **Bootstrap local portable tools (one-time, no `sudo` required):**
   ```bash
   python3 scripts/setup_tools.py
   ```
2. **Build & sign `Exvius Custom` APK (and update `latest.json` / `app.json`):**
   ```bash
   python3 scripts/build_release.py build --tag v0.2.13-custom.11
   ```
   *(Optional smali/resource overrides placed in `overrides/apk/` are automatically layered into the APK before compiling.)*
3. **Sideload locally over USB / emulator (`adb`):**
   ```bash
   python3 scripts/build_release.py install
   ```
4. **Bundle modded data tables/assets into an overlay `.zip` pack:**
   ```bash
   python3 scripts/build_release.py pack ./mods/my-pack --id custom-r1 --tag data-custom-r1
   ```
5. **Publish a GitHub Release on `the-ebrown/exvius-offline-beta`:**
   ```bash
   # Authenticate once if needed: .tools/gh/gh_*/bin/gh auth login
   python3 scripts/build_release.py publish --tag v0.2.13-custom.11
   ```

## If the game data check does not start

See [`update/HOW TO INSTALL.txt`](update/HOW%20TO%20INSTALL.txt).
