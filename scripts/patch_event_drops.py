#!/usr/bin/env python3
"""Give World of Visions bosses the event items they are missing (materials, medals, Memory Fragments).

Some of Elvlin's rebuilt bosses, and all of those in Celestial Machinery, have no event drops, so the items their maps
promise can't be earned. This fills the empty drop fields the way his complete events do it, with the amounts on the
Exvius Wiki, and puts the changed files in our custom-rules.apk overlay.

  python3 scripts/patch_event_drops.py --game-assets game-assets.apk --overlay mods/custom-r23/static/client/custom-rules.apk

  --game-assets  Elvlin's newest game-assets.apk, or his data packs, oldest first (the newest copy is used)
  --overlay      our custom-rules.apk, changed in place

Run it after build_notices.py, which writes the overlay from scratch. Battles are checked by boss name (the wiki numbers
some of them differently). If Elvlin adds drops to one of these bosses himself, his are kept.
"""
import argparse
import io
import json
import zipfile
from pathlib import Path

from patch_summon_odds import newest_assets

ENCOUNTERS = "assets/rules/event_encounters.json"               # rebuilt battles
PARTS = "assets/rules/content/battle/F_MONSTER_PARTS_MST.tsv"   # original bosses
FRAGMENT, MEDAL = "9BetM2Ds", "MZn8LC6H"                        # the two sure drops; a final battle lists every medal


def rebuilt(area: int, currency: int, bosses: dict, final: dict, medals: tuple, coins: tuple) -> dict:
    """bosses: area number -> (name, medal). medals, coins: amount by difficulty. final: mission -> (name, coins, medals)."""
    out = {f"{area}{n:02}{lv:02}": (name, [(currency, coin)], [(medal, count)])
           for n, (name, medal) in bosses.items() for lv, (count, coin) in enumerate(zip(medals, coins, strict=True), 1)}
    every = sorted(medal for _, medal in bosses.values())
    out.update({m: (name, [(currency, coin)], [(medal, count) for medal in every])
                for m, (name, coin, count) in final.items()})
    return out


REBUILT = {
    # Battle with the Benevodons (Trials of Mana), Brave Insignia
    **rebuilt(943, 1209001294, {
        1: ("Land Umber", 105010800), 2: ("Fiegmund", 105010400), 3: ("Xan Bie", 105010300), 4: ("Dangaard", 105010700),
        5: ("Dolan", 105010500), 6: ("Mispolm", 105010900), 7: ("Lightgazer", 105010600)},
        {"9430801": ("Zable Fahr", 60, 60), "9431003": ("Belladonna", 60, 60)}, (10, 20, 40), (10, 20, 20)),
    # DRAGON QUEST The Adventure of Dai, first event, Orichalcum Fragments
    **rebuilt(957, 235046200, {
        1: ("Hym", 235045700), 2: ("Albinass", 235046100), 3: ("Sigma", 235045900), 4: ("Block", 235046000),
        5: ("Fenbren", 235045800)},
        {"9570601": ("Superior Being Hadlar", 30, 30)}, (5, 10), (5, 10)),
    # The Fleeting Fate of the Jumi (Legend of Mana)
    **rebuilt(9915, 235039900, {
        1: ("Du'Inke", 235039500), 2: ("Mantis Ant", 235039300), 3: ("Bud", 235039600), 4: ("Iron Centaur", 235039400),
        5: ("Jewel Beast", 235039700), 6: ("Machine Golem", 235039800)},
        {"99150604": ("Lord of Jewels 999", 30, 30), "99150701": ("Lord of Jewels 1000", 30, 30)}, (5, 10, 20), (5, 10, 10)),
    "99150401": ("Iron Centaur", [(235039900, 10)], [(235039400, 5)]),     # the wiki has 10 fragments here, not 5
    # DRAGON QUEST The Adventure of Dai, second event
    **rebuilt(9948, 235053700, {
        1: ("Hym", 235053800), 2: ("Albinass", 235053900), 3: ("Sigma", 235054000), 4: ("Block", 235054100),
        5: ("Fenbren", 235054200)},
        {"99480601": ("Superior Being Hadlar", 30, 240)}, (40, 80), (5, 10)),
    # Battles Begin in the City of Mako (FFVII REMAKE): only these two bosses are rebuilt
    **rebuilt(9922, 235051300, {1: ("3-C SOLDIER Operator", 235050700), 5: ("Rufus Shinra", 235051100)}, {}, (5, 10), (5, 10)),
    # A Fate Written Before Time (FFVIII): only the final battle is rebuilt
    "99390701": ("Ultima Weapon", [(235052100, 30)], [(235051500 + 100 * n, 30) for n in range(6)]),
}

