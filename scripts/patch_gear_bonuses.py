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
VANHARMA = ["810000807", "810000817"]  # Dark Fortress Vanharma, both forms
RAEGEN = ["810004407", "810000207", "810000217"]  # Hero of Paladia Raegen; Raegen -Ultimate Summon-, both forms
CECIL = ["810002407"]          # Moon-Guided Paladin Cecil
GOLBEZ = ["810002307"]         # Dark Sorcerer Golbez
DAISY = ["810004607"]          # A Shield to Protect Friends Daisy
ROCA = ["810004507"]           # Rising Star of Hope Roca
NOCTIS = ["891000054"]         # Chosen Future King Noctis
ARDYN = ["891000050", "891000051", "892000028"]  # Ardyn (FFXV), both forms; Ardyn the King's Avenger
TRUE_KING = ["215003107", "215003117"]   # True King Noctis, both forms
GLADIOLUS = ["215003207", "215003217"]   # Chosen King's Shield Gladiolus, both forms
IGNIS = ["215003307", "215003317"]       # Chosen King's Tactician Ignis, both forms
PROMPTO = ["215003407", "215003417"]     # Chosen King's Friend Prompto, both forms
LUNAFREYA = ["892000030", "892000031"]  # Chosen King's Guide Lunafreya, both forms
CELES = ["892000000", "892000001"]      # Traitor to the Empire Celes, both forms
SHADOW = ["892000004", "892000005"]     # Nameless Shadow, both forms
KEFKA = ["891000026", "891000027"]      # Kefka (FFVI), both forms
RIKKU = ["892000010", "892000011"]      # Item Master Rikku, both forms
BRASKA = ["891000038", "891000039"]     # Braska's Final Aeon (FFX), both forms
XENOGEARS = ["810002707", "810002807", "820990607"]  # Elite Swordsman Citan, Power Beyond God Fei, Miang
FF9 = ["810003007", "810003207", "810003107", "810003117"]  # Innocent Black Mage Vivi, Noble Princess Garnet, Necron
FF10 = AURON + TIDUS + RIKKU + BRASKA
FF7 = SEPHIROTH + CLOUD + [
    "891000034",               # Star Traveller Tifa
    "810001807",               # Final Cetra Aerith
    "810001907",               # Atoning Gunslinger Vincent
    "891000030", "891000031",  # Secret Destiny Shinobi Yuffie, both forms
    "892000040", "892000041",  # Red XIII, Descendant of the Proud Tribe, both forms
    "810001707",               # Cloud & Zack
]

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
    # Crafted signature gear
    "244641": ("Voidmage Rod, +1000 MAG", "100042707", ROCA),
    "243829": ("Mythgraven Blade (FFIV), +1500 HP, +500 SPR", "204000103", CECIL),
    "243830": ("Mythgraven Blade (FFIV), +3000 HP, +1000 SPR", "204000103", CECIL),
    "243800": ("Zornrustung, +500 ATK", "100040107", VANHARMA),
    "244442": ("Zornrustung, +750 ATK", "100040107", VANHARMA),
    "243811": ("Unbending Shroud, +50% equipment ATK with one two-handed weapon", "100040107", VANHARMA),
    "233572": ("Knight Rider's Blade+, +50% stats from Odin", "100027705", RAEGEN),
    "244644": ("Knight Rider's Blade++, +500 ATK, +100% stats from Odin", "100027705", RAEGEN),
    "244388": ("Raegen's Cloak, +500 ATK", "100010005", RAEGEN),
    "244465": ("Hladgudr, +500 ATK", "100041907", ["810005007", "810000307"]),  # Legend of Origin, Ultimate Summon
    "244607": ("Lightning's Clothes, +500 ATK", "213001407", ["891000048"]),  # Lightning - Defiers of Fate
    "244479": ("N-Kai Armlet (FFIX), +500 ATK", "209003407", ZIDANE),
    "244884": ("True Ulric's Kukri, +500 ATK", "215003107", NOCTIS),
    "242202": ("Yuna's Necklace (FFX), +500 ATK/SPR", "210000205", TIDUS),
    "241348": ("Guard Stick (FFVII REMAKE), +50% MAG/SPR", "207000405", ["810001807"]),  # Final Cetra Aerith
    "241807": ("Daisy's Armguard, +25% equipment DEF", "100028305", DAISY),
    "241808": ("Daisy's Armguard, +50% equipment DEF", "100028305", DAISY),
    "243825": ("Golbez's Armor (FFIV) - Spirit, its skill", "204001705", GOLBEZ),
    "243826": ("Golbez's Armor (FFIV) - Curse, its skill", "204001705", GOLBEZ),
    # The other way round: newer gear for older units, and gear of the same character
    "1800021064": ("True Ring of Radiant Light, +500 ATK", "891000054", TRUE_KING),
    "243361": ("Machine Gun (FFVIII), +500 ATK", "208002207", ["810000907", "810000917"]),  # Natural Charisma Laguna
    "243342": ("Pinwheel (FFVIII), +500 MAG", "208000205", ["810001107"]),  # Inherited Sorceress Power Rinoa
    # Gear the whole cast of a game shares. The FFXV gear has the same bonus twice, for two groups of units: each
    # unit goes in one group only, or it would get the bonus double.
    "240080": ("Ultima Blade (FFXV), +150 ATK", "215000105", NOCTIS + ARDYN + TRUE_KING),
    "240081": ("Ultima Blade (FFXV), +350 ATK", "215000105", NOCTIS + ARDYN + TRUE_KING),
    "240218": ("Scepter of the Pious (FFXV), +500 MAG", "215000105", NOCTIS + ARDYN + LUNAFREYA),
    "240219": ("Scepter of the Pious (FFXV), +750 MAG", "215000105", NOCTIS + ARDYN + LUNAFREYA),
    "240083": ("Battle-worn Fatigues (FFXV), 25%, group 1", "215000105",
               NOCTIS + LUNAFREYA + TRUE_KING + GLADIOLUS + IGNIS + PROMPTO),
    "915139": ("Battle-worn Fatigues (FFXV), 25%, group 2", "215000805", ARDYN),
    "240084": ("Battle-worn Fatigues (FFXV), 50%, group 1", "215000105",
               NOCTIS + LUNAFREYA + TRUE_KING + GLADIOLUS + IGNIS + PROMPTO),
    "915140": ("Battle-worn Fatigues (FFXV), 50%, group 2", "215000805", ARDYN),
    "240085": ("Wyvern Lance (FFXV), group 1", "215000105", NOCTIS + LUNAFREYA + TRUE_KING + IGNIS),
    "915141": ("Wyvern Lance (FFXV), group 2", "215000805", ARDYN),
    "240216": ("Hero's Shield (FFXV), +40% ATK, group 1", "215000105", NOCTIS + TRUE_KING + GLADIOLUS),
    "240086": ("Aranea's Helm (FFXV), +20% HP/MP, group 1", "215000105", GLADIOLUS),
    "242301": ("Auron's Jug (FFX), +500 ATK, +50% LB damage", "210000105", FF10),
    "242209": ("Barrier Bracer (FFX), +50% against fairies", "210000105", FF10),
    "242306": ("Jecht's Gauntlet (FFX), +50% against machines", "210000105", FF10),
    "242672": ("Manly Mantle (Xenogears), +500 ATK", "331001007", XENOGEARS),
    "241549": ("Ninja Gear (FFVI), +25% equipment ATK/SPR", "206001502", TERRA + CELES + SHADOW + KEFKA),
    "241541": ("Mutsunokami (FFVI), +75% LB damage", "206001502", SHADOW),
    "241547": ("Thunder Shield (FFVI), +500 HP, +125 SPR", "206001502", TERRA + CELES),
    "241548": ("Hyper Wrist (FFVI), +50% against birds", "206001502", TERRA + CELES + SHADOW + KEFKA),
    "240436": ("Magician Robe (FFIX), +30% MAG with a rod", "209000203", FF9),
    "240432": ("Battle Boots (FFIX), +15% against humans", "209000203", ZIDANE + FF9),
    "240433": ("Battle Boots (FFIX), +30% against humans", "209000203", ZIDANE + FF9),
    "241187": ("Supernatural Wristguard (FFVII REMAKE), +50% physical", "207000105", FF7),
    "241188": ("Mythril Armlet (FFVII REMAKE), +50% magic", "207000105", FF7),
    "242453": ("Elmont Medal of Honor, +50% against beasts", "100035907", TAIVAS),
    "241811": ("Of Swords and Shields Script, +50% physical", "100035107", DAISY + ROCA),
    "241812": ("Artist's Headdress, +50% magic", "100035107", DAISY + ROCA),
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
