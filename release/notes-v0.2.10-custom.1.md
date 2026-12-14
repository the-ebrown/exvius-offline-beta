## Exvius Custom v0.2.10-custom.1

Rebased onto upstream **Exvius Offline v0.2.10 Beta** (`versionCode: 9144`) with upstream data pack **`content-r53`** and **`custom-r12`** (211 JP `iUIxB65H` base-tier remaps + 13 Boost Skills 109–113 with self-only area label fix; Daisy now uses upstream `r53`'s official awakening fix, and `custom-r9`'s 916 chain-family badges remain intact).

### Custom Changes
- **Clash of Wills native client patches (`libgame.so`):**
  - Unlocks the Clash of Wills Difficulty screen (`isFirstTfaPlay` always false).
  - Custom Clash of Wills scoring, grade calculation, level-jump progression, and result-screen crash fix.
- **Tablet viewport (`9:16`):** Centered full-native-resolution `9:16` portrait viewport on wide screens/tablets.
- **Side-by-side branding:** Package ID `com.exvius.vision.ebrown`, **Exvius Custom** label, and Neo Vision crimson launcher icon.
- **Hybrid manifest:** Pulls `data/latest.json` from `the-ebrown/exvius-offline-beta` with upstream `r15`–`r53` packs + `custom-r1`–`custom-r12`.