# Celestial Machinery (Xenogears): original bosses, by monster, three difficulties each; no other event uses them
ORIGINAL = {str(first + lv): (name, [(235041600, coin)], [(medal, count)])
            for name, first, medal in (("Ｇエレメンツ", 406171004, 235041700), ("ハマー", 306351000, 235041800),
                                       ("デウス", 306381000, 235041900), ("アンフィスバエナ", 306361000, 235042000),
                                       ("オピオモルプス", 306371000, 235042100), ("イド", 406201001, 235042200))
            for lv, (count, coin) in enumerate(((5, 5), (10, 10), (20, 10)))}
ORIGINAL["406351000"] = ("真ヴェルトール", [(235041600, 30)], [(235041700 + 100 * n, 30) for n in range(6)])


def drops(items: list) -> str:
    return ",".join(f"20:{item}:{count}:100" for item, count in items)


def fill_encounters(raw: bytes) -> tuple[bytes, int]:
    data, done = json.loads(raw.decode("utf-8-sig")), 0
    for mission, (name, coins, medals) in REBUILT.items():
        entry = data["missions"].get(mission)
        if not entry:
            print(f"  {mission} {name}: no longer rebuilt, left alone")
            continue
        if entry["enemies"][0]["enemy"] != name:
            raise SystemExit(f"{mission} is {entry['enemies'][0]['enemy']} now, not {name}")
        rows = entry["bundle"]["y35YvQjZ"]
        if any(row[FRAGMENT] or row[MEDAL] for row in rows):
            print(f"  {mission} {name}: Elvlin has his own drops now, kept")
            continue
        rows[0].update({FRAGMENT: drops(coins), MEDAL: drops(medals)})
        done += 1
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), done


def fill_parts(raw: bytes) -> tuple[bytes, int]:
    lines = raw.split(b"\n")
    fields = json.loads(lines[0].decode("utf-8-sig").lstrip("#"))["fields"]
    who, title, fragment, medal = (fields.index(k) for k in ("xqartN26", "G4L0YIB2", FRAGMENT, MEDAL))
    seen, done = set(), 0
    for i, line in enumerate(lines[1:], 1):
        cells = line.split(b"\t")
        if (monster := cells[0].decode("ascii", "replace")) not in ORIGINAL:
            continue
        name, coins, medals = ORIGINAL[monster]
        if who or len(cells) != len(fields) or cells[title].decode() != name or monster in seen:
            raise SystemExit(f"Monster {monster} is not the single {name} it was")
        seen.add(monster)
        end = b"\r" if cells[-1].endswith(b"\r") else b""
        if medal == len(fields) - 1 or cells[fragment] or cells[medal]:
            print(f"  {monster} {name}: has drops now, kept")
            continue
        cells[fragment], cells[medal] = drops(coins).encode(), drops(medals).encode()
        lines[i] = b"\t".join(cells)
        assert lines[i].endswith(end)
        done += 1
    if missing := ORIGINAL.keys() - seen:
        raise SystemExit(f"Monsters not found: {sorted(missing)}")
    return b"\n".join(lines), done


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, nargs="+", required=True)
    ap.add_argument("--overlay", type=Path, required=True)
    args = ap.parse_args()
    with zipfile.ZipFile(io.BytesIO(newest_assets(args.game_assets))) as z:
        encounters, rebuilt_count = fill_encounters(z.read(ENCOUNTERS))
        parts, original_count = fill_parts(z.read(PARTS))
    new = {ENCOUNTERS: encounters, PARTS: parts}
    with zipfile.ZipFile(args.overlay) as z:
        files = [(i, z.read(i)) for i in z.infolist() if i.filename not in new]
    for name, data in new.items():
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))     # fixed date: the same input gives the same file
        info.compress_type = zipfile.ZIP_DEFLATED
        files.append((info, data))
    with zipfile.ZipFile(args.overlay, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for info, data in files:
            z.writestr(info, data)
    print(f"Wrote {args.overlay}: event drops for {rebuilt_count} rebuilt battles and {original_count} original bosses")


if __name__ == "__main__":
    main()
