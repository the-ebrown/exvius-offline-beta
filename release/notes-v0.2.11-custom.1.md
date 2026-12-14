## Exvius Custom v0.2.11-custom.1

Rebased onto upstream **Exvius Offline v0.2.11 Beta** (`versionCode: 9145`) with upstream data pack **`content-r54`** (Taivas animation crash fix, Step-Up/Guaranteed summons, wide summon banners, map quest recovery, Chronicle Battle Level 10 insignia/medal fix, Overdrive LB stacking, and Twinkling Treant refresh/objective fixes), paired with **`custom-r13`** to merge `r54`'s `mst_text.bin` with all 46 Boost Skill ability name/description entries from `custom-r12`.

### Custom Changes
- **Clash of Wills native client patches (`libgame.so`):**
  - Unlocks the Clash of Wills Difficulty screen (`isFirstTfaPlay` always false).
  - Custom Clash of Wills scoring, grade calculation, level-jump progression, and result-screen crash fix.
- **Tablet viewport (`9:16`):** Centered full-native-resolution `9:16` portrait viewport on wide screens/tablets.
- **Side-by-side branding:** Package ID `com.exvius.vision.ebrown`, **Exvius Custom** label, and Neo Vision crimson launcher icon.
- **Hybrid manifest:** Pulls `data/latest.json` from `the-ebrown/exvius-offline-beta` with upstream `r15`–`r54` packs + `custom-r1`–`custom-r13`.
