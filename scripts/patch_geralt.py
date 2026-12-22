#!/usr/bin/env python3
"""
Build custom unit: NV+ Geralt of Rivia [The White Wolf] (The Witcher)
Layered cleanly on top of mods/custom-r16 and .build/r56_r57_base.

Outputs:
  - mods/custom-r17/   (complete MST + localized text + mst_text.bin overlay)
  - mods/presets/geralt-witcher.json  (save-editor grant preset)

Unit IDs (custom 891xxxxxx namespace, Brave Shift NV+):
  - 891009907 : Geralt of Rivia (NV Base)
  - 891009917 : Geralt of Rivia (NV Brave Shift)
  - 891009927 : Geralt of Rivia (NV+ Base — School of the Wolf, TDH Sword / Signs)
  - 891009937 : Geralt of Rivia (NV+ Brave Shift — White Wolf Unleashed, TDW Swords)

Gear / VC / Leader Skill IDs:
  - 880009901 : Aerondight (TMR 1H Sword, 310 ATK)
  - 880009902 : Wolf School Medallion (STMR Accessory)
  - 401099901 : Kaer Morhen's Twilight (NV+ Vision Card, max-stat at Lv.1)
  - 190009901 : Wolf School Legacy (Leader Skill: +1500% ATK/MAG, +750% DEF/SPR)
"""

from __future__ import annotations

import json
import shutil
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE_R56 = ROOT / ".build" / "r56_r57_base"
BASE_R16 = ROOT / "mods" / "custom-r16"
OUT_DIR = ROOT / "mods" / "custom-r17"
PRESET_OUT = ROOT / "mods" / "presets" / "geralt-witcher.json"

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_ability_awakenings import build_sublimation_index, patch_mst_text_bin  # noqa: E402

# ---- Custom IDs -------------------------------------------------------------------------------------------
U_NV_BASE = "891009907"
U_NV_BS = "891009917"
U_NVP_BASE = "891009927"
U_NVP_BS = "891009937"

# Phase 1 placeholder battle rig (Clive, dark-armored fire swordsman) — swapped in Phase 3
SPRITE_BASE = "216000107"
SPRITE_BS = "216000117"

EQ_TMR = "880009901"      # Aerondight (1H Sword)
EQ_STMR = "880009902"     # Wolf School Medallion (Accessory)
MAT_EX_MUT = "881009901"  # Mutagen Generator (EX Ability: +50% Killer Cap vs all 12 races)
VC_ID = "401099901"       # Kaer Morhen's Twilight (Lv.1 max)
LS_ID = "190009901"       # Wolf School Legacy
LS_ABI_ID = "189909900"   # Leader Skill passive ability

LB_BASE_ID = "891009907"
LB_BS_ID = "891009917"

# Ability ID block (189909900..189909960 — guaranteed unused)
A_LS = "189909900"
# Passives
A_PASS_WOLF = "189909901"       # School of the Wolf (Base TDH + Sword Mastery + Killers)
A_PASS_STEEL = "189909902"      # Silver & Steel (BS Dual-Wield Swords + TDW + Flat ATK)
A_PASS_TRUST = "189909903"      # White Wolf's Oath (Trust OR: Aerondight / Medallion)
A_PASS_TCAST_B = "189909904"    # Triple Witcher Sign (Base T-Cast)
A_PASS_TCAST_S = "189909905"    # Triple Sword Arts (BS T-Cast)
# Boost Skill (Trial of the Grasses: 15% Max HP tick + 100% MP refill)
A_BOOST_PASS = "189909906"
A_BOOST_CAST = "189909907"
A_BOOST_DOT = "189909908"
# Witcher Signs (Base)
A_SIGN_IGNI = "189909910"
A_SIGN_AARD = "189909911"
A_SIGN_QUEN = "189909912"
A_SIGN_YRDEN = "189909913"
A_SIGN_AXII = "189909914"
# Awakenable Alchemy: Swallow & Thunderbolt (Base 400% -> +1 600% -> +2 800% -> +3 1000%)
A_ALCH_SW_0 = "189909915"
A_ALCH_SW_1 = "189909916"
A_ALCH_SW_2 = "189909917"
A_ALCH_SW_3 = "189909918"
# Alchemy 2: Black Blood & Golden Oriole
A_ALCH_BB = "189909919"
# Second Overdrive: White Wolf's Mutation (+1200 Flat ATK + 200% All-Killer Overdrive)
A_OD_MUTATION = "189909920"
A_OD_MUT_CAST = "189909921"
# Brave Shift actives
A_BS_WHIRL = "189909922"
A_BS_IGNI = "189909923"
A_BS_AARD = "189909924"
A_BS_DECOCTION = "189909925"
A_BS_DEC_CAST = "189909926"
# Equipment & VC passives
A_EQ_AERO_1 = "189909930"       # Aerondight: Monster Killers + TDH/TDW
A_EQ_AERO_2 = "189909931"       # Aerondight: +500 Flat ATK (Geralt only)
A_EQ_MED_1 = "189909932"        # Medallion: 100% Status + Death + LB + Auto-Quen
A_EQ_MED_2 = "189909933"        # Medallion: +500 Flat ATK (Geralt only)
A_EQ_MED_QUEN = "189909934"     # Auto-Quen cast (1-hit Mirage)
A_VC_1 = "189909935"            # Kaer Morhen's Twilight: +80% ATK/MAG, +100% LB
A_VC_2 = "189909936"            # Kaer Morhen's Twilight: +1000 Flat ATK
A_VC_3 = "189909937"            # Kaer Morhen's Twilight: +50% Beast/Demon/Undead/Dragon Killer
A_EX_MUTAGEN = "189909938"      # Mutagen Generator: +50% Phys/Mag Killer Cap vs all 12 races (eff=105)

# ---- Helpers ----------------------------------------------------------------------------------------------
def make_ability(
    aid: str,
    name: str,
    *,
    is_passive: bool = False,
    effs: list[str],
    args: list[str],
    targets: list[str] | None = None,
    areas: list[str] | None = None,
    mp: str = "0",
    elem: str = "0,0,0,0,0,0,0,0",
    frames: str = "",
    vfx: str = "",
    icon: str = "700000004",
    cond: str = "",
    unit_restrict: str = "",
    atk_type: str = "4",
) -> dict:
    n = len(effs)
    if targets is None:
        targets = ["3"] * n
    if areas is None:
        areas = ["0"] * n
    return {
        "Ga5V42LZ": aid,
        "G4L0YIB2": name,
        "52KBR9qV": "2" if is_passive else "8",
        "Z0EN6jSh": aid,
        "8cY9hejo": "0",
        "6p90IFnC": unit_restrict,
        "a4hXTIm0": "@".join(targets),
        "oPD4yL58": "@".join(areas),
        "oL6zdpD0": "0" if is_passive else "3",
        "Jn6BbR2P": elem,
        "Isb1GDe2": "4" if is_passive else atk_type,
        "J35nicFV": "0",
        "z1q8AIXD": "1",
        "yjY4GK3X": "4",
        "aR5i4ewA": "0",
        "KosY4a18": "1" if is_passive else "2",
        "Af2Pc0Jz": "4",
        "2kq0BpnD": "@".join(effs),
        "PI18xnkD": "@".join(["0"] * n),
        "Ha9G5sCS": "@".join(args),
        "H4zD2IQ5": mp,
        "5w1o9DPV": "3" if is_passive else "2",
        "5A8SmwyC": vfx,
        "a9DvZ70c": frames,
        "7irj9hAb": "0,0,1,0",
        "0HUPxDf1": icon,
        "t5Q4wZ7v": cond,
        "fwChg17k": "0",
        "iUIxB65H": "0",
        "58bfqWsR": "1",
    }


