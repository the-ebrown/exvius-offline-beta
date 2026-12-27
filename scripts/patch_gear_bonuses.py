#!/usr/bin/env python3
"""Let more units use the unit-only bonus on certain gear (house rules).

Each bonus is an ability that lists the units it works for (6p90IFnC). This adds units to that list and changes
nothing else, so the units that already had the bonus keep it. List base unit IDs: a base ID also covers the NV+ form.

  python3 scripts/patch_gear_bonuses.py --base mods/custom-r16 --out mods/custom-r18
  python3 scripts/patch_gear_bonuses.py --base mods/custom-r18 --in-place

--base is a data folder with our newest ability tables. rebase_data.py runs this for every new Elvlin release.
"""
import argparse
import json
from pathlib import Path

ABILITY = ("native/mst/Ver669_TK61DudV.dat", "static/mst_decoded/F_ABILITY_MST.ndjson")

# Lasswell versions released after the game last updated True Purple Lightning's list. Solo Lasswells only: the
# game keeps pairs (Lasswell & Raegen, Rain & Lasswell) off these lists.
LASSWELLS = [
    "100000227",               # Lasswell (Neo Vision form of the original unit)
    "100040807", "100040817",  # Lasswell -Dark Lineage-
    "100043107", "100043117",  # Lasswell -Esper of Destruction-
    "100044907", "100044917",  # Azure Knight Lasswell
    "401000305",               # Dracu Lasswell
    "891000002",               # Lasswell -Revenge of the Lost Nation-
    "810003807",               # Azure Blade of Oath Lasswell
    "810004307",               # Destined Bloodline Lasswell
]
TAIVAS = ["810004807"]         # Origin of Awakening Taivas
SQUALL = ["810001007"]         # SeeD Elite Squall
SEPHIROTH = ["810002007"]      # Onyx Wings Sephiroth
RHUS = ["810004907"]           # Blades of Revolution Rhus
CLOUD = ["892000008"]          # Truth's Journey Cloud
FIRION = ["891000012", "891000013"]  # Rebel Soldier Firion, both forms
TIDUS = ["891000036"]          # Blitz Ace Tidus
KAIN = ["810002507", "810002517"]    # Noble Dragoon Kain, both forms
AURON = ["892000014", "892000015"]   # Auron who Guides the Story, both forms
TERRA = ["891000024"]          # Esper's Hidden Power Terra
ZIDANE = ["810002907"]         # Thief Seeking Home Zidane

