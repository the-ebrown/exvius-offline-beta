# CLAUDE.md — Exvius Custom Engineering & Modding Handoff Guide

This document explains everything set up so far in this repository, the exact reverse-engineered architecture of **Exvius Offline / Exvius Custom**, host & device quirks, and step-by-step workflows so any AI agent (Claude Code, Antigravity, etc.) or developer can immediately pick up where previous sessions left off.

---

## 1. Project Identity & Goal

- **Upstream Fork Source:** `https://github.com/Elvlin/exvius-offline-beta` (currently based on upstream **v0.2.4 Beta**, data revision **`r45`**).
- **This Fork:** `https://github.com/the-ebrown/exvius-offline-beta` (**MUST remain `Public`** — the installed Android app fetches `raw.githubusercontent.com/the-ebrown/exvius-offline-beta/main/data/latest.json` and GitHub Release assets directly over unauthenticated HTTPS).
- **Modded App Branding ("Exvius Custom"):**
  - **Display Name:** `Exvius Custom`
  - **Android Package ID:** `com.exvius.vision.ebrown` (isolated from upstream beta `com.exvius.vision.elvlin` and stable `Exvius Offline` so all three can be installed side-by-side with independent `Android/data/<pkg>/` storage and save slots).
  - **Custom Icon:** Neo Vision Crimson/Amethyst crystal + metallic gold `CUSTOM` plaque at `branding/icon_master.png` (`1024x1024` RGBA), configured via `branding/config.json`.
  - **Published Baseline Release:** `v0.2.4-custom.1` (`versionCode: 9138`, live on GitHub Releases with `exvius-custom-v0.2.4-custom.1.apk` attached and installed on the user's Samsung tablet).
- **User's Overall Modding Goal:**
  - Implement custom "house rules" around units/gameplay (inspired by rules the user previously ran on an iOS offline version, adapted to this Android offline architecture).
  - Modify existing units/equipment and create brand-new custom units, gear, and items.

### Current Working Tree State
- `main` branch is clean and pushed through commit `c5a0e8e` + GitHub Release tag `v0.2.4-custom.1`, **except** for one intentionally untracked file:
  - `save/exvius-custom-save.zip`: Generated via `scripts/edit_save.py` from `save/exvius-beta-test-save.zip` with **700,000,000 Gil** and **750,000 free Lapis** (`profile_name: "Exvius Custom"`). It was kept uncommitted until after cutting the clean `v0.2.4-custom.1` baseline release.

---

## 2. Host Machine & Tablet Quirks (Read Before Running Commands!)

### MacBook Host (`x86_64` Intel macOS)
- **CPU Architecture:** Intel `x86_64` macOS.
- **Homebrew Caveat:** Homebrew Core dropped prebuilt bottles for Intel macOS (`Tier 3`) in Sept 2026. Running `brew install apktool` or `brew install openjdk` will **fail** trying to compile OpenJDK from source without full `Xcode.app`.
- **Portable Toolchain in `.tools/` (gitignored, no `sudo` needed):**
  Already installed and ready via `python3 scripts/setup_tools.py`:
  - **Java 21 & `keytool`:** `.tools/jdk/jdk-21*/Contents/Home/bin/{java,keytool}` (Adoptium Temurin x64)
  - **Apktool `3.0.3`:** `.tools/apktool.jar`
    - *Always pass `-p .tools/apktool-framework`* so Apktool never tries to write to `~/Library/apktool/framework`.
  - **Android Build-Tools `35.0.1`:** `.tools/build-tools/android-15/{aapt2,zipalign,lib/apksigner.jar}`
  - **Android Platform-Tools (`adb`):** `.tools/platform-tools/adb`
  - **GitHub CLI (`gh`):** `.tools/gh/gh_*/bin/gh` (already authenticated to `the-ebrown` via `gh auth login`)
  - **Python Virtualenv + Pillow:** `.tools/venv/bin/python3` (`scripts/build_release.py` auto-re-execs into `.tools/venv/bin/python3` if `PIL` is not in the active `sys.prefix`).

### User's Test Device (Samsung Android Tablet)
- **Samsung Auto Blocker:** Enabled by default (*Settings → Security and privacy → Auto Blocker*).
  - While Auto Blocker is **ON**, Android blocks **all `adb` connections** (USB & Wireless) *and* blocks **sideloading/updating `.apk` files**.
  - While Auto Blocker is **ON**, an **already-installed** `Exvius Custom` app runs normally and **CAN download and install new `.zip` game data packs** over Wi-Fi on startup!
  - Whenever an APK rebuild actually needs to be installed, the user briefly toggles Auto Blocker **OFF**, runs `python3 scripts/build_release.py install` (or installs the GitHub Release APK), and toggles Auto Blocker back **ON**.
- **macOS Finder & MTP:** macOS Finder does not mount Android MTP ("Transferring files"). Never ask the user to drag files via Finder; use `adb push` (when Auto Blocker is off) or GitHub / browser download on the tablet (when Auto Blocker is on).

### CRITICAL: Android Signing Keystore (`keystore/`)
- Private signing key lives at `keystore/exvius-custom.jks` + `keystore/keystore.json` (gitignored, `0600` permissions, 2048-bit RSA PKCS12).
- **NEVER delete, overwrite, or regenerate `keystore/exvius-custom.jks`!**
  - The user's tablet has `com.exvius.vision.ebrown` installed with this exact signature and ~24 GB of downloaded game data inside `Android/data/com.exvius.vision.ebrown/`.
  - If an APK is signed with a different key, Android refuses in-place upgrades (`INSTALL_FAILED_UPDATE_INCOMPATIBLE`), forcing an uninstall that deletes all 24 GB of downloaded data and unexported saves.

---

## 3. Reverse-Engineered Architecture of the App

Upstream `Elvlin/exvius-offline-beta` contains **no source code**—only prebuilt APKs (`release/*.apk`), data pack manifests (`data/latest.json` and `update/latest.json`, which are identical copies), `release/app.json`, and `save/exvius-beta-test-save.zip`.

When `scripts/build_release.py` decodes the base APK into `.build/apk_work/`, here is what is inside:

### DEX & Native Layout
- `smali`, `smali_classes2`, `smali_classes3` + `lib/arm64-v8a/libgame.so` (~65 MB):
  - Original Square Enix / gumi *Final Fantasy Brave Exvius* Global client (`ver.9.0.0`, Cocos2d-x C++ engine) **plus** Elvlin's compiled JNI offline server rules linked into `libgame.so`.
- `smali_classes4` (`com.chaquo.python.*`) & `smali_classes6` (`LocalGameBridge.smali`):
  - **Note:** Leftover Chaquopy Java stubs from an earlier v0.1.x Python prototype (there is no `libpython` or `.py` payload in `v0.2.4`). Do not waste time looking for `.py` server files inside the APK.
- `smali_classes7` & `smali_classes8` (`com.exvius.local.*`):
  - **Active Java offline wrapper & request interceptor (~165 KB total):**
    - `DataDownloadActivity`: The `MAIN`/`LAUNCHER` activity. Displays the initial 21+ GB pack downloader / updater UI before launching `com.square_enix.android_googleplay.FFBEWW.Lapis`.
    - `DataUpdates` & `DataPack`: Fetches `data/latest.json`, validates URLs and `sha256` hashes, downloads `.zip` packs in array order (`packs[0..N]`), unpacks them (later packs overwrite files from earlier packs), and checks `app.versionCode` for APK updates.
    - `DirectWeb`, `DirectFiles`, `DirectRules`, `NativeRules`, `NativeContent`:
      - Intercepts client HTTP/HTTPS traffic (`http://127.0.0.1/...`).
      - `DirectRules.call(...)` → `DirectRules.respond(...)` → `NativeRules.localRequest(method, url, body, headers)` → JNI `NativeRules.request(method, url, body, contentType)` (implemented in `libgame.so`).
      - **Key Modding Hook:** Because every simulated server API request passes through `DirectRules.respond()` / `NativeRules.localRequest()` in clean, readable smali (`smali_classes7`), custom server-side house rules (gacha overrides, reward multipliers, custom shop/party validation, etc.) can be intercepted/mutated in Java/smali right before or after `NativeRules.request()` without binary-patching `libgame.so`!
    - `PreparedGameTables`: Reads/decodes master tables (`mst`, `localized_texts`, `exvius/data/static/prepared_tables`).
    - `SaveSlots`, `SaveTransferActivity`, `SaveRestartActivity`: Multi-slot save manager (`files/slots/index.json` and `files/slots/<slot>/campaign.json`) and `.zip` Export/Import (`Download/Exvius Saves/`).

### What `scripts/build_release.py` Automatically Patches
Every time `python3 scripts/build_release.py build --tag <tag>` runs against an upstream APK:
1. **`AndroidManifest.xml`:**
   - Replaces all `com.exvius.vision.elvlin` → `com.exvius.vision.ebrown` (`package`, `<permission>`, `fileprovider`, `androidx-startup`, `localgame` provider authorities, and `save_restart` `taskAffinity`).
   - Sets `android:label="Exvius Custom"` on `<application>`, `Lapis`, and `DataDownloadActivity`.
2. **`apktool.yml`:** Updates `versionCode` and `versionName`.
3. **`DataUpdates.smali`:**
   - Repoints `LATEST` manifest URL to `https://raw.githubusercontent.com/the-ebrown/exvius-offline-beta/main/data/latest.json`.
   - Converts the two `String.startsWith("https://github.com/Elvlin/exvius-offline-beta/releases/download/")` checks into `String.matches("https://github\\.com/(Elvlin/exvius-offline-beta|the-ebrown/exvius-offline-beta)/releases/download/.+")`.
   - **Why both repos are allowed:** Avoids re-uploading 35 upstream `.zip` packs (~23.4 GB) to this fork. Upstream base packs stay pointed at `Elvlin/exvius-offline-beta`, while custom overlay packs and APK releases are served from `the-ebrown/exvius-offline-beta`.
4. **`DataDownloadActivity.smali`:** Changes header title `"Exvius Offline"` → `"Exvius Custom"`.
5. **Launcher Icons:** Generates all 18 legacy (`icon.png`) and adaptive (`icon_foreground.png` with `304/432` safe-zone geometry + `#240612` `icon_background.png`) PNGs across `ldpi`–`xxxhdpi` from `branding/icon_master.png`.
6. **Custom Smali/Resource Overrides (`overrides/apk/`):** If `overrides/apk/` exists, every file inside it is copied on top of `.build/apk_work/` right before `apktool b` compiles the APK. Put any custom smali edits under `overrides/apk/smali_classes7/...` or `overrides/apk/smali_classes8/...` so they survive clean rebuilds!

---

## 4. Game Data Packs: How Units, Gear, Items & Assets Load

Adding or modifying **units, gear, items, skills, summon banners, shops, recipes, localized text, and sprites** does **NOT** require a new APK build and does **NOT** require starting a new save. They are delivered via overlay `.zip` packs appended to `packs` in `data/latest.json` (and mirrored to `update/latest.json`).

### Strict `.zip` Path Allowlist (`DataPack.destination`)
`com.exvius.local.DataPack` strictly validates every entry path inside a `.zip` data pack. **Only these internal zip path prefixes are accepted** (anything else throws `IOException: Unsupported game data path`):

| Path inside `.zip` pack | Installed destination under `<dataRoot>/` | Typical contents |
| :--- | :--- | :--- |
| `static/<path>` | `exvius/data/static/<path>` | `prepared_tables/`, `mst_decoded/`, `text_decoded/`, unit sprites, icons, banners, event assets |
| `native/mst/<path>` | `mst/<path>` | Client master data tables (units, items, materia, skills, recipes, stats) |
| `native/localized_texts/<path>` | `localized_texts/<path>` | Localized unit/item/skill names & descriptions |
| `native/common_lang/<path>` | `common_lang/<path>` | Common language UI/data files |
| `native/en/<path>` | `en/<path>` | English banners, marquee, localized assets |
| `native/homeMarquee/<path>` | `homeMarquee/<path>` | Home screen marquee assets |
| `native/exvius/equipment-enhancement/<path>` | `exvius/equipment-enhancement/<path>` | Item World / equipment enhancement data |
| `metadata/registry.json` | `exvius/data/registry.json` | Offline server data registry |

*(Tip: To inspect the exact table schemas Elvlin uses for units, items, banners, and shops, download one of the small recent upstream packs from `data/latest.json`—such as `content-r45` (`exvius-content-r45.zip`, ~204 MB) or `nv-fragment-table` (`exvius-nv-fragments-r5.zip`, ~277 KB) or `quest-rewards-and-shop-text` (`exvius-quest-rewards-r6.zip`, ~656 KB)—into a scratch folder and inspect its zip layout and file formats!)*

---

## 5. Save File Format & Limits (`exvius-save-1`)

Exported saves (e.g., `save/exvius-beta-test-save.zip` and `save/exvius-custom-save.zip`) are standard `.zip` archives containing two plain UTF-8 JSON files:

1. **`manifest.json`:**
   ```json
   {
     "game": "exvius.offline",
     "format": "exvius-save-1",
     "source_slot": "Exvius Custom",
     "profile_name": "Exvius Custom",
     "exported_at": "2026-12-06T23:53:00-06:00",
     "entries": {
       "campaign.json": {
         "length": 49423,
         "sha256": "<hex sha256 of exact campaign.json bytes>"
       }
     }
   }
   ```
2. **`campaign.json`:**
   - Top-level keys: `version`, `meta`, `identity`, `rank`, `currencies`, `profile`, `emblem_event`, `counts`, `orbs`, `roster`, `vision_cards`, `party`, `inventory`, `mailbox`, `login_bonus`, `catchup`, `anniversary`, `progress`, `beasts`, `beast_decks`, `gacha`, `records`, `notices`, `quest_progress`, `daily_quest`, `exvius_party_register`, `exvius_mission_unlock`.
   - **Currency Caps (`currencies`):**
     - `gil`: Max **`1,000,000,000`** (1B; note sitting at exact 1B can block selling items in FFBE until some is spent).
     - `lapis_free`: Safe max **`999,999,999`** (`lapis_paid: 0`). Do **not** exceed signed 32-bit `INT_MAX` (`2,147,483,647`) or native `libgame.so` affordability pre-checks overflow negative.
   - **Save Compatibility:**
     - Official Beta saves import cleanly into `Exvius Custom`.
     - Once a save in `Exvius Custom` acquires **brand-new custom unit/item IDs** that don't exist in upstream's `mst/` tables, do not import that save back into upstream Beta.

Use `scripts/edit_save.py` whenever modifying saves so `manifest.json` lengths and SHA-256 hashes stay valid:
```bash
# Inspect a save zip:
python3 scripts/edit_save.py --in save/exvius-custom-save.zip --show

# Modify Gil / Lapis / Profile Name:
python3 scripts/edit_save.py \
  --in save/exvius-beta-test-save.zip \
  --out save/exvius-custom-save.zip \
  --gil 700,000,000 \
  --lapis 750,000 \
  --profile-name "Exvius Custom"

# Push straight to tablet's Download/Exvius Saves/ via adb (requires Auto Blocker temporarily OFF):
python3 scripts/edit_save.py --push save/exvius-custom-save.zip
```

---

## 6. Standard Release & Deployment Workflows

Always run commands from the repository root (`/Users/ebrown/workspaces/exvius-offline-beta`).
*Note: Since the user's tablet reads `main/data/latest.json` live on app launch, keep experimental/broken manifest work on a feature branch and only push to `main` once the corresponding GitHub Release asset is already uploaded!*

### Workflow A: Shipping a Custom Data Pack (Units, Gear, Items, Shops, Text)
*(No APK rebuild, no USB cable, tablet Auto Blocker stays ON.)*

1. Arrange modded files under a staging directory (e.g. `mods/custom-r1/`) using the valid `DataPack` prefixes (`static/...`, `native/mst/...`, `native/localized_texts/...`, etc.).
2. Build the pack `.zip` and update `data/latest.json` + `update/latest.json` (this automatically increments `revision` and recalculates `size`, `unpackedSize`, `sha256`, `downloadBytes`, and `installedBytes`):
   ```bash
   python3 scripts/build_release.py pack ./mods/custom-r1 --id custom-r1 --tag data-custom-r1
   ```
3. **Upload the `.zip` to GitHub Releases FIRST** (so the download URL is live before `latest.json` hits `main`):
   ```bash
   python3 scripts/build_release.py publish \
     --tag data-custom-r1 \
     --assets dist/exvius-custom-r1.zip \
     --notes "Custom units and items pack r1"
   ```
4. Commit and push `data/latest.json` and `update/latest.json` to `main`:
   ```bash
   git add data/latest.json update/latest.json
   git commit -m "Publish custom data pack r1"
   git push origin main
   ```
5. Open **Exvius Custom** on the tablet—it detects the higher `revision` and downloads `exvius-custom-r1.zip` automatically.

### Workflow B: Shipping a New APK Build (Engine / Smali House Rules or Upstream Rebase)
*(Increment `--version-code` above the previous release—`v0.2.4-custom.1` used `9138`, so next is `9139`.)*

1. Place any custom smali/resource changes in `overrides/apk/` (or update base APK from upstream).
2. Build, align, sign, verify, and update `release/app.json` + `data/latest.json` + `update/latest.json`:
   ```bash
   python3 scripts/build_release.py build --tag v0.2.4-custom.2 --version-code 9139
   ```
3. *(Optional local test)* With Auto Blocker briefly toggled off on the tablet:
   ```bash
   python3 scripts/build_release.py install
   ```
4. Publish the GitHub Release first, then push updated manifests to `main`:
   ```bash
   python3 scripts/build_release.py publish \
     --tag v0.2.4-custom.2 \
     --notes-file release/notes-v0.2.4-custom.2.md

   git add data/latest.json update/latest.json release/ README.md overrides/
   git commit -m "Release Exvius Custom v0.2.4-custom.2"
   git push origin main
   ```

### Workflow C: Moving to a New Elvlin Release (v0.2.14 and later)

Our changes come in two kinds, and both have to be re-applied to each new release:

| Kind | What | How it carries over |
| :--- | :--- | :--- |
| **APK patches** | Chain rules, Colosseum 250 points, Clash of Wills rules, Boost Skill HP ticks above 2.1B, friends EX+3, custom friends, single-launch updates, branding, aspect ratio, font | `build` applies all of them to whatever upstream APK it is given. Nothing is stored as a patched file. |
| **Data packs** | Boost Skill bonus abilities, JP base-tier remaps, chain-family badges | Upstream packs replace whole tables, so `new_release.py` rebuilds ours on the new tables. |

1. On a new branch, run the one command. It reads Elvlin's newest list, takes the newest copy of every file we change out of his packs (no whole packs; the first run downloads about 600 MB, kept in `.build/upstream`), runs every data script and tries every app patch:
   ```bash
   python3 scripts/new_release.py --out mods/custom-rNN
   ```
   It changes nothing else and ends with what needs work. `mods/custom-rNN` gets only the files that differ from what players would have without it.
2. Fix what it reports. A step that failed means upstream changed that table or code: re-derive the patch, never skip it silently. "Look at these by hand" lists files of ours that his release replaces and no script makes again. `chain_rules: []` in `branding/config.json` turns the chain rules off, e.g. if upstream ships its own.
3. Delete the folder and run it again with `--write`: his new packs go in `data/latest.json` and `update/latest.json`, before ours.
4. Build with `--version-code` at least upstream's and `--base-apk` the app it saved in `release/`, test on the tablet, then follow Workflows A and B to publish.

It also rebuilds a pack after a change in our own scripts, with no new release: then the result has just that change. **A new data script must be added to `run_all` in `new_release.py`.** `scripts/upstream_packs.py PATTERN` shows which packs have a file.

**Adding a new `libgame.so` patch:** write it as its own pattern-matched script that exits if it can't find its spot, then add it to `NATIVE_PATCHES` in `scripts/build_release.py`. `build` and `check` both use that list.

---

## 7. Published Custom Data Packs & Table Modding Notes

- **`data-custom-r1` (`revision: 46`) & `data-custom-r2` (`revision: 47`):**
  - Fixed *A Shield to Protect Friends Daisy* (`810004607`) `Cover - Physical` ability awakening crash: cloned `709020`/`709021` to Daisy-owned `1800018172`/`1800018173` (`iUIxB65H = 1800018171`), repointed recipes `810202025`/`810202026` (with rebuilt `M9K0SJgR.i`), updated her 4 Sorcery multicast/stance exclude lists, added `F_ABILITY_EXPLAIN_MST` (`Ver404_7FGj2bCh.dat`) rows, and added English text to `Ver252_eSB5Ry3E.dat`, `Ver269_8GJBzdQV.dat`, and `mst_text.bin`.
  - Remapped 211 unmapped JP `iUIxB65H` base-tier IDs in `F_ABILITY_MST` (including Rain & Lasswell's *Undermine - Crimson and Azure* sub-abilities `1800030151/53/55/57` → `1800030149`).
  - Reproducible builder: `scripts/patch_ability_awakenings.py`.
- **Important Client Table Gotchas:**
  - `native/mst/Ver*.dat` and `native/localized_texts/en/Ver*.dat` in `exvius-offline-beta` are **plain UTF-8** (NDJSON for `.dat` master tables, `KEY^VAL^VAL` for text tables).
  - **Every new ability ID added to `F_ABILITY_MST` MUST also have a matching row in `F_ABILITY_EXPLAIN_MST` (`Ver404_7FGj2bCh.dat`)**, or tapping the unit on the Unit screen segfaults.
  - **`native/localized_texts/en/mst_text.bin`** (`EXVTXT01` magic, FNV-1a 64-bit open-addressing linear-probing hash table) caches all 143 localized text files and stores each `.dat` file's byte length; update it whenever adding new text keys so `libgame.so` loads them directly via mmap.
  - **`F_SUBLIMATION_RECIPE_MST`** (`Ver276_M9K0SJgR.dat`) requires a matching binary index **`native/mst/M9K0SJgR.i`** (primary `(recipe_id, offset, len)` + secondary `(j1z0Nxo9, hxu12ZFS) -> recipe_ids`).

---

## 8. House Rules Posts (Notices)

- **Every new custom change gets a post.** Posts are `house_rules/*.html` (plain words, a summary line, then tables and bullets). Also add a row to `01-overview.html` with the post's exact title and its tab; `build_notices.py` stops if they don't match.
- The first line of a post holds its `id` (909501-909599), `switch_index` (1951 and up), title, tag, `tab` (Events, Summons, Campaigns or Important) and UTC date. **Never reuse an id or switch index**: saves remember which posts were read.
- `scripts/build_notices.py` adds them to Elvlin's posts and writes `static/client/custom-rules.apk` (which also holds the custom friends). It is data only, no app build. `new_release.py` runs it for each new Elvlin release; without that, our copy would hide his newer posts.
- `scripts/patch_native_notice_tabs.py` (part of every build) makes the server use the `tab` of each post in the `important` list, and the game sort them: our posts all stay in that list. On an app without it they all show in Important. Posts in the `entries` list always show in Change Log. Release the posts together with an app that has the patch.
- `patch_web_pages` in `build_release.py` keeps post pages inside the centered 9:16 frame.
- Gear bonuses: `scripts/patch_gear_bonuses.py`, with the matching table in `house_rules/02-gear.html`.
- Summon odds: `scripts/patch_summon_odds.py` doubles the featured units' odds on Lapis summons and adds the changed summon files to `custom-rules.apk`. **Always run it after `build_notices.py`**, which writes that file from scratch; `new_release.py` does both. Post: `house_rules/10-summon-odds.html`.
- Older units' NV+ forms and EX Bonus: `scripts/patch_unit_upgrades.py` (needs `patch_gear_bonuses.py`'s ability table as the newest `--base`, and the unit art archives). Post: `house_rules/11-older-units.html`. `new_release.py` runs it and gets the archives.
- Multi-touch in battle: `scripts/patch_native_multitouch.py` (part of every build). Units launch when a finger lands, not when it lifts, once two fingers are down; one finger alone still launches on lift, because only then can the game tell a tap from a swipe. Post: `house_rules/12-multi-touch.html`.
- Memory Fragment shops: `scripts/patch_fragment_shops.py` lists 13 World of Visions shops on Shop > Exchanges (data; banners in `branding/fragment-shops`), and `scripts/patch_native_fragment_shops.py` (part of every build) shows a shop only while the player holds its fragments. **Release both together**: with an older app all 13 are always listed. No event gives the fragments of Exalted Foes or Guiding the Emblem of Roto, so the post names 11. Post: `house_rules/13-fragment-shops.html`.
- Clash of Wills. Post: `house_rules/07-clash.html`.
  - Banners: `scripts/draw_clash_banners.py` makes the list banner and the event picture from one piece of art; each boss's `--over` and `--scale` are in `mods/cow_banners/manifest.json`. `scripts/patch_clash_banners.py` adds them to `custom-rules.apk`, on a copy without banners, so **run it after `build_notices.py`** and the other scripts that write that file.
  - `scripts/patch_clash_tables.py` gives each boss its own ranking list and gambits. Run it on unpatched tables only.
  - Help pages: `scripts/draw_clash_help.py` draws them, `scripts/patch_clash_help.py` adds them. The game finds help pictures only inside its archives (`tuto2.cpk`), never as separate files.
  - `scripts/patch_clash_forms.py` gives each boss its evolved form on tier 5 (levels 80-99), like the preview. Looks only. **Run it after `patch_event_drops.py`**, which puts the battle list in `custom-rules.apk`.
  - `scripts/patch_clash_placement.py` puts Aldhibah's base form in its place: his layout file in `Ver87_monster_sg_common.cpk` was off. Adds that 17 MB archive to the pack.
  - `scripts/patch_clash_options.py` adds Aldhibah's missing challenge option 8004. The options screen only scrolls right with an even number of options; with 7 the last one covered the Party button.
  - End Season: ends the season of the boss on screen, inside the game. Same rules as the save tool (`scripts/clash_seasons.py`, `mods/clash/season_rewards.json`).
    - `scripts/patch_native_clash_layout.py` (part of every build) turns Ranking Details into End Season, puts Help in the top row and moves this screen's title bar left. The bar is drawn in front of the buttons, so nothing can sit on top of it.
    - A tap calls `LocalGameBridge.clashSeason()`. The window and the save change are our own Java code in `java/src`; `scripts/build_java.py` (part of every build) compiles it and adds it as one more `classesN.dex`. `java/stubs` has outlines of the Android and app classes it uses. The save swap and restart are Elvlin's import (`SaveSlots`, `SaveTransferActivity`), which keeps a recovery copy.
    - **Change the rules in both places** (`ClashRules.java` and `clash_seasons.py`), then run `scripts/test_clash_season.py` on a save: both must give the same result.
    - `scripts/patch_clash_season_button.py` puts the button's picture in `Ver202_resources.cpk`. Without that data the button still shows "Ranking Details".
  - The folder banner is `mods/cow_banners/cow_base_banner.png`; `patch_clash_banners.py` copies it too. One Memory Fragment shop uses the same picture. A second version of Morturrim is kept in `mods/cow_banners/alternates`.
- Soul Palace Eltira (area 910, "tower", party type 6). In the fixes post, `house_rules/09-fixes.html`. **App and data belong together**: with only one of them the tower still crashes.
  - `scripts/patch_native_tower_espers.py` (part of every build) sends the tower parties' espers (`vDh8zIR7`) and gear (`UR9Ng3wk`), which Elvlin's server leaves out.
  - `scripts/patch_tower_battle_art.py` adds eight missing `battle_tower_*` pictures to `Ver162_resources_tutorial.cpk`.
  - `scripts/patch_tower_texts.py` adds nine missing texts to `Ver264_0ThfQQWd.dat` and `Ver265_0ThfQQWd.dat`, the table with all interface texts. `mst_text.bin` doesn't hold that table.
- World of Visions scoring and rewards. Post: `house_rules/14-world-of-visions.html`.
  - `scripts/patch_event_scoring.py` gives events their original points and reward list (in `custom-rules.apk`; **run it after `build_notices.py`**, `new_release.py` does). It needs an app with `scripts/patch_native_event_scoring.py` (part of every build), which reads the points per area. "No limit" for damage is 100,000,000 (`NO_CAP`): the app patch then turns on the server's own no-limit switch and ranks the damage against 290,000 points, because a rank is points divided by the limit (each fifth is one rank) and the overall rank is the worst one. Sources are the "Scoring Rules" on the Exvius Wiki.
  - `scripts/patch_event_drops.py` gives the bosses of seven events their missing materials, medals and fragments (also in `custom-rules.apk`, also **after `build_notices.py`**). Match battles by boss name: the wiki numbers some differently.
  - `scripts/patch_event_ranking.py` adds the top ranking rewards to the end of the points lists, since the server never pays ranking rewards, and names recipes and emblems on the rewards page. New row numbers must be free in both the app's and the server's list; players' saves remember them, so **never change the ones already released**. It also adds the fragments of the unit that Dark Visions 35-37, 39-48 and 52-54 give (`FRAGMENTS`, a house rule: keep one copy, dismantle the rest, reach 350).
  - `scripts/patch_native_event_switch.py` (part of every build): event screens follow the event opened last, not the first one since the app started.
  - The maps of Cast from Paradise and Dark Visions 38 and 46 (JP) were ours too; Elvlin has the same fixes since v0.2.14 and data r59, so that script is gone.
  - Dark Visions rounds 1 to 32 and Abyss 7 (area 2006) are in the same two scripts. Post: `house_rules/15-dark-visions.html`. Rounds with a number in their name (JP rounds, 44) have Elvlin's own scoring and only get ranking rewards, without emblem (`LIKE`, `REWARDS`). No boss ever dropped Dark Matter: it only comes from points. The Abyss banner is `branding/abyss-banner/event_dark_visions_abyss.png`, drawn by `scripts/draw_abyss_banner.py`; it goes to `native/en/sd/area/`.
  - Final bosses: `scripts/patch_dark_visions_bosses.py` (data, in `custom-rules.apk`; **run it after `patch_event_drops.py`**) gives rounds 12 (Asura), 14 (Phoenix), 15 (Ifrit), 17 (Odin) and 18 (Tetra Sylphid) Global's final boss. Elvlin's original battle tables are the Japanese ones, while the pictures (`v7aU2jer` in the capture info table), names and hints are Global's; the wiki's round numbers are the same as ours. A battle in `event_encounters.json` comes before the original tables. The boss gets a number that the game's texts have a name for.
  - Abyss lets everyone in: `scripts/patch_native_release_cutoff.py` (part of every build) and `scripts/patch_release_cutoff_text.py` (rule text; **adds to `mst_text.bin`, so it runs after `patch_monster_names.py`**). The rule's `14001:unit` bans every unit whose guide number (`QLfe23bu`) is at least that unit's, plus those units' Trust and Super Trust rewards; `14002:card` does the same for vision cards. Global-only units have numbers from 8000. The game checks it twice: for the badges (`ParadeUtil`) and when Depart is tapped (`MissionRuleChecker`). **Release app and data together**, or the text is wrong.
  - Estimates: clear points of the final battles in rounds 5 to 18 except 17 (the wiki has none), round 19 like round 20, Abyss 7's missing rewards from Abyss 9.
  - Stopping Marchenko (937 and 1017) is no points event: it was one challenge fight, and the game data still has its four mission rewards. Nothing to do.
- Event unit bonuses: `scripts/patch_event_bonuses.py` gives 39 events back the bonuses they had on Global. Units and amounts are in `mods/event_bonuses/bonuses.json`, from the wiki tables. Tried in the game: The Rage of Men (raid), The Desert Palace (series), Battle at Visectrum's Peak (World of Visions), Old Chaos Shrine (exchange). Post: `house_rules/16-event-bonuses.html`. In series events and raids the EX bonus counts only for the event's own units. It adds texts to `mst_text.bin`, so it runs after the other scripts that write that file.
  - World of Visions events also need `scripts/patch_native_event_bonus.py` (part of every build): the server paid bonuses only for the reward lists 65053 and 65058, although the party screen shows them for any event. **Release it together with their data.**
- Fragment trials (the Daily Fragment Challenge and 12 others): `scripts/patch_fragment_repeat.py` lets them use the Repeat menu. Data only, tried: repeated runs pay their fragments. Post: `house_rules/17-fragment-repeat.html`.
- Coin summons of five wave events (areas 1018, 1033, 1046, 1056, 1108) and the coins their battles drop: `scripts/patch_event_summons.py`, with prizes and odds in `mods/event_summons/summons.json`. Data only, in `custom-rules.apk`; **run it after `build_notices.py`, `patch_event_drops.py` and `patch_clash_forms.py`**. Prizes, costs and drops are the wiki's; odds and amounts are our estimates. A summon needs five things: its own file, the list with its groups, the raid list, the coin's offer and the link to the event. Post: `house_rules/18-event-summons.html`.
- Steel Castle Coins (area 9917, Equip. Enhance): `scripts/patch_steel_castle.py` makes each floor drop them (300 for ten floors) and adds a shop for the 18 weapons, their Enhancites and "+" recipes. In `custom-rules.apk`; **run it after `build_notices.py` and `patch_event_drops.py`**. Post: `house_rules/19-steel-castle.html`.
  - A shop's `category` in `permanent_shops.json` picks its page: 4 is "Clash of Wills Exchange Shops", 5 "Fragment Shops", none "Coin Exchange Shops".
  - Its banner is a row in the banner table (kind 18, link = shop number), from `scripts/patch_banner_table.py`. The game pairs banners with shops by position on the page, so the shops before ours have a row too. A banner also has to be open: the server opens those of events and every `banner_id` in `raid_summon_links.json`. If upstream adds shops, our shop gets another number and the script says so. The same script adds the points pages of the Season 5 series events (from `custom-r5`).
- House Rules button on the menu page (odds of featured units, the two chain rules). Post: `house_rules/20-settings.html`. **Release app and data together**: the odds files are data.
  - `scripts/patch_native_menu_button.py` (part of every build) shows the game's hidden Mail Magazine button under Bug Report and makes it open our list. `scripts/patch_menu_icon.py` puts a gear in `Ver112_resources_pretutorial.cpk`.
  - The list is `java/src` HouseRules.java. Choices are in the app's `files/house_rules.json`, not in the save, and count after a restart. The chain code asks the app once and remembers the answer; `patch_summon_odds.py` also writes `summon-odds-1x.apk` and `summon-odds-3x.apk`.
- Two engines since v0.2.14: `libgame_horizontal.so` is the same game with landscape layouts, picked in Options. `build` and `check` put every patch in both (`game_libs`). Its extra code block comes after the server's, so new code goes after `server_segment()`, never after "the last" segment.
- Layout fixes for v0.2.14 and later (part of every build). In the fixes post, `house_rules/09-fixes.html`.
  - `scripts/patch_native_layout_lookup.py`: his layout lookup put parts back where the layout file has them, after a page had moved them. It also stops the folders from adding the start of the list twice (NEW marks at the bottom of the banners).
  - `patch_hidden_bars` in `build_release.py`: hidden status and navigation bars no longer count as margins on screens that are 9:16 or wider.
  - `scripts/patch_native_page_text.py`: his web pages (rewards, Notices) size their text by the page's width, about 1.6 times as large on the tablet. This puts the fixed size of v0.2.13 back.
- Monster names: `scripts/patch_monster_names.py` fills in the monsters that have none, first with the name of another monster with the same Japanese name, then from `mods/monster_names/names.json`. **It adds to `mst_text.bin`, so it runs after the other scripts that write that file.** The same monster number does not mean the same name. It also corrects the titles and challenges of the series bosses (`mods/monster_names/texts.json`).
- Series boss banners: `scripts/draw_series_banners.py` draws six on Japanese art, `scripts/patch_series_banners.py` puts them in `Ver26_spdungeon2.cpk` (not 8 or 9: those also have an index by number, and without it the game shows "A loading error has occurred" on the Vortex). `F_ICON_MST` already names them. **The game never shows event banners from loose files**, only from archives named `spdungeon*`.
- Battle dialogue: `scripts/patch_battle_lines.py` fills about 1,900 message boxes in 610 scenes that showed `TELLER_...@0` / `MESSAGE_...@0`, from `mods/battle_lines/lines.json`. Only empty boxes; **run it after `patch_fragment_repeat.py`**, which changes the same two files. In the fixes post.
  - One scene number can have several scenes (start, end, at some HP): match number, skip flag, condition, parameter and commands together.
  - Empty boxes come in several forms (`0,` and `0,,1` and `0, ,"",1`). Global moved some events to new scene numbers (5000 is 1007, 5091 is 1066) and has their English there.
  - The other lines are our translations of the Japanese ones.
- Twinkling Treant (area 6998): `scripts/patch_twinkling_treant.py` keeps it open all year and moves it to the Event tab. In `custom-rules.apk`; **run it after `build_notices.py` and `patch_event_scoring.py`**. Post: `house_rules/21-twinkling-treant.html`. An event's `release`, `ends` and `vortex_tab` are in `event_archive.json`; a raid's dates are in `raid_archive.json` too. The winter Home is something else: the engine shows it when the tablet's month is December.
- EXP bonuses of gear and abilities (effect 45, such as "EXP x1.3"): `scripts/patch_native_unit_exp.py` (part of every build). The results screen only shows them; Elvlin's server gave every unit the same share. In the fixes post.
- `new_release.py` saying "ok" is not enough: compare what a step made with the last release. On v0.2.14 a step passed but silently left five events without our points.
- Friend Points: `scripts/patch_native_friend_points.py` (part of every build) patches both the special-mode helper (branching past the `rm`/`glory`/`survival` filter to the `+10` payout) and normal `MissionEndRequest` (`x5Unqg2d`, hooking `get_obj(req, "jQsE54Iz")` with a code cave that checks `dUX7Pt5i`/`w40YsHIz` and calls `add_currency(51, 10)`). Tried in-game on a story mission with a friend unit. Noted in `house_rules/06-friends.html`.
