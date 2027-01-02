#!/usr/bin/env python3
"""Give Dark Visions rounds the final boss they had on Global, where the battle tables have the one from Japan.

Global changed some final bosses. The pictures, names and hints in the game are Global's, but the original battle tables
are the Japanese ones, so the map shows another boss than the fight. The stats and abilities of the two are mostly the
same: each battle here is the Japanese one with another boss's body, plus what the wiki says differs. It becomes a
"rebuilt battle" in event_encounters.json, like Elvlin's own; those come before the original tables.

  python3 scripts/patch_dark_visions_bosses.py --game-assets game-assets.apk --overlay mods/custom-r33/static/client/custom-rules.apk

  --game-assets  Elvlin's newest game-assets.apk, or his data packs, oldest first (the newest copy is used)
  --overlay      our custom-rules.apk, changed in place

Run it after patch_event_drops.py, which puts event_encounters.json in the overlay. If Elvlin rebuilds one of these battles
himself, the script stops, so that we can look at his.
"""
import argparse
import io
import json
import zipfile
from pathlib import Path

from patch_summon_odds import newest_assets

ENCOUNTERS = "assets/rules/event_encounters.json"
TABLES = "assets/rules/content/battle/"
WIKI = "https://exvius.fandom.com/wiki/Dark_Visions_-_The_Advent_of_Chaos_"
ELEMENTS, NAME, PICTURE, SKILL_SET = "hn42BL3Q", "G4L0YIB2", "V9j8wJcC", "A5x02C6a"
PASSIVE = "jmKe42Yg"                                    # a built-in bonus to all stats: 100014 is 60%, 100149 is 10%
# what belongs to a boss's body: attack effect, race, size, where effects and damage numbers go
BODY = ("5A8SmwyC", "a9qg8vnP", "7KYufEd5", "w04FtZqB", "9rXm2fJP")
FIGHT = ("8a6gAwN9", SKILL_SET)                         # its plan and its abilities
AILMENTS, FINAL = "D9Nb7jgd", "4Y2DGP7m"                # ailment resistances; a value that is 50,50 for these final bosses
STATS = ("fh31sk7B", "PC97pWQj", "9NBV1XCS", "Pn5w9dfh", "84FJM3PD", "T8xMDAZ4")    # HP, MP, ATK, DEF, MAG, SPR
# mission: round, Japanese boss, its name in Japanese, Global boss, monster whose body, number and place it gets, monster
# whose abilities it uses, what else changes (from the wiki). Resistances: fire, ice, lightning, water, wind, earth, light,
# dark, non-elemental.
# The number must be one the game's texts have a name for; another shows as MST_MONSTER_NAME_... in battle. The stats
# count for this battle only.
BOSSES = {
    # the wiki has all: the abilities are those of Asura in round 6
    "9380503": (12, "511003100", "5周年超巨大ダークジャボテンダー", "Dark Asura", "405120001", "405120001",
                dict(zip(STATS, ("150000000", "200000", "1400", "19000", "1400", "19000"))) |
                {AILMENTS: "100,100,100,100,100,100,100,100"}),
    # the wiki has no stats; fire physical, wind magic and Dispelga are what the Sylphid had here
    "9410503": (14, "408020003", "ダークテトラシルフィード", "Dark Phoenix", "302040004", "408020003", {}),
    # the wiki has no stats; earth physical, fire magic and the stat boost are what Phoenix had here
    "9420503": (15, "302040004", "ダークフェニックス", "Dark Ifrit", "301020001", "302040004", {}),
    # light physical, fire magic and the instant KO are those of Odin in round 12. ATK and MAG like the other rounds
    "9450501": (17, "305581100", "ヒロノ・K", "Dark Odin", "305020004", "305020004",
                dict(zip(STATS, ("250000000", "200000", "1400", "100000", "1400", "100000"))) |
                {ELEMENTS: "60,60,60,60,60,60,60,60,80", PASSIVE: "100014", FINAL: "50,50"}),
    "9460503": (18, "302040005", "ダークフェニックス", "Dark Tetra Sylphid", "408020003", "302040005",
                {ELEMENTS: "80,80,80,80,80,80,80,80,0"}),
}