# ability ID: (gear, a unit it already lists, units to add)
BONUSES = {
    "1800006536": ("True Gemini Lamina, +500 ATK", "810000307", ["810005007"]),  # Legend of Origin Snovlinka
    "1800006543": ("Gladiator Nobilis, +500 ATK", "810000507", RHUS),
    "240853": ("True Purple Lightning, +375 ATK/MAG, LB and chain cap", "100000202", LASSWELLS),
    "240851": ("True Purple Lightning, +750 ATK/MAG, LB and chain cap", "100000202", LASSWELLS),
    "244348": ("Squall's Clothes, +500 ATK", "208000105", SQUALL),
    "242454": ("Taivas's Cloak, +250 ATK", "100035907", TAIVAS),
    "242455": ("Taivas's Cloak, +500 ATK", "100035907", TAIVAS),
    "245548": ("Red Hanski (Royal Honor - Gauntlet), +500 ATK", "100045007", TAIVAS),
    "241341": ("Sephiroth's Longcoat (FFVII REMAKE), +500 ATK", "207001005", SEPHIROTH),
    "241189": ("Masamune (FFVII REMAKE), +500 ATK", "207001005", SEPHIROTH),
    "244292": ("Masamune (FFVII REMAKE), +1000 ATK", "207001005", SEPHIROTH),
    "241346": ("Buster Sword (FFVII REMAKE), +50% LB damage", "207000105", CLOUD),
    "241347": ("Buster Sword (FFVII REMAKE), +1000 ATK", "207000105", CLOUD),
    "243592": ("Firion's Bow (FFII), +500 ATK", "202000103", FIRION),
    "243593": ("Firion's Bow (FFII), +1000 ATK", "202000103", FIRION),
    "244368": ("True Shooting Star, +1000 MAG", "208000205", ["810001107"]),  # Inherited Sorceress Power Rinoa
    "242450": ("Raging Tempest, +300 ATK", "100035907", TAIVAS),
    "243835": ("Raging Tempest, +1100 ATK", "100035907", TAIVAS),
    "244326": ("Crimson Saber Provectus, +1000 ATK", "100041707", ["810004407"]),  # Hero of Paladia Raegen
    "243351": ("Lion Heart+ (FFVIII), +500 ATK", "208000105", SQUALL),
    "243352": ("Lion Heart+ (FFVIII), +750 ATK", "208000105", SQUALL),
    "244282": ("True Lion Heart, +500 ATK", "208002507", SQUALL),
    "242208": ("Caladbolg (FFX), +500 ATK", "210000105", TIDUS),
    "243693": ("Caladbolg (FFX), +750 ATK", "210000105", TIDUS),
    "243614": ("Kryds Svaerd, +500 ATK", "100039807", RHUS),
    "244942": ("Kryds Svaerd, +650 ATK", "100039807", RHUS),
    "243616": ("Blue Jakkesaet, +500 ATK", "100039807", RHUS),
    "243113": ("Kain's Lance (FFIV), +250 ATK", "204000203", KAIN),
    "243114": ("Kain's Lance (FFIV), +500 ATK", "204000203", KAIN),
    "242892": ("Kain's Armor (FFIV), +500 ATK", "204000203", KAIN),
    "242307": ("Masamune (FFX), +250 ATK", "210000605", AURON),
    "242308": ("Masamune (FFX), +500 ATK", "210000605", AURON),
    "241550": ("Terra's Sword+ (FFVI), +250 MAG", "206000103", TERRA),
    "241551": ("Terra's Sword+ (FFVI), +500 MAG", "206000103", TERRA),
    "240430": ("Ultima Weapon (FFIX), +200 ATK", "209000103", ZIDANE),
    "240431": ("Ultima Weapon (FFIX), +400 ATK", "209000103", ZIDANE),
    "240421": ("Thief's Vest (FFIX), +500 ATK", "209000103", ZIDANE),
    "243651": ("Vaan's Clothes (FFXII), +500 ATK", "212000103", ["891000042"]),  # Youth Longing for the Skies Vaan
    "242544": ("Dorgann's Blade (FFV), +500 ATK", "205000103", ["810004107"]),  # Journey Seeker Bartz
}


def patch(raw: bytes, name: str) -> bytes:
    lines, found = raw.split(b"\n"), set()
    for i, line in enumerate(lines):
        if not any(aid.encode() in line for aid in BONUSES):
            continue
        row = json.loads(line)
        aid = row["Ga5V42LZ"]
        if aid not in BONUSES:
            continue
        gear, owner, add = BONUSES[aid]
        units = row["6p90IFnC"].split(",")
        if owner not in units:
            raise SystemExit(f"{name}: ability {aid} ({gear}) no longer lists {owner}; check it by hand")
        old = b'"6p90IFnC":"' + row["6p90IFnC"].encode() + b'"'
        new = b'"6p90IFnC":"' + ",".join(units + [u for u in add if u not in units]).encode() + b'"'
        if line.count(old) != 1:
            raise SystemExit(f"{name}: unexpected row format for ability {aid}")
        lines[i] = line.replace(old, new)
        found.add(aid)
    if missing := set(BONUSES) - found:
        raise SystemExit(f"{name}: abilities not found: {sorted(missing)}")
    return b"\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, required=True, help="data folder with our newest ability tables")
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--out", type=Path, help="write the patched tables to this folder")
    where.add_argument("--in-place", action="store_true", help="patch the tables in --base")
    args = ap.parse_args()
    out = args.base if args.in_place else args.out
    done = {name: patch((args.base / name).read_bytes(), name) for name in ABILITY}
    for name, raw in done.items():
        (out / name).parent.mkdir(parents=True, exist_ok=True)
        (out / name).write_bytes(raw)
    for gear, _, add in BONUSES.values():
        print(f"  {gear}: also works for {', '.join(add)}")


if __name__ == "__main__":
    main()
