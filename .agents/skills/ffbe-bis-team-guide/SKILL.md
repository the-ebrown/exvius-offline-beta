---
name: ffbe-bis-team-guide
description: >-
  Use this skill when creating, auditing, or updating FFBE BiS team guides in
  docs/teams/ for series-locked content (e.g. FFVII, FFVIII, FFXV),
  category-locked content (e.g. Anniversary (JP) 40000012, The Transcendent, The
  Guardians), or unit showcase teams. Verifies every build against live game
  data synced from this repo's data/latest.json (upstream r48+ and custom-r*
  packs) for NV+ EX+3 Lv.130 600% stat caps, TDH/TDW, LB, Chain Cap, Trust OR
  passives, and CoW Tenet uniqueness.
---

# FFBE BiS Team Guide Builder & Auditor (Exvius Custom)

Build and mathematically verify **FFBE NV+ EX+3 (Lv.130)** team guides in `docs/teams/` against the live game data synced from this repository's `data/latest.json` into `.build/cache/bis_data/` (combining upstream packs + all `custom-r*` overlay packs).

## Core Gearing Rules (Never Skip)

1. **NV+ vs. NV Stat Caps:**
   - **NV+ Awakened (`5Mgpv8hJ == "2"`, Lv.130):** **`600%`** Base Stat % (ATK/MAG/DEF/SPR/HP/MP), **`400%`** TDH/TDW, **`300%`** LB Damage, **`+200%`** Chain Limit (`6x` total = `+500%` bonus; only special passives like True King Noctis's `Dual Blade Mastery -Fury-` exceed `6x` to `8x`).
   - **Regular NV (`5Mgpv8hJ == "1"`):** **`400%`** Base Stat %, **`400%`** TDH/TDW, **`300%`** LB, **`+200%`** Chain Limit, **no EX Ability slot**.
2. **Trust Passive (`L101`) `OR` Logic:** Equipping **either** the unit's TMR **or** STMR activates the Trust Passive. Never waste two slots equipping both unless both are genuinely BiS.
3. **TDW vs. TDH Kit Verification:** Always inspect each unit's actual passives in `.build/cache/bis_data/` before choosing gear:
   - `Dual-Wield Attacker` units have innate TDW + **`+200%` innate Chain Cap** → equip 2× 1H weapons, TDW materia, and **`Ruler's Celestite Crown of Will+`** (`1100000729`, `+500` flat) instead of wasting Head on `Magister's`.
   - `Two-Handed Attacker` units have innate TDH + **`+100%` innate Chain Cap** → equip a 2H weapon (or highest-MAG 1H weapon for MAG TDH), TDH materia, and one **`Magister's`** piece (`1100000728` Crown or `1100000735` Signet) to hit `+200%` Chain Cap.
4. **CoW `Celestite ... of Will+` Tenet Uniqueness:** Every Clash of Wills piece on a single unit must have a **different Tenet** (`Ruler's`, `Emperor's`, `Magister's`, `Nomad's`, `Craftsman's`, `Conductor's`, `Hermit's`, `Champion's`). Duplicate Tenets on the same unit do **not** stack.
5. **Slot Separation:** `Ability 1–4` use regular materia only (`g5bs7Y4j == "0"`); `EX Ability` uses EX Abilities only (`Eye of the Storm` `1500000277`, `+500` all flat).
6. **Sublimation Chains:** Always walk `F_SUBLIMATION_RECIPE_MST` matching `25oxcKwN` against **both** the NV+ unit ID and the base series ID (`woghJa61`) so `+2`/`+4` masteries are counted accurately.
7. **Exvius Custom Grants & Presets:** When the user asks to grant a team's units, pearls, fragments, gear, materias, or Vision Cards, create or update a JSON preset in **`mods/presets/<team-name>.json`** (matching the schema used by `mods/presets/cannon-team.json`). Presets are automatically picked up by both:
   - Local Wi-Fi Web Save Editor: `python3 scripts/save_server.py`
   - CLI Save Editor: `python3 scripts/edit_save.py --apply-preset mods/presets/<team-name>.json ...`

---

## Step-by-Step Procedure

### 0. Sync Live Game Tables (First Run or After Any `data/latest.json` Update)
Pull the 14 latest `.ndjson` tables directly from `data/latest.json` (newest pack first, including `custom-r*` overlays) into `.build/cache/bis_data/`:

```bash
python3 .agents/skills/ffbe-bis-team-guide/scripts/audit_build.py --sync-data
```

*(Optional — for Web Gemini Gems or NotebookLM, export compact plain-English catalogs + a single raw zip into `dist/web-bis-bundle/`:)*
```bash
python3 .agents/skills/ffbe-bis-team-guide/scripts/audit_build.py --export-web-bundle
```

### 1. Survey Eligible Units & Verify Categories / Series
Never guess which units belong to a series or category (for example, `Anniversary (JP)` is literal category `40000012` and does **not** include the 9th/10th Anniversary Finale units). Run:

```bash
python3 .agents/skills/ffbe-bis-team-guide/scripts/audit_build.py --series 10008
python3 .agents/skills/ffbe-bis-team-guide/scripts/audit_build.py --category 40000012
```

See [references/bis-ids-and-schema.md](./references/bis-ids-and-schema.md) for common series/category IDs, MST column names, and verified BiS equipment/materia/VC IDs.

### 2. Inspect Unit Kits & Exact Skill Names
Verify each chosen unit's:
- Leader Skill (`F_LEADER_SKILL_MST`) and whether all 5 units match it
- Custom Boost Skills (e.g. `custom-r*` HP ticks, Barriers, LB fill, MP restore)
- Exact active skill names from `F_TEXT_ABILITY_NAME` (fields, imbues, breaks, weapon imperils, cover, mirage, heals)
- Exact TMR/STMR item IDs and equipment slot types (`8DZGF4Nn` — never put an accessory in Weapon 1!)

### 3. Mathematically Audit Every Build Before Writing
Verify every unit build using the audit script (pass a JSON file of builds):

```bash
python3 .agents/skills/ffbe-bis-team-guide/scripts/audit_build.py --audit path/to/builds.json
```

Confirm every unit prints **`OK`** with:
- `600%` Stat% (NV+) or `400%` Stat% (NV)
- `400%` TDH or TDW (matching the unit's actual kit)
- `300%` LB Damage
- `+200%` Chain Cap
- Zero duplicate CoW Tenets

### 4. Write the Guide in `docs/teams/`
Save the guide in `docs/teams/` (and link it in `docs/teams/README.md`) following the standard 5-section layout:
1. **Optimal 5-Unit Lineup** (table with IDs, primary stat, Leader/Boost Skills, Core Job, element strategy, flex swaps)
2. **Verified BiS Gear Table** (including a **`Verified NV+ Caps`** bottom row with exact raw % totals)
3. **Fast Clear Turn Order** (1-Turn / 2-Turn burst using exact verified skill names)
4. **Sustained Multi-Turn Trial Rotation** (Turn 3+ refresh loop, tank/mitigation/MP upkeep)
5. **Unit / TMR / STMR ID Reference Table**
