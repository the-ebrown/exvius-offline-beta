## Exvius Custom v0.2.9-custom.1

Rebased onto upstream **Exvius Offline v0.2.9 Beta** (`versionCode: 9143`) with upstream data pack **`content-r52`** (restored ability descriptions and awakening previews, Christmas Thief Xon's Holiday Heist and Share the Spoils +1/+2 awakening links, Asura's realm floor maps, event currency on repeat farming clears, and Village of Ambel's Windy Heights access), paired with **`custom-r11`**.

`content-r52` replaces 10 of the table files the custom packs patch. **`custom-r11`** rebuilds them as `r52` plus the custom changes, so both sets of fixes are kept:
- Daisy's *Cover - Physical* awakening fix, the 211 JP base-tier ability remaps, and the Boost Skills (228 changed and 25 added ability rows, 25 description rows, Daisy's 2 awakening recipes, rebuilt recipe index).
- All 50 custom ability names and descriptions in `mst_text.bin`, on top of `r52`'s text.
- Chain family badges (`custom-r3`) are unaffected by `r52`.

### Custom Changes
- **Tablet viewport (`9:16`):** Centered full-native-resolution `9:16` portrait viewport on wide screens/tablets.
- **Side-by-side branding:** Package ID `com.exvius.vision.ebrown`, **Exvius Custom** label, and Neo Vision crimson launcher icon.
- **Hybrid manifest:** Pulls `data/latest.json` from `the-ebrown/exvius-offline-beta` with upstream `r15`–`r52` packs + `custom-r1`–`custom-r11`.
