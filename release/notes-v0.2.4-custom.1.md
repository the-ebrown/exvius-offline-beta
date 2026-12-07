## Exvius Custom v0.2.4-custom.1 (Baseline)

Baseline release of **Exvius Custom** (`com.exvius.vision.ebrown`), built on top of upstream **Exvius Offline v0.2.4 Beta** (data `r45`).

### Changes from Upstream
- **Side-by-side installation:** Isolated Android package ID (`com.exvius.vision.ebrown`) so it installs cleanly alongside both stable `Exvius Offline` and `Exvius Offline (beta)` with independent storage and save slots.
- **Custom Neo Vision branding:** Distinct launcher name (**Exvius Custom**) and crimson Neo Vision crystal launcher icon across all legacy and adaptive DPI buckets.
- **Hybrid manifest & release updates:** Pulls `data/latest.json` from `the-ebrown/exvius-offline-beta` while allowing base game data packs (`r15`–`r45`) from upstream `Elvlin/exvius-offline-beta` alongside custom overlay packs and APK updates from this fork.