def append_ndjson_rows(src: Path, dst_dat: Path, dst_ndjson: Path | None, new_rows: list[dict], key_field: str | None = None) -> bytes:
    """Append new JSON rows (replacing any prior row with same key_field) and write both .dat and .ndjson."""
    existing_lines = src.read_bytes().splitlines()
    if key_field:
        new_keys = {str(r[key_field]) for r in new_rows}
        kept = []
        for raw in existing_lines:
            if not raw.strip():
                continue
            try:
                if str(json.loads(raw).get(key_field)) in new_keys:
                    continue
            except Exception:
                pass
            kept.append(raw)
        existing_lines = kept
    for r in new_rows:
        existing_lines.append(json.dumps(r, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    out = b"\n".join(existing_lines) + b"\n"
    dst_dat.parent.mkdir(parents=True, exist_ok=True)
    dst_dat.write_bytes(out)
    if dst_ndjson:
        dst_ndjson.parent.mkdir(parents=True, exist_ok=True)
        dst_ndjson.write_bytes(out)
    return out


def build_simple_index(dat_bytes: bytes, ver: int, key_field: str) -> bytes:
    """Build FFBE .i index for single-key tables (Da62x85q.i)."""
    recs = []
    pos = 0
    for raw_line in dat_bytes.splitlines(keepends=True):
        line_no_nl = raw_line.rstrip(b"\r\n")
        if line_no_nl:
            row = json.loads(line_no_nl)
            recs.append((int(row[key_field]), pos, len(line_no_nl)))
        pos += len(raw_line)
    out = bytearray()
    out += struct.pack("<IIH", 0xFFBE0000, ver, len(recs) & 0xFFFF)
    for k, off, ln in recs:
        out += struct.pack("<III", k, off, ln)
    out += struct.pack("<I", 0x0000FFBE)
    return bytes(out)


def build_lb_lv_index(dat_bytes: bytes, ver: int = 325) -> bytes:
    """Build FFBE .i index for F_LIMITBURST_LV_MST (0EvyjKh8.i)."""
    recs = []
    pos = 0
    for raw_line in dat_bytes.splitlines(keepends=True):
        line_no_nl = raw_line.rstrip(b"\r\n")
        if line_no_nl:
            row = json.loads(line_no_nl)
            recs.append((int(row["PR2HIc71"]), int(row["7wV3QZ80"]), pos, len(line_no_nl)))
        pos += len(raw_line)
    out = bytearray()
    out += struct.pack("<IIH", 0xFFBE0000, ver, len(recs) & 0xFFFF)
    for lb_id, lv, off, ln in recs:
        out += struct.pack("<IIII", lb_id, lv, off, ln)
    out += struct.pack("<I", 0x0000FFBE)
    return bytes(out)


def append_text_table(
    src_dat: Path,
    dst_dat: Path,
    dst_ndjson: Path,
    entries: list[tuple[str, str]],
) -> int:
    """Append KEY^VAL lines to a localized_texts .dat and matching {"key":...,"v":[...]} to .ndjson."""
    existing = src_dat.read_bytes().splitlines()
    new_keys = {k.encode("utf-8") for k, _ in entries}
    kept = [l for l in existing if l.split(b"^", 1)[0] not in new_keys]
    for k, v in entries:
        kept.append(f"{k}^{v}^{v}".encode("utf-8"))
    dat_bytes = b"\n".join(kept) + b"\n"
    dst_dat.parent.mkdir(parents=True, exist_ok=True)
    dst_dat.write_bytes(dat_bytes)

    nd_lines = []
    for raw in kept:
        if b"^" in raw:
            parts = raw.decode("utf-8", "replace").split("^")
            k = parts[0]
            v1 = parts[1] if len(parts) > 1 else ""
            v2 = parts[2] if len(parts) > 2 else v1
            nd_lines.append(json.dumps({"key": k, "v": [v1, v2]}, ensure_ascii=False, separators=(",", ":")))
    dst_ndjson.parent.mkdir(parents=True, exist_ok=True)
    dst_ndjson.write_text("\n".join(nd_lines) + "\n", encoding="utf-8")
    return len(dat_bytes)


def main() -> None:
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    (OUT_DIR / "native" / "mst").mkdir(parents=True)
    (OUT_DIR / "native" / "localized_texts" / "en").mkdir(parents=True)
    (OUT_DIR / "static" / "mst_decoded").mkdir(parents=True)
    (OUT_DIR / "static" / "text_decoded").mkdir(parents=True)

    # 1. Copy custom-r16's chain-family file directly so custom-r17 is a clean superset
    shutil.copy2(BASE_R16 / "native/mst/Ver298_wBnzcySj.dat", OUT_DIR / "native/mst/Ver298_wBnzcySj.dat")
    shutil.copy2(BASE_R16 / "static/mst_decoded/F_CHAIN_FAMILY_DETAIL_MST.ndjson", OUT_DIR / "static/mst_decoded/F_CHAIN_FAMILY_DETAIL_MST.ndjson")

    # 2. Load Clive template rows from F_UNIT_MST (r57)
    unit_templates = {}
    for line in (BASE_R56 / "native/mst/Ver402_SsidX62G.dat").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["3HriTp6B"] in ("216000107", "216000117", "216000127", "216000137"):
            unit_templates[r["3HriTp6B"]] = r

    # Categories: Fire(10000001), Wind(10000005), Phys(20000001), Rebellion(40000019), Sword's Path(40000033), Transcendent(40000901)
    geralt_cats = "10000001,10000005,20000001,40000019,40000033,40000901"
    geralt_units = []
    for tmpl_id, new_id, series_id, lb_id, spr_id, is_nvp, is_bs in [
        ("216000107", U_NV_BASE, U_NV_BASE, LB_BASE_ID, SPRITE_BASE, "1", "0"),
        ("216000117", U_NV_BS, U_NV_BS, LB_BS_ID, SPRITE_BS, "1", "1"),
        ("216000127", U_NVP_BASE, U_NV_BASE, LB_BASE_ID, SPRITE_BASE, "2", "0"),
        ("216000137", U_NVP_BS, U_NV_BS, LB_BS_ID, SPRITE_BS, "2", "1"),
    ]:
        u = dict(unit_templates[tmpl_id])
        u["3HriTp6B"] = new_id
        u["G4L0YIB2"] = "Geralt of Rivia"
        u["cnLF6Cz1"] = "Geralt of Rivia"
        u["woghJa61"] = series_id
        u["PR2HIc71"] = lb_id
        u["JPW8Vs40"] = new_id
        u["p7esQ2y3"] = spr_id
        u["5Mgpv8hJ"] = is_nvp
        u["I3SKJ4q0"] = is_bs
        u["yY7U9TsP"] = "2,3,4,40,41,50,51,52,60"  # Sword, GS, Katana, Hat, Helm, Clothes, Armor, Acc
        u["9mu4boy7"] = f"21:{EQ_TMR}:1:1000:10:30:50"
        u["C74EmZ1I"] = f"21:{EQ_STMR}:1:1000:0:0:1000"
        u["Uv6Rj1b0"] = LS_ID
        u["GPUkhv72"] = geralt_cats
        u["em5hx4FX"] = "2100,6200,900,450" if is_nvp == "2" else "1850,5400,900,450"
        u["o7Ynu1XP"] = "165,495,65,32" if is_nvp == "2" else "145,435,65,32"
        u["hn42BL3Q"] = "50,0,0,0,50,0,0,0"  # 50% Fire & Wind innate resist
        geralt_units.append(u)

    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver402_SsidX62G.dat",
        OUT_DIR / "native/mst/Ver402_SsidX62G.dat",
        OUT_DIR / "static/mst_decoded/F_UNIT_MST.ndjson",
        geralt_units,
        key_field="3HriTp6B",
    )

    # 3. F_UNIT_EXPLAIN_MST (+ Da62x85q.i)
    lore = "A mutated monster hunter of the School of the Wolf, known across the Continent as the White Wolf. Wielding steel for humans, silver for monsters, and Witcher Signs honed by alchemy, Geralt steps through the rifts of Lapis."
    explain_rows = [
        {"3HriTp6B": uid, "fYhnz5N9": lore, "J5QKL7tB": "Wind's howling.", "m2wD9e8P": "A contract's a contract.", "c4f1B8eM": "Good. That's done."}
        for uid in (U_NV_BASE, U_NV_BS, U_NVP_BASE, U_NVP_BS)
    ]
    ex_dat = append_ndjson_rows(
        BASE_R56 / "native/mst/Ver244_Da62x85q.dat",
        OUT_DIR / "native/mst/Ver244_Da62x85q.dat",
        OUT_DIR / "static/mst_decoded/F_UNIT_EXPLAIN_MST.ndjson",
        explain_rows,
        key_field="3HriTp6B",
    )
    (OUT_DIR / "native/mst/Da62x85q.i").write_bytes(build_simple_index(ex_dat, 244, "3HriTp6B"))

    # 4. F_UNIT_CLASS_UP_MST (NV -> NV+ awakening using standard Azure Pearls 20:1209002041:300)
    classup_rows = [
        {"3HriTp6B": U_NV_BASE, "t74crqAL": U_NVP_BASE, "7UR4J2SE": "3000000", "KCk8u0am": "20:1209002041:300", "9kzo8vjW": "null"}
    ]
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver279_60FtuAhp.dat",
        OUT_DIR / "native/mst/Ver279_60FtuAhp.dat",
        OUT_DIR / "static/mst_decoded/F_UNIT_CLASS_UP_MST.ndjson",
        classup_rows,
        key_field="3HriTp6B",
    )

    # 5. F_NV_EX_CLASS_UP_MST (EX+1..3 using standard Transcension Pearls 20:293000100 + grants Kaer Morhen's Twilight VC at EX+1 & EX+3!)
    nv_ex_rows = [
        {"JPW8Vs40": U_NV_BASE, "f8vk4JrD": "1", "7UR4J2SE": "250000", "3X2V5mxS": "700,50,120,30,30,30", "KCk8u0am": "20:293000100:1", "q4mpoKz2": "", "dX6cor8j": f"27:{VC_ID}:1:100:1"},
        {"JPW8Vs40": U_NV_BASE, "f8vk4JrD": "2", "7UR4J2SE": "500000", "3X2V5mxS": "550,40,95,25,25,25", "KCk8u0am": "20:293000100:2", "q4mpoKz2": "", "dX6cor8j": f"21:{EQ_STMR}:1:100:1"},
        {"JPW8Vs40": U_NV_BASE, "f8vk4JrD": "3", "7UR4J2SE": "750000", "3X2V5mxS": "400,30,75,20,20,20", "KCk8u0am": "20:293000100:2", "q4mpoKz2": "", "dX6cor8j": f"27:{VC_ID}:1:100:1"},
    ]
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver213_0vf1STU2.dat",
        OUT_DIR / "native/mst/Ver213_0vf1STU2.dat",
        OUT_DIR / "static/mst_decoded/F_NV_EX_CLASS_UP_MST.ndjson",
        nv_ex_rows,
    )

    # 6. F_LEADER_SKILL_MST (Wolf School Legacy: +1500% ATK/MAG, +750% DEF/SPR)
    ls_rows = [
        {"Uv6Rj1b0": LS_ID, "SVT5aU9n": "40000901:40000033:10000001:10000005", "Ga5V42LZ": A_LS}
    ]
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver61_hJRV5oB0.dat",
        OUT_DIR / "native/mst/Ver61_hJRV5oB0.dat",
        OUT_DIR / "static/mst_decoded/F_LEADER_SKILL_MST.ndjson",
        ls_rows,
        key_field="Uv6Rj1b0",
    )

    # 7. Abilities (F_ABILITY_MST + F_ABILITY_EXPLAIN_MST + F_CHAIN_FAMILY_DETAIL_MST + F_SUBLIMATION_RECIPE_MST)
    # Bolting Strike frames (9 hits): 42-6-6-6-6-6-6-6-6
    bs_frames = "42:6:6:6:6:6:6:6:6"
    tcast_base_list = "&".join([A_SIGN_IGNI, A_SIGN_AARD, A_SIGN_QUEN, A_SIGN_YRDEN, A_SIGN_AXII, A_ALCH_SW_0, A_ALCH_SW_1, A_ALCH_SW_2, A_ALCH_SW_3, A_ALCH_BB, A_OD_MUTATION])
    tcast_bs_list = "&".join([A_BS_WHIRL, A_BS_IGNI, A_BS_AARD, A_BS_DECOCTION, A_SIGN_QUEN, A_SIGN_YRDEN])

    all_monster_races = "1&2&3&4&5&6&7&8&9&10&11&12"
    all_200 = "&".join(["200"] * 12)
    monster_4 = "1&5&8&9"  # Beast(1), Demon(5), Undead/Reaper(8), Dragon(9)

    new_abilities = [
        # Leader Skill passive
        make_ability(A_LS, "Wolf School Legacy", is_passive=True, effs=["1"], args=["1500,750,1500,750,0,0,0"]),
        # Base Passive: School of the Wolf (+100% TDH ATK, +150% Sword Mastery, +150% Monster Killers, +50% LB)
        make_ability(A_PASS_WOLF, "School of the Wolf", is_passive=True, effs=["13", "6", "11", "68"], args=["100,25,2", "2,150,0,0,0,0,0,0", f"{monster_4},150&150&150&150,150&150&150&150", "50"]),
        # BS Passive: Silver & Steel (Dual Wield Swords + 100% TDW ATK + 150% Sword Mastery + 1000 Flat ATK + 50% LB)
        make_ability(A_PASS_STEEL, "Silver & Steel", is_passive=True, effs=["14", "69", "6", "89", "68"], args=["2", "1,100,0", "2,150,0,0,0,0,0,0", "1000,0,0,0,0,0", "50"]),
        # Trust Passive (OR: Aerondight 21:880009901 OR Wolf School Medallion 21:880009902)
        make_ability(A_PASS_TRUST, "White Wolf's Oath", is_passive=True, cond=f"6@21:{EQ_TMR}@21:{EQ_STMR}", effs=["1", "89", "68", "32"], args=["100,100,100,100,50,50,0", "500,0,0,0,0,0", "100", "10"]),
        # Triple Cast passives
        make_ability(A_PASS_TCAST_B, "Triple Witcher Sign", is_passive=True, effs=["53"], args=[f"3,0,{tcast_base_list}"]),
        make_ability(A_PASS_TCAST_S, "Triple Sword Arts", is_passive=True, effs=["53"], args=[f"3,0,{tcast_bs_list}"]),
        # Boost Skill: Trial of the Grasses (15% Max HP per-turn tick + 100% MP refill, caster-attached eff=132 so it survives boss dispel!)
        make_ability(A_BOOST_PASS, "Trial of the Grasses", is_passive=True, effs=["103"], args=[f"{A_BOOST_CAST},0,1"]),
        make_ability(A_BOOST_CAST, "Trial of the Grasses", effs=["64", "132", "132", "132", "132", "132"], args=["0,100", f"1,{A_BOOST_DOT},1", f"2,{A_BOOST_DOT},1", f"3,{A_BOOST_DOT},1", f"4,{A_BOOST_DOT},1", f"5,{A_BOOST_DOT},1"], targets=["3"]*6, areas=["0"]*6),
        make_ability(A_BOOST_DOT, "Trial of the Grasses - Venom Tick", effs=["35", "64"], args=["15,0", "0,100"], targets=["1", "3"], areas=["1", "0"]),
        # Witcher Signs
        make_ability(A_SIGN_IGNI, "Sign: Igni", mp="60", elem="1,0,0,0,0,0,0,0", frames=bs_frames, atk_type="1", effs=["1", "33", "95", "149"], args=["0,0,0,0,0,0,28000,0", "-150,0,0,0,0,0,0,0,1,4", "100,0,0,0,0,0,0,0,4,1", "0,40&0&0&0&0&0&0&0,1,4,1"], targets=["1", "1", "3", "3"], areas=["1", "1", "0", "1"]),
        make_ability(A_SIGN_AARD, "Sign: Aard", mp="60", elem="0,0,0,0,1,0,0,0", frames=bs_frames, atk_type="1", effs=["1", "33", "24", "59"], args=["0,0,0,0,0,0,28000,0", "0,0,0,0,-150,0,0,0,1,4", "0,-89,0,-89,4,1", "100"], targets=["1", "1", "1", "1"], areas=["1", "1", "1", "1"]),
        make_ability(A_SIGN_QUEN, "Sign: Quen", mp="80", effs=["127", "54", "18", "3"], args=["50000,3", "3,3", "80,3", "0,200,0,200,3,1,0"], targets=["2", "2", "2", "2"], areas=["1", "1", "1", "1"]),
        make_ability(A_SIGN_YRDEN, "Sign: Yrden", mp="70", effs=["143", "149"], args=["2,-35,4", "1,40&0&0&0&40&0&0&0,1,4,1"], targets=["1", "1"], areas=["1", "1"]),
        make_ability(A_SIGN_AXII, "Sign: Axii", mp="65", effs=["24", "125"], args=["-89,0,-89,0,4,1", "10000"], targets=["1", "3"], areas=["1", "0"]),
        # Awakenable Alchemy: Swallow & Thunderbolt (400% -> 600% -> 800% -> 1000%!)
        make_ability(A_ALCH_SW_0, "Swallow & Thunderbolt", mp="90", effs=["3", "136", "92"], args=["400,400,400,400,3,1,0", "200,3", f"{monster_4},100&100&100&100,100&100&100&100,3"], targets=["2", "2", "2"], areas=["1", "1", "1"]),
        make_ability(A_ALCH_SW_1, "Swallow & Thunderbolt +1", mp="90", effs=["3", "136", "92"], args=["600,600,600,600,4,1,0", "250,4", f"{monster_4},125&125&125&125,125&125&125&125,4"], targets=["2", "2", "2"], areas=["1", "1", "1"]),
        make_ability(A_ALCH_SW_2, "Swallow & Thunderbolt +2", mp="90", effs=["3", "136", "92"], args=["800,800,800,800,4,1,0", "275,4", f"{monster_4},150&150&150&150,150&150&150&150,4"], targets=["2", "2", "2"], areas=["1", "1", "1"]),
        make_ability(A_ALCH_SW_3, "Swallow & Thunderbolt +3", mp="90", effs=["3", "136", "92"], args=["1000,1000,1000,1000,5,1,0", "300,5", f"{monster_4},200&200&200&200,200&200&200&200,5"], targets=["2", "2", "2"], areas=["1", "1", "1"]),
        # Alchemy 2: Black Blood & Golden Oriole
        make_ability(A_ALCH_BB, "Black Blood & Golden Oriole", mp="85", effs=["5", "33", "27"], args=["1,2,3,4,5,6,7,8", "100,100,100,100,100,100,100,100,1,4", "100,4"], targets=["2", "2", "3"], areas=["1", "1", "0"]),
        # Second Overdrive: White Wolf's Mutation (+1200 Flat ATK + 200% All-Killer Overdrive, 4T CD)
        make_ability(A_OD_MUTATION, "White Wolf's Mutation", mp="100", effs=["130"], args=[f"{A_OD_MUT_CAST},1,4:0,0"], targets=["3"], areas=["0"]),
        make_ability(A_OD_MUT_CAST, "White Wolf's Mutation", effs=["89", "92", "136"], args=["1200,0,0,0,0,0", f"{all_monster_races},{all_200},{all_200},4", "300,4"], targets=["3", "3", "3"], areas=["0", "0", "0"]),
        # Brave Shift actives
        make_ability(A_BS_WHIRL, "Whirl - Wolf's Fang", mp="75", frames=bs_frames, atk_type="1", effs=["1", "136"], args=["0,0,0,0,0,0,42000,0", "300,4"], targets=["1", "3"], areas=["1", "0"]),
        make_ability(A_BS_IGNI, "Enhanced Sign: Igni", mp="75", elem="1,0,0,0,0,0,0,0", frames=bs_frames, atk_type="1", effs=["1", "33"], args=["0,0,0,0,0,0,40000,0", "-160,0,0,0,0,0,0,0,1,4"], targets=["1", "1"], areas=["1", "1"]),
        make_ability(A_BS_AARD, "Enhanced Sign: Aard", mp="75", elem="0,0,0,0,1,0,0,0", frames=bs_frames, atk_type="1", effs=["1", "33"], args=["0,0,0,0,0,0,40000,0", "0,0,0,0,-160,0,0,0,1,4"], targets=["1", "1"], areas=["1", "1"]),
        make_ability(A_BS_DECOCTION, "Decoction Overdose", mp="100", effs=["130"], args=[f"{A_BS_DEC_CAST},1,4:0,0"], targets=["3"], areas=["0"]),
        make_ability(A_BS_DEC_CAST, "Decoction Overdose", effs=["125", "149", "92"], args=["10000", "0,100&0&0&0&100&0&0&0,1,3,1", f"{all_monster_races},{all_200},{all_200},3"], targets=["3", "3", "3"], areas=["0", "0", "0"]),
        # Gear & VC passives
        make_ability(A_EQ_AERO_1, "Lady of the Lake's Blessing", is_passive=True, effs=["11", "13", "69"], args=[f"{monster_4},75&75&75&75,75&75&75&75", "50,25,2", "1,50,0"]),
        make_ability(A_EQ_AERO_2, "Silver for Monsters", is_passive=True, unit_restrict=f"{U_NV_BASE},{U_NV_BS}", effs=["89"], args=["1000,0,0,0,0,0"]),
        make_ability(A_EQ_MED_1, "Medallion's Hum", is_passive=True, effs=["2", "68", "103"], args=["100,100,100,100,100,100,100,100", "100", f"{A_EQ_MED_QUEN},0,0"]),
        make_ability(A_EQ_MED_2, "Wolf School Instinct", is_passive=True, unit_restrict=f"{U_NV_BASE},{U_NV_BS}", effs=["89"], args=["500,0,0,0,0,0"]),
        make_ability(A_EQ_MED_QUEN, "Auto-Quen", effs=["54"], args=["1,2"], targets=["3"], areas=["0"]),
        make_ability(A_VC_1, "Kaer Morhen's Twilight", is_passive=True, effs=["1", "68"], args=["80,0,80,0,0,0,0", "100"]),
        make_ability(A_VC_2, "Path of the Witcher", is_passive=True, effs=["89"], args=["1000,0,0,0,0,0"]),
        make_ability(A_VC_3, "Hunter's Contract", is_passive=True, effs=["11"], args=[f"{monster_4},50&50&50&50,50&50&50&50"]),
        make_ability(A_EX_MUTAGEN, "Mutagen Generator", is_passive=True, effs=["105"], args=[f"{all_monster_races}," + "&".join(["50"] * 12)]),
    ]

    append_ndjson_rows(
        BASE_R16 / "native/mst/Ver669_TK61DudV.dat",
        OUT_DIR / "native/mst/Ver669_TK61DudV.dat",
        OUT_DIR / "static/mst_decoded/F_ABILITY_MST.ndjson",
        new_abilities,
        key_field="Ga5V42LZ",
    )

    abi_explains = {
        A_LS: "Boost ATK/MAG by 1500% and DEF/SPR by 750% for Transcendent, Sword's Path, Fire, and Wind units.",
        A_PASS_WOLF: "Boost TDH ATK (100%), ATK w/ Sword (150%), Monster Killers (150%), and LB damage (50%).",
        A_PASS_STEEL: "Enable dual-wielding Swords, boost TDW ATK (100%), ATK w/ Sword (150%), static ATK (1000), and LB damage (50%).",
        A_PASS_TRUST: "Boost ATK/DEF/MAG/SPR (100%), static ATK (500), LB damage (100%), and restore MP every turn.",
        A_PASS_TCAST_B: "Use up to 3 Witcher Signs or Alchemy skills in one turn.",
        A_PASS_TCAST_S: "Use up to 3 Sword Arts or Witcher Signs in one turn.",
        A_BOOST_PASS: "Auto-cast Trial of the Grasses: deals 15% Max HP damage/turn to all enemies and restores 100% MP.",
        A_SIGN_IGNI: "Fire physical damage (BS chain), reduce Fire resist (150%), imbue Fire, and boost Fire damage (40% field).",
        A_SIGN_AARD: "Wind physical damage (BS chain), reduce Wind resist (150%), reduce DEF/SPR (89%), and dispel enemies.",
        A_SIGN_QUEN: "Grant 50,000 HP barrier, 3-hit physical mirage, and 80% damage mitigation to all allies.",
        A_SIGN_YRDEN: "Reduce Sword resistance (35%) and Fire/Wind resistance (40% area field) for all enemies.",
        A_SIGN_AXII: "Reduce ATK/MAG (89%) for all enemies and fill own LB gauge to max.",
        A_ALCH_SW_0: "Boost ATK/DEF/MAG/SPR (400%), LB damage (200%), and Monster Killers (100%) for all allies. (Awakenable up to +3 / 1000%!)",
        A_ALCH_SW_1: "Boost ATK/DEF/MAG/SPR (600%), LB damage (250%), and Monster Killers (125%) for all allies.",
        A_ALCH_SW_2: "Boost ATK/DEF/MAG/SPR (800%), LB damage (275%), and Monster Killers (150%) for all allies.",
        A_ALCH_SW_3: "Boost ATK/DEF/MAG/SPR (1000%), LB damage (300%), and Monster Killers (200%) for all allies.",
        A_ALCH_BB: "Cure all ailments, boost all elemental resistances (100%), and grant auto-revive to self.",
        A_OD_MUTATION: "Overdrive (4T CD): Boost static ATK by 1,200, All-Killers by 200%, and LB damage by 300% for 4 turns.",
        A_BS_WHIRL: "High-power physical damage (BS chain) and boost own LB damage (300%).",
        A_BS_IGNI: "High-power Fire physical damage (BS chain) and reduce Fire resist (160%).",
        A_BS_AARD: "High-power Wind physical damage (BS chain) and reduce Wind resist (160%).",
        A_BS_DECOCTION: "Overdrive (4T CD): Fill LB to max, boost Fire/Wind damage (100% amp), and boost All-Killers (200%).",
        A_EQ_AERO_1: "Boost Beast/Demon/Undead/Dragon Killers (75%) and TDH/TDW ATK (50%).",
        A_EQ_AERO_2: "Boost static ATK by 1,000 (Geralt of Rivia only).",
        A_EQ_MED_1: "Nullify all status ailments, boost LB damage (100%), and auto-cast 1-hit Mirage every turn.",
        A_EQ_MED_2: "Boost static ATK by 500 (Geralt of Rivia only).",
        A_VC_1: "Boost ATK/MAG by 80% and LB damage by 100%.",
        A_VC_2: "Boost static ATK by 1,000.",
        A_VC_3: "Boost Beast/Demon/Undead/Dragon Killers by 50%.",
        A_EX_MUTAGEN: "Increase the physical and magic killer cap against all 12 monster races by 50%.",
    }
    append_ndjson_rows(
        BASE_R16 / "native/mst/Ver404_7FGj2bCh.dat",
        OUT_DIR / "native/mst/Ver404_7FGj2bCh.dat",
        OUT_DIR / "static/mst_decoded/F_ABILITY_EXPLAIN_MST.ndjson",
        [{"Ga5V42LZ": k, "T7aEx3Mj": v} for k, v in abi_explains.items()],
        key_field="Ga5V42LZ",
    )

    # Add Bolting Strike (fam 22) chain badges for Igni, Aard, Whirl, Enhanced Igni/Aard
    chain_rows = [
        {"wNqUFdyn": "22", "ULAYukCb": aid, "5H4tCuqh": ""}
        for aid in (A_SIGN_IGNI, A_SIGN_AARD, A_BS_WHIRL, A_BS_IGNI, A_BS_AARD)
    ]
    append_ndjson_rows(
        OUT_DIR / "native/mst/Ver298_wBnzcySj.dat",
        OUT_DIR / "native/mst/Ver298_wBnzcySj.dat",
        OUT_DIR / "static/mst_decoded/F_CHAIN_FAMILY_DETAIL_MST.ndjson",
        chain_rows,
    )

    # 8. F_SUBLIMATION_RECIPE_MST (+ M9K0SJgR.i): Awakenable Swallow & Thunderbolt (+1, +2, +3)
    sub_rows = [
        {"SJ56uhz2": "99015001", "j1z0Nxo9": "1", "59kRbpKz": "0", "hxu12ZFS": A_ALCH_SW_0, "Q1n9iYgz": A_ALCH_SW_1, "25oxcKwN": f"{U_NV_BASE},{U_NVP_BASE}", "7UR4J2SE": "250000", "KCk8u0am": "20:290050100:5"},
        {"SJ56uhz2": "99015002", "j1z0Nxo9": "1", "59kRbpKz": "0", "hxu12ZFS": A_ALCH_SW_1, "Q1n9iYgz": A_ALCH_SW_2, "25oxcKwN": f"{U_NV_BASE},{U_NVP_BASE}", "7UR4J2SE": "500000", "KCk8u0am": "20:290050100:10"},
        {"SJ56uhz2": "99015003", "j1z0Nxo9": "1", "59kRbpKz": "0", "hxu12ZFS": A_ALCH_SW_2, "Q1n9iYgz": A_ALCH_SW_3, "25oxcKwN": f"{U_NV_BASE},{U_NVP_BASE}", "7UR4J2SE": "1000000", "KCk8u0am": "20:290050100:15"},
    ]
    sub_dat = append_ndjson_rows(
        BASE_R56 / "native/mst/Ver276_M9K0SJgR.dat",
        OUT_DIR / "native/mst/Ver276_M9K0SJgR.dat",
        OUT_DIR / "static/mst_decoded/F_SUBLIMATION_RECIPE_MST.ndjson",
        sub_rows,
        key_field="SJ56uhz2",
    )
    (OUT_DIR / "native/mst/M9K0SJgR.i").write_bytes(build_sublimation_index(sub_dat, 276))

    # 9. F_UNIT_SERIES_LV_ACQUIRE_MST (Base & Brave Shift skill tables)
    base_skills = ",".join([
        "108001",  # Two-Handed Attacker (ATK)
        A_PASS_WOLF, A_PASS_TRUST, A_PASS_TCAST_B, A_BOOST_PASS,
        A_SIGN_IGNI, A_SIGN_AARD, A_SIGN_QUEN, A_SIGN_YRDEN, A_SIGN_AXII,
        A_ALCH_SW_0, A_ALCH_BB, A_OD_MUTATION,
    ])
    bs_skills = ",".join([
        "1800016504",  # Dual-Wield Attacker (ATK) (+200% Chain Cap, +100% TDW ATK)
        A_PASS_STEEL, A_PASS_TRUST, A_PASS_TCAST_S, A_BOOST_PASS,
        A_BS_WHIRL, A_BS_IGNI, A_BS_AARD, A_BS_DECOCTION, A_SIGN_QUEN, A_SIGN_YRDEN,
    ])
    acq_rows = [
        {"woghJa61": U_NV_BASE, "2EusAP6T": "0", "7wV3QZ80": "1", "i6kc1jN0": "", "1Zsh27mS": base_skills, "eAM5B1qt": "", "5Mgpv8hJ": "0", "f8vk4JrD": "0", "59kRbpKz": "0"},
        {"woghJa61": U_NV_BS, "2EusAP6T": "0", "7wV3QZ80": "1", "i6kc1jN0": "", "1Zsh27mS": bs_skills, "eAM5B1qt": "", "5Mgpv8hJ": "0", "f8vk4JrD": "0", "59kRbpKz": "0"},
    ]
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver380_Eb5ewi87.dat",
        OUT_DIR / "native/mst/Ver380_Eb5ewi87.dat",
        OUT_DIR / "static/mst_decoded/F_UNIT_SERIES_LV_ACQUIRE_MST.ndjson",
        acq_rows,
        key_field="woghJa61",
    )

    # 10. F_LIMITBURST_MST & F_LIMITBURST_LV_MST (+ 0EvyjKh8.i)
    lb_tmpl = {}
    for line in (BASE_R56 / "native/mst/Ver351_c5T4PIyL.dat").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["PR2HIc71"] in ("216000107", "216000117"):
            lb_tmpl[r["PR2HIc71"]] = r

    lb_base = dict(lb_tmpl["216000107"])
    lb_base["PR2HIc71"] = LB_BASE_ID
    lb_base["G4L0YIB2"] = "Sign Mastery: Igni Storm"
    lb_bs = dict(lb_tmpl["216000117"])
    lb_bs["PR2HIc71"] = LB_BS_ID
    lb_bs["G4L0YIB2"] = "Wolf's Wrath"
    lb_bs["Jn6BbR2P"] = "0,0,0,0,0,0,0,0"  # Element-flexible physical burst!
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver351_c5T4PIyL.dat",
        OUT_DIR / "native/mst/Ver351_c5T4PIyL.dat",
        OUT_DIR / "static/mst_decoded/F_LIMITBURST_MST.ndjson",
        [lb_base, lb_bs],
        key_field="PR2HIc71",
    )

    # Clone Clive's Lv.1..40 LB scaling rows for Base & BS (boosting BS Wolf's Wrath damage mod!)
    lb_lv_new = []
    for line in (BASE_R56 / "native/mst/Ver325_0EvyjKh8.dat").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["PR2HIc71"] == "216000107":
            nr = dict(r)
            nr["PR2HIc71"] = LB_BASE_ID
            lb_lv_new.append(nr)
        elif r["PR2HIc71"] == "216000117":
            nr = dict(r)
            nr["PR2HIc71"] = LB_BS_ID
            lb_lv_new.append(nr)
    lb_lv_dat = append_ndjson_rows(
        BASE_R56 / "native/mst/Ver325_0EvyjKh8.dat",
        OUT_DIR / "native/mst/Ver325_0EvyjKh8.dat",
        OUT_DIR / "static/mst_decoded/F_LIMITBURST_LV_MST.ndjson",
        lb_lv_new,
    )
    (OUT_DIR / "native/mst/0EvyjKh8.i").write_bytes(build_lb_lv_index(lb_lv_dat, 325))

    # 11. F_EQUIP_ITEM_MST (Aerondight 1H Sword + Wolf School Medallion Accessory)
    eq_tmpl_sword = eq_tmpl_acc = None
    for line in (BASE_R56 / "native/mst/Ver392_S67QEJsz.dat").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["J1YX9kmM"] == "302016500":
            eq_tmpl_sword = r
        elif r["J1YX9kmM"] == "1100000736":
            eq_tmpl_acc = r

    aero = dict(eq_tmpl_sword)
    aero["J1YX9kmM"] = EQ_TMR
    aero["G4L0YIB2"] = "Aerondight"
    aero["cnLF6Cz1"] = "Aerondight"
    aero["9NBV1XCS"] = "310"  # 310 ATK 1H Sword!
    aero["t42Xb3jV"] = f"{A_EQ_AERO_1},{A_EQ_AERO_2}"

    med = dict(eq_tmpl_acc)
    med["J1YX9kmM"] = EQ_STMR
    med["G4L0YIB2"] = "Wolf School Medallion"
    med["cnLF6Cz1"] = "Wolf School Medallion"
    med["9NBV1XCS"] = "90"
    med["Pn5w9dfh"] = "90"
    med["84FJM3PD"] = "90"
    med["T8xMDAZ4"] = "90"
    med["D9Nb7jgd"] = "100,100,100,100,100,100,100,100"
    med["zPu2iUK8"] = "100"  # Instant Death Immunity!
    med["t42Xb3jV"] = f"{A_EQ_MED_1},{A_EQ_MED_2}"

    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver392_S67QEJsz.dat",
        OUT_DIR / "native/mst/Ver392_S67QEJsz.dat",
        OUT_DIR / "static/mst_decoded/F_EQUIP_ITEM_MST.ndjson",
        [aero, med],
        key_field="J1YX9kmM",
    )

    # 11b. F_MATERIA_MST (Mutagen Generator EX Ability — cloned from Essence of Aquatic Slaying 881000004!)
    mat_tmpl = None
    for line in (BASE_R56 / "native/mst/Ver274_Af46DrVW.dat").read_text(encoding="utf-8").splitlines():
        if "\"881000004\"" in line:
            mat_tmpl = json.loads(line)
            break
    mut_mat = dict(mat_tmpl)
    mut_mat["H5jBL0Vf"] = MAT_EX_MUT
    mut_mat["G4L0YIB2"] = "Mutagen Generator"
    mut_mat["cnLF6Cz1"] = "Mutagen Generator"
    mut_mat["t42Xb3jV"] = A_EX_MUTAGEN
    mut_mat["g5bs7Y4j"] = "1"  # EX Ability slot!
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver274_Af46DrVW.dat",
        OUT_DIR / "native/mst/Ver274_Af46DrVW.dat",
        OUT_DIR / "static/mst_decoded/F_MATERIA_MST.ndjson",
        [mut_mat],
        key_field="H5jBL0Vf",
    )

    # 12. Vision Card: Kaer Morhen's Twilight (cloned from She Who Harbors Darkness 401011101 -> max-stat at Lv.1!)
    vc_tmpl = None
    for line in (BASE_R56 / "native/mst/Ver141_G9K8kLXz.dat").read_text(encoding="utf-8").splitlines():
        if "\"401011101\"" in line:
            vc_tmpl = json.loads(line)
            break
    vc_row = dict(vc_tmpl)
    vc_row["5giCMUd2"] = VC_ID
    vc_row["G4L0YIB2"] = "Kaer Morhen's Twilight"
    vc_row["cnLF6Cz1"] = "Kaer Morhen's Twilight"
    vc_row["aU3o2D4t"] = "1"  # Max level = 1!
    vc_row["0W7g6YXS"] = "1"
    vc_row["o7Ynu1XP"] = "170,170"  # 170 ATK at Lv.1!
    vc_row["Y9H6TWnv"] = "170,170"  # 170 MAG at Lv.1!
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver141_G9K8kLXz.dat",
        OUT_DIR / "native/mst/Ver141_G9K8kLXz.dat",
        OUT_DIR / "static/mst_decoded/F_VISION_CARD_MST.ndjson",
        [vc_row],
        key_field="5giCMUd2",
    )
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver136_9uqRjwS6.dat",
        OUT_DIR / "native/mst/Ver136_9uqRjwS6.dat",
        OUT_DIR / "static/mst_decoded/F_VISION_CARD_LV_ACQUIRE_MST.ndjson",
        [{"5giCMUd2": VC_ID, "7wV3QZ80": "1", "i6kc1jN0": "", "1Zsh27mS": f"{A_VC_1},{A_VC_2},{A_VC_3}", "4JZgSr3A": "0"}],
        key_field="5giCMUd2",
    )
    append_ndjson_rows(
        BASE_R56 / "native/mst/Ver135_y8G2PKDk.dat",
        OUT_DIR / "native/mst/Ver135_y8G2PKDk.dat",
        OUT_DIR / "static/mst_decoded/F_VISION_CARD_EXPLAIN_MST.ndjson",
        [{"5giCMUd2": VC_ID, "MkrpdP61": "", "T7aEx3Mj": "Dusk falls over the ruined keep of Kaer Morhen as the White Wolf prepares his blades and elixirs for the hunt."}],
        key_field="5giCMUd2",
    )

    # 13. Localized English Text tables + mst_text.bin (layered on top of custom-r16!)
    text_updates: list[tuple[int, str, str]] = []
    file_sizes: dict[int, int] = {}

    def apply_text(idx: int, dat_name: str, nd_name: str, src_root: Path, pairs: list[tuple[str, str]]) -> None:
        sz = append_text_table(
            src_root / "native/localized_texts/en" / dat_name,
            OUT_DIR / "native/localized_texts/en" / dat_name,
            OUT_DIR / "static/text_decoded" / nd_name,
            pairs,
        )
        file_sizes[idx] = sz
        for k, v in pairs:
            text_updates.append((idx, k, v))

    apply_text(123, "Ver229_sZE3Lhgj.dat", "F_TEXT_UNITS_NAME.ndjson", BASE_R56, [
        (f"MST_UNIT_NAME_{uid}", "Geralt of Rivia") for uid in (U_NV_BASE, U_NV_BS, U_NVP_BASE, U_NVP_BS)
    ])
    apply_text(125, "Ver230_w6U2ntyZ.dat", "F_TEXT_UNIT_DESCRIPTION.ndjson", BASE_R56, [
        (f"MST_UNIT_EXPLAIN_DESCRIPTION_{uid}", lore) for uid in (U_NV_BASE, U_NV_BS, U_NVP_BASE, U_NVP_BS)
    ])
    apply_text(1, "Ver252_eSB5Ry3E.dat", "F_TEXT_ABILITY_NAME.ndjson", BASE_R16, [
        (f"MST_ABILITY_NAME_{a['Ga5V42LZ']}", a["G4L0YIB2"]) for a in new_abilities
    ])
    apply_text(0, "Ver269_8GJBzdQV.dat", "F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson", BASE_R16, [
        (f"MST_ABILITY_SHORTDESCRIPTION_{k}", v) for k, v in abi_explains.items()
    ])
    apply_text(50, "Ver235_E0NdslwL.dat", "F_TEXT_ITEM_EQUIP_NAME.ndjson", BASE_R56, [
        (f"MST_EQUIP_ITEM_NAME_{EQ_TMR}", "Aerondight"),
        (f"MST_EQUIP_ITEM_NAME_{EQ_STMR}", "Wolf School Medallion"),
    ])
    apply_text(51, "Ver232_Nao9HYWk.dat", "F_TEXT_ITEM_EQUIP_SHORT.ndjson", BASE_R56, [
        (f"MST_EQUIP_ITEM_SHORTDESCRIPTION_{EQ_TMR}", "Silver sword of the Lady of the Lake. +75% Monster Killers, +50% TDH/TDW, +1,000 Flat ATK (Geralt)."),
        (f"MST_EQUIP_ITEM_SHORTDESCRIPTION_{EQ_STMR}", "School of the Wolf amulet. 100% Status & Death Immunity, +100% LB, Auto-Quen Mirage, +500 Flat ATK (Geralt)."),
    ])
    apply_text(49, "Ver239_CD4giPVu.dat", "F_TEXT_ITEM_EQUIP_LONG.ndjson", BASE_R56, [
        (f"MST_EQUIP_ITEM_LONGDESCRIPTION_{EQ_TMR}", "A legendary silver blade bestowed by the Lady of the Lake, growing deadlier with every monster slain."),
        (f"MST_EQUIP_ITEM_LONGDESCRIPTION_{EQ_STMR}", "A silver wolf-head medallion that hums when magic or monsters draw near."),
    ])
    apply_text(64, "Ver210_2Eg5s20D.dat", "F_TEXT_MATERIA_NAME.ndjson", BASE_R56, [
        (f"MST_MATERIA_NAME_{MAT_EX_MUT}", "Mutagen Generator"),
    ])
    apply_text(58, "Ver228_XBS8hLZD.dat", "F_TEXT_LIMIT_BURST_NAME.ndjson", BASE_R56, [
        (f"MST_LIMITBURST_NAME_{LB_BASE_ID}", "Sign Mastery: Igni Storm"),
        (f"MST_LIMITBURST_NAME_{LB_BS_ID}", "Wolf's Wrath"),
    ])
    apply_text(57, "Ver231_EUsG7rlQ.dat", "F_TEXT_LIMIT_BURST_DES.ndjson", BASE_R56, [
        (f"MST_LIMITBURST_DESCRIPTION_{LB_BASE_ID}", "Unleash a raging storm of Igni flames, dealing massive Fire damage and imperiling all enemies."),
        (f"MST_LIMITBURST_DESCRIPTION_{LB_BS_ID}", "Channel the Spectral Wolf and dual-wield steel and silver for devastating physical damage."),
    ])
    apply_text(138, "Ver196_jDYeUTZA.dat", "F_TEXT_VISION_CARD_NAME.ndjson", BASE_R56, [
        (f"MST_VISION_CARD_NAME_{VC_ID}", "Kaer Morhen's Twilight"),
    ])

    mt_in = (BASE_R16 / "native/localized_texts/en/mst_text.bin").read_bytes()
    mt_out = patch_mst_text_bin(mt_in, text_updates, file_sizes)
    (OUT_DIR / "native/localized_texts/en/mst_text.bin").write_bytes(mt_out)

    # 14. Save-editor preset to grant Geralt (NV+ EX+3 Lv.130) + Aerondight + Wolf School Medallion + Kaer Morhen's Twilight VC!
    preset = {
        "name": "Geralt of Rivia (NV+ EX+3 + Aerondight + Wolf Medallion + Kaer Morhen's Twilight)",
        "units": [
            {"master_id": U_NVP_BASE, "count": 1, "level": 130, "nv_ex_level": 3, "lb_level": 40, "limit_ex_level": 10}
        ],
        "items": [
            {"item_type": 20, "item_id": 293000100, "count": 10, "name": "Transcension Pearl"},
            {"item_type": 20, "item_id": 290050100, "count": 50, "name": "Ability Awakening Cryst"},
            {"item_type": 22, "item_id": int(MAT_EX_MUT), "count": 1, "name": "Mutagen Generator (EX Ability: +50% All-Killer Cap)"},
            {"item_type": 22, "item_id": 1500000277, "count": 1, "name": "Eye of the Storm (EX Ability)"},
        ],
        "equipment": [
            {"item_id": int(EQ_TMR), "count": 2, "name": "Aerondight (TMR 1H Sword)"},
            {"item_id": int(EQ_STMR), "count": 1, "name": "Wolf School Medallion (STMR Accessory)"},
        ],
        "vision_cards": [
            {"vc_id": VC_ID, "count": 1, "level": 1, "name": "Kaer Morhen's Twilight (Lv.1 Max)"},
        ],
    }
    PRESET_OUT.write_text(json.dumps(preset, indent=2) + "\n", encoding="utf-8")

    print(f"Built Geralt custom data overlay -> {OUT_DIR}")
    print(f"  Units       : {U_NV_BASE} / {U_NV_BS} / {U_NVP_BASE} / {U_NVP_BS} (Brave Shift NV+)")
    print(f"  Abilities   : {len(new_abilities)} custom abilities + 3 Swallow & Thunderbolt awakenings")
    print(f"  Gear & VC   : Aerondight ({EQ_TMR}), Wolf School Medallion ({EQ_STMR}), Kaer Morhen's Twilight ({VC_ID})")
    print(f"  Save Preset : {PRESET_OUT}")


if __name__ == "__main__":
    main()
