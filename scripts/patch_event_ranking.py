#!/usr/bin/env python3
"""Pay the top ranking rewards of World of Visions events through their points list.

The offline server shows an event's ranking but never pays ranking rewards. This adds the rewards of the top rank to the
end of the event's points list, one item each, so they are earned by score. The rewards come from the game's own ranking
table. No app change is needed. The rewards page only knows item names and shows
"Item 903045600" for the rest, so the names of all emblems and crafting recipes in points lists are added to those.

  python3 scripts/patch_event_ranking.py --files DIR --out PACK_DIR
DIR is a copy of the app's files folder. Run scripts/patch_event_scoring.py too: without it the points can't be reached.
"""
import argparse
import json
from pathlib import Path

CLIENT, SERVER = "mst/Ver98_Snj41EiQ.dat", "exvius/data/static/mst_decoded/F_SEASON_EVENT_REWARD_MST.ndjson"
RANKING = "mst/Ver168_RU2MH9o5.dat"
ID, EVENT, POINTS, REWARD, SHOWN = "rYGk3Q7t", "pvS5A4kE", "1UB3Hqfc", "dX6cor8j", "Nmcx68HU"
SEASON, FIRST_RANK = "L84eYzxv", "ip94Nqb7"
EMBLEM, RECIPE = "26", "60"
TEXT = "exvius/data/static/text_decoded/"
ITEM_NAMES = "F_TEXT_ITEM_NAME.ndjson"
# kind of reward: (names, key before the number, text before the name)
OTHER_NAMES = {EMBLEM: ("F_TEXT_EMBLEM.ndjson", "MST_EMBLEM_ITEM_", ""),
               RECIPE: ("F_TEXT_RECIPE_BOOK_NAME.ndjson", "MST_RECIPEBOOK_NAME_", "Recipe: ")}
STEP = 10000
# reward list: points of the first added reward. About 90% of a perfect total (every battle, 6 effective attacks,
# 24.5 billion damage in the final one), and always after the event's own last reward.
EVENTS = {
    "65019": 3400000,                           # Trials of Mana, perfect 3,790,000
    "65025": 2610000,                           # Celestial Machinery (Xenogears), 2,905,000
    "65027": 2680000,                           # Battle at Visectrum's Peak, 2,980,000
    "65030": 1400000,                           # The Adventure of Dai, 1,550,000
    "65033": 2510000,                           # Footsteps of the High Summoner (FFX), 2,736,000
    "65023": 4570000,                           # The Fleeting Fate of the Jumi (Legend of Mana), 5,085,000
    "65037": 1850000,                           # Battles Begin in the City of Mako (FFVII), 2,058,000
    "65042": 1930000,                           # A Fate Written Before Time, 2,143,000
    "65045": 2000000,                           # Cast from Paradise (FFXIII), 2,218,000
    "65047": 3540000,                           # The Adventure of Dai, second event, 3,930,000
    "65049": 3710000,                           # The Long Road (FFXV), 4,128,000
    "65053": 3530000,                           # To Liberate God (Xenogears), 3,920,500
    "65058": 3510000,                           # Rosfield (FFXVI), 3,780,500
}
# Not in the game's ranking table: the same rewards as Rosfield, with its own emblem
# (https://exvius.fandom.com/wiki/To_Liberate_God#Ranking_Rewards)
SAME_AS = {"65053": ("65058", "4000309")}


def rows(raw: bytes) -> list:
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    ranking = rows((args.files / RANKING).read_bytes())
    new = []
    for event, first in EVENTS.items():
        source, emblem = SAME_AS.get(event, (event, None))
        top = [r for r in ranking if r[SEASON] == source + "1" and r[FIRST_RANK] == "1"]
        if len(top) != 1:
            raise SystemExit(f"{event}: found {len(top)} top ranks")
        items = sorted(top[0][REWARD].split(","), key=lambda item: item.split(":")[0] == EMBLEM)  # the emblem goes last
        if items[-1].split(":")[0] != EMBLEM:
            raise SystemExit(f"{event}: no emblem")
        if emblem:
            items[-1] = f"{EMBLEM}:{emblem}:1"
        new += [(event, first + i * STEP, item) for i, item in enumerate(items)]
    files = {source: (args.files / source).read_bytes() for source in (CLIENT, SERVER)}
    old = [r for raw in files.values() for r in rows(raw)]
    used, extra = {r[ID] for r in old}, b""     # one number for the app and the server, free in both
    for event, first in EVENTS.items():
        mine = [r for r in old if r[EVENT] == event]
        if not mine or max(int(r[POINTS]) for r in mine) >= first:
            raise SystemExit(f"the list of {event} is missing or already goes this far")
        added = [(points, item) for e, points, item in new if e == event]
        start = max(int(r[ID]) for r in mine) + 1
        if any(str(start + i) in used for i in range(len(added))):
            start = int(event) * 1000 + 1       # no room before the next list: longer numbers
        for number, (points, item) in enumerate(added, start):
            if str(number) in used:
                raise SystemExit(f"reward {number} is taken")
            used.add(str(number))
            row = {ID: str(number), EVENT: event, POINTS: str(points), REWARD: item, SHOWN: "2"}
            extra += json.dumps(row, separators=(",", ":")).encode() + b"\n"
    for source, target in ((CLIENT, "native/" + CLIENT), (SERVER, SERVER.replace("exvius/data/", ""))):
        raw = files[source]
        path = args.out / target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw + (b"" if raw.endswith(b"\n") else b"\n") + extra)
        print(f"  {target}: {len(new)} rewards added")

    raw = (args.files / TEXT / ITEM_NAMES).read_bytes()
    known = {r["key"] for r in rows(raw)}
    given = {tuple(item.split(":")[:2]) for r in old for item in r[REWARD].split(",")}
    given |= {tuple(item.split(":")[:2]) for _, _, item in new}
    extra = b""
    for kind, (table, prefix, before) in OTHER_NAMES.items():
        names = {r["key"]: r["v"] for r in rows((args.files / TEXT / table).read_bytes())}
        for number in sorted(n for k, n in given if k == kind):
            key = f"MST_ITEM_NAME_{number}"
            if key in known:
                raise SystemExit(f"{ITEM_NAMES}: {key} is taken")
            if prefix + number not in names:
                print(f"  no name for {kind}:{number}")
                continue
            known.add(key)
            row = {"key": key, "v": [before + name for name in names[prefix + number]]}
            extra += json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
    path = args.out / TEXT.replace("exvius/data/", "") / ITEM_NAMES
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw + (b"" if raw.endswith(b"\n") else b"\n") + extra)
    print(f"  {path.relative_to(args.out)}: {extra.count(bytes([10]))} emblem and recipe names added")


if __name__ == "__main__":
    main()
