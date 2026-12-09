# Verified BiS Item IDs & Live MST Schema Reference

## 1. Common Verified BiS Item IDs

### Vision Cards (`27:`)
- **She Who Harbors Darkness** (`401011101`) — `+80%` ATK/MAG, `+100%` LB, `+1,000` flat ATK/MAG (unconditional on L1/L2)
- **General Indomitable** (`401011401`) — Tank / DEF / SPR Vision Card

### CoW `Celestite ... of Will+` Armor & Accessories (`21:`)
*(Remember: every CoW piece on the same unit MUST use a different Tenet!)*
- **Head:** `Magister's Celestite Crown of Will+` (`1100000728`, +200 flat + `+100%` Chain Cap) · `Ruler's Celestite Crown of Will+` (`1100000729`, +500 flat)
- **Body:** `Ruler's Celestite Chainmail of Will+` (`1100000768`, +500 flat ATK/DEF) · `Conductor's Celestite Chainmail of Will+` (`1100000766`) · `Ruler's Celestite Regalia of Will+` (`1100000707`, +500 flat MAG/SPR)
- **Accessories:** `Magister's Celestite Signet of Will+` (`1100000735`, +200 flat + `+100%` Chain Cap) · `Emperor's Celestite Signet of Will+` (`1100000736`, +300 flat) · `Nomad's Celestite Signet of Will+` (`1100000738`, +100 flat + 3-race killers) · `Craftsman's Celestite Signet of Will+` (`1100000753`, +100 flat + 3-race killers)

### Top Weapons (`21:`)
- **1H Sword (TDW):** `Sword of Fate (Legend of Mana)` (`302016500`, 300 ATK) · `Astralayer Eos` (`302030300`, 256 ATK / 209 MAG)
- **2H Sword (TDH):** `Dark Excalibur` (`880000276`, 405 ATK)
- **2H Greatsword (TDH):** `True Raging Tempest` (`880000028`) · `Dark Apocalypse` (`303015600`, 405 ATK / 405 MAG)
- **1H Katana (TDW):** `Dark Masamune++` (`304009400`, 298 ATK)
- **2H Katana (TDH):** `Crimson Saber & Purple Lightning` (`880000029`)
- **1H Fist (TDW):** `Astraeus Arm+` (`1100000829`, 300 ATK) · `Dark Kaiser Knuckle++` (`309007400`, 295 ATK) · `Kaiser Knuckles (FFX-2)` (`309009100`)
- **2H Bow (MAG):** `Dark Artemis` (`312007600`)
- **2H Rod (MAG):** `Dark Wizard Rod` (`310013600`, 405 MAG)
- **2H Whip (MAG):** `Dark Sleipnir Tail` (`314004700`, 405 MAG)
- **1H Throwing (MAG):** `Pinwheel (FFVIII)` (`315025700`, 237 MAG)

### Core Materia (`22:`)
- **TDH ATK:** `Power of the Precursor` (`1500000276`, +100% ATK/DEF/TDH, 4-race killer) · `Dearest Memories` (`1500000267`, +100% ATK/MAG, +100% TDH ATK & MAG)
- **TDH MAG:** `Limits of Magic` (`1500000206`, +50% MAG/LB, +100% TDH MAG)
- **TDW ATK:** `Indomitable Warrior` (`1500000249`, +100% ATK/TDW) · `Accursed Being` (`1500000177`, +60% ATK, +50% TDW) · `Twin Blades That Change the World` (`881000158`, +50% TDW)
- **LB / Stat / Killer / Utility:** `Chaotic Malice` (`1500000272`, +150% ATK/MAG, +100% LB) · `Mythical Order` (`1500000223`, +50% ATK/MAG, Dragon/Insect/Fairy) · `Spectral Fields Forever` (`1500000184`, +50% ATK/MAG, Human/Reaper/Plant) · `Black Submarine` (`1500000185`, +50% ATK/MAG, Demon/Machina/Aquan) · `One Who Embraces Light and Darkness` (`881000123`, +50% all, 4-el res, 4 LB/T) · `Chains of Protection` (`1500000213`, +40% all, +20% all-el res, status null)
- **EX Ability Slot (`g5bs7Y4j == "1"`):** `Eye of the Storm` (`1500000277`, +500 all flat stats)

---

## 2. Live MST Column Mapping

Data root: `.build/cache/bis_data/` (`mst_decoded/` & `text_decoded/`, synced from `data/latest.json` via `audit_build.py --sync-data`).

| Table | Key Columns |
|---|---|
| `F_UNIT_MST` | `3HriTp6B` (unit_id), `woghJa61` (series/base_id), `taQ69cIx` (game_series), `9fW0TePj` (rarity), `5Mgpv8hJ` (`1`=NV, `2`=NV+), `I3SKJ4q0` (`1`=Brave Shift), `Uv6Rj1b0` (leader_skill_id), `GPUkhv72` (categories CSV), `yY7U9TsP` (equip types), `o7Ynu1XP` (ATK), `Y9H6TWnv` (MAG), `sa8Ewx3H` (SPR) |
| `F_EQUIP_ITEM_MST` | `J1YX9kmM` (equip_id), `8DZGF4Nn` (equip_type: `2`=Sword, `3`=GS, `4`=Katana, `6`=Rod, `7`=Bow, `12`=Whip, `13`=Throwing, `14`=Gun, `16`=Fist, `40`=Hat/Helm, `50`/`51`=Clothes/Armor/Acc, `60`=Accessory), `fUnkv59o` (`1`=2H), `t42Xb3jV` (abilities CSV) |
| `F_ABILITY_MST` | `Ga5V42LZ` (ability_id), `Isb1GDe2` (kind), `52KBR9qV` (`2`=pure passive), `t5Q4wZ7v` (conditions — `6@type:id@` uses OR logic for Trust passives), `2kq0BpnD` (effect types `@`-joined), `Ha9G5sCS` (params `@`-joined) |
| `F_SUBLIMATION_RECIPE_MST` | `hxu12ZFS` (old ability) → `Q1n9iYgz` (upgraded ability), `25oxcKwN` (unit IDs CSV — match both NV+ ID and `woghJa61` base ID) |

### Key Effect Types (`2kq0BpnD`)
- `1`: Base Stat % (`ATK,DEF,MAG,SPR,HP,MP`)
- `6`: Weapon Mastery (`wtype,ATK,DEF,MAG,SPR`)
- `13`: TDH ATK (`val,acc,twohand_ok`)
- `68`: LB Damage % (`val`)
- `69`: TDW (`stat_idx: 1=ATK, 3=MAG`, `val`)
- `70`: TDH MAG (`val,acc,twohand_ok`)
- `89`: Static/Flat Stats (`ATK,DEF,MAG,SPR,HP,MP`)
- `98`: Chain Limit Cap (`v[1]` = bonus %, e.g. `100` or `200`)

---

## 3. Common Series (`taQ69cIx`) & Category (`GPUkhv72`) IDs

- **Game Series:** `10004` FFIV · `10005` FFV · `10006` FFVI · `10007` FFVII · `10008` FFVIII · `10009` FFIX · `10010` FFX · `10015` FFXV · `11001` FFBE · `11010` WOTV FFBE
- **Categories:** `40000012` Anniversary (JP) · `40000014` Evocation · `40000018` Blessing of the Crystals · `40000019` The Rebellion · `40000023` The Gathering · `40000024` Royal Arms · `40000026` The Guardians · `40000027` Harbingers of Chaos · `40000028` Elite Soldiers · `40000031` The Saviors · `40000032` Flowers of the Battlefield · `40000033` Those Who Walk the Sword's Path · `40000901` The Transcendent
