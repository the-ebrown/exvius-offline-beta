## Exvius Custom v0.2.7-custom.1

Rebased onto upstream **Exvius Offline v0.2.7 Beta** (`versionCode: 9141`) with upstream data pack **`content-r50`** (Halloween Candy Corn rewards, fragment conversion additions, Story Event banners, NV Material Shop Blue Pearls, Hein's Castle bonuses, Schnee/A Time for Revenge map fixes, JP Dark Visions rounds, and Season 2 Paladia Lasswell), while preserving **`custom-r9`** (zero file overlap with `content-r50`).

### Custom Changes
- **Tablet viewport (`9:16`):** Centered full-native-resolution `9:16` portrait viewport on wide screens/tablets.
- **Side-by-side branding:** Package ID `com.exvius.vision.ebrown`, **Exvius Custom** label, and Neo Vision crimson launcher icon.
- **Hybrid manifest:** Pulls `data/latest.json` from `the-ebrown/exvius-offline-beta` with upstream `r15`–`r50` packs + `custom-r1`–`custom-r9`.