def table(z: zipfile.ZipFile, name: str) -> tuple[list, list]:
    lines = z.read(f"{TABLES}{name}.tsv").decode("utf-8").splitlines()
    fields = json.loads(lines[0][1:])["fields"]
    rows = [dict(zip(fields, line.split("\t"))) for line in lines[1:] if line]
    return fields, rows


def one(rows: list, what: str, **match) -> dict:
    found = [r for r in rows if all(r[k] == v for k, v in match.items())]
    if len(found) != 1:
        raise SystemExit(f"{what}: found {len(found)} rows, need one")
    return found[0]


def rebuild(z: zipfile.ZipFile, data: dict) -> None:
    phases, groups, monsters, parts, sets, skills = (table(z, f"F_{n}_MST")[1] for n in (
        "MISSION_PHASE", "BATTLE_GROUP", "MONSTER", "MONSTER_PARTS", "MONSTER_SKILL_SET", "MONSTER_SKILL"))
    like = data["missions"]["99340101"]["bundle"]       # which fields a rebuilt battle has
    for mission, (number, old, old_name, name, new, fighter, changes) in BOSSES.items():
        if mission in data["missions"]:
            raise SystemExit(f"Round {number}: Elvlin has rebuilt battle {mission} now. Look at his first")
        phase = one(phases, f"Round {number}", qo3PECw6=mission)
        group = one(groups, f"Round {number}: group", **{"2fY1IomW": phase["6uIYE15X"]})
        boss, body, moves = (one(parts, i, xqartN26=i) for i in (old, new, fighter))
        place = one([g for g in groups if g["xqartN26"] == new], new)["MxLFKZ13"]
        if group["xqartN26"] != old or boss[NAME] != old_name:
            raise SystemExit(f"Round {number}: the boss is {boss[NAME]} ({group['xqartN26']}), not {old_name} any more")
        boss = boss | {k: body[k] for k in BODY} | {k: moves[k] for k in FIGHT} | changes | {
            "xqartN26": new, NAME: name}
        monster = {"xqartN26": new, NAME: name, PICTURE: one(monsters, new, xqartN26=new)[PICTURE]}
        kit = one(sets, fighter, **{SKILL_SET: boss[SKILL_SET]})
        ids = list(dict.fromkeys(i for v in kit.values() for i in v.split(",") if i and i != boss[SKILL_SET]))
        bundle = {
            "an6TB4WS": [phase | {"2fY1IomW": phase["6uIYE15X"]}],
            "Bi6hVv34": [group | {"xqartN26": new, "MxLFKZ13": place}],
            "wbet57nF": [monster],
            "bV34YIJQ": [{"2U3Zbxpy": "0", "0ePkR9nZ": "0"} | boss],
            "y35YvQjZ": [like["y35YvQjZ"][0] | {"qo3PECw6": mission, "xqartN26": new, "ATM35pjf": boss["ATM35pjf"]}],
            "Wp39QX52": [one(skills, i, **{"6E5u1xrs": i}) for i in ids]}
        for kind, rows in bundle.items():               # only the fields that a rebuilt battle has, in its order
            fields = list(like[kind][0])
            bundle[kind] = [{k: r[k] for k in fields} for r in rows]
        data["missions"][mission] = {"source": f"Exvius Custom: {name}, the final boss on Global. {WIKI}{number}",
                                     "bundle": bundle}
        data["local_monster_names"][new] = data["local_monster_names"][new + "A"] = name
        print(f"  Round {number}: {name} ({new}) with {len(ids)} abilities, instead of monster {old}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, nargs="+", required=True)
    ap.add_argument("--overlay", type=Path, required=True)
    args = ap.parse_args()
    with zipfile.ZipFile(args.overlay) as z:
        if ENCOUNTERS not in z.namelist():
            raise SystemExit("run patch_event_drops.py first")
        files = [(i, z.read(i)) for i in z.infolist()]
    data = json.loads(next(d for i, d in files if i.filename == ENCOUNTERS).decode("utf-8-sig"))
    with zipfile.ZipFile(io.BytesIO(newest_assets(args.game_assets))) as z:
        rebuild(z, data)
    with zipfile.ZipFile(args.overlay, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for info, old in files:
            z.writestr(info, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode() if info.filename == ENCOUNTERS else old)
    print(f"Wrote {args.overlay}: {len(BOSSES)} Dark Visions final bosses")


if __name__ == "__main__":
    main()
