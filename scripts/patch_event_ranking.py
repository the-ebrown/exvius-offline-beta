#!/usr/bin/env python3
"""Pay the top ranking rewards of World of Visions and Dark Visions events through their points list.

The offline server shows an event's ranking but never pays ranking rewards. This adds the rewards of the top rank to the
end of the event's points list, one item each, so they are earned by score. The rewards come from the game's own ranking
table. It also completes the points list of Dark Visions Abyss 7, of which only the unit's own rewards were left, and
adds unit fragments to the Dark Visions rounds that give a unit (house rule). No app change is needed. The rewards page only knows item names and shows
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
    # Dark Visions, rounds 1 to 32. Rounds 1 to 3 and 27 have less room: their own last reward needs nearly
    # everything, so the ranking rewards come a little before it (5,000 between theirs and the others)
    "65000": 1295000, "65002": 1295000, "65004": 1295000,       # perfect 1,440,000
    "65005": 1480000,                                           # 1,650,000
    **dict.fromkeys(("65006", "65007", "65008", "65009", "65010", "65011", "65012"), 1680000),          # 1,870,000
    **dict.fromkeys(("65014", "65015", "65017", "65018", "65022"), 1930000),                            # 2,144,000
    "65020": 2450000,                                           # 2,724,000
    "65021": 1530000,                                           # 1,704,000
    "65024": 2380000,                                           # 2,650,000
    **dict.fromkeys(("65026", "65028", "65031"), 2480000),      # 2,760,000
    **dict.fromkeys(("65032", "65034", "65038", "65039", "65041", "65043", "65044"), 1720000),          # 1,916,000
    "65040": 1725000,                           # 1,916,000: a perfect run needs more damage for its own last reward
    "65048": 3510000, "65050": 3510000,         # 3,836,000
    "68007": 1110000,                           # Dark Visions Abyss 7, 1,240,000
    # Dark Visions rounds with a number in their name (JP rounds, 44). Rounds 35 to 54 need 3,500,000 of 3,640,000
    # points for their own last reward, so the ranking rewards come before it there too
    "76002": 4130000,                           # perfect 4,590,000
    "76004": 6310000,                           # 7,020,000
    **{f"760{n}": 3520000 for n in range(27, 31)},              # 3,920,000
    **{f"760{n}": 3270000 for n in range(31, 35)},              # 3,640,000
    **{f"760{n}": 3275000 for n in range(35, 55) if n != 44}, "65062": 3275000,
    "76055": 1540000, "76056": 1540000,         # 1,710,000
}
# Dark Visions Abyss 7: the game only has rows 1, 3, 5, 7, 10 and 12 of its list, the unit's pearls. The rows between are
# the ones of Abyss 9 (https://exvius.fandom.com/wiki/Dark_Visions_Abyss/JP), which has its pearls at the same points;
# the ticket is the one of Abyss 7's month.
MATTER, TICKET, GALVANITE = "20:235018200:{}:100", "20:882000016:1:100", "20:107005000:1:100"
GIGANTUAR, MOOGLE = "10:902000405:1:100:1", "10:90600010{}:1:100:1:0:0:0:1100000{:03}"
COMPLETE = {"68007": {
    2: (200000, MATTER.format(100)), 4: (300000, MATTER.format(250)), 6: (400000, TICKET), 8: (500000, MATTER.format(250)),
    9: (550000, GALVANITE), 11: (650000, MATTER.format(400)), 13: (750000, "20:235037700:1:100"), 14: (800000, GIGANTUAR),
    15: (850000, MOOGLE.format(4, 50)), 16: (900000, GIGANTUAR), 17: (950000, GALVANITE), 18: (1000000, MOOGLE.format(5, 100)),
    19: (1015000, TICKET), 20: (1035000, GIGANTUAR), 21: (1050000, MATTER.format(500)), 22: (1100000, "50:1:1000")}}
BEFORE_LAST = {"65000", "65002", "65004", "65040", "65062", *(f"760{n}" for n in range(35, 55) if n != 44)}
# The game's data has no emblems of the JP rounds
NO_EMBLEM = {"65000", "65002", "65004", "65040", "65062", *(event for event in EVENTS if event.startswith("76"))}
# JP rounds 2 to 45 (65062 is 44) are not in the ranking table: the rewards of the same or nearest Global round. The summon
# tickets JP gave from round 35 on have no summon in the game until round 46
LIKE = {"76002": "65002", "76004": "65005", "76027": "65031", "76028": "65034", "76029": "65038", "76030": "65039",
        "76031": "65041", "76032": "65041", "76033": "65043", "76034": "65044", "76035": "65048", "76036": "65048",
        **{f"760{n}": "65050" for n in range(37, 46) if n != 44}, "65062": "65050"}
# JP rounds 46 to 56: https://exvius.fandom.com/wiki/Dark_Visions_-_The_Advent_of_Chaos/JP (round 54, with each round's own
# tickets) and the pages of the last two, The End of Chaos and The Final Feast of Chaos. Round: NV ticket, other ticket
TICKETS = {46: (882000018, 882000017), 47: (882000043, 882000042), 48: (882000090, 882000089), 49: (882000114, 882000113),
           50: (882000137, 882000136), 51: (882000161, 882000160), 52: (882000182, 882000181), 53: (882000205, 882000204),
           54: (882000224, 882000223), 55: (882000231, 882000228), 56: (882000231, 882000228)}
# House rule: rounds that give a unit at 3,400,000 points also pay some of its fragments just before it. EX+3 takes 350.
# With one copy kept and the others dismantled for 50 each, all rounds of a unit together give that.
# fragment: (amount, rounds)
FRAGMENTS_AT = 3390000
FRAGMENTS = {"250016500": (150, (35, 36)),                  # Black Flame Hyoh
             "250020300": (50, (37, 52, 53, 54)),           # Dark Dragon Buffon
             "250025700": (85, (39, 40, 41)),               # Hell Ice Emperor Vlad
             "250029800": (150, (42, 43)),                  # Black Wolf Fang Sol
             "250033400": (30, (44, 45, 46, 47, 48))}       # Black Lightning Claw Karyche


def last_rounds(number: int) -> str:
    matter, gigantuar, moogle = (12000, 15, 3) if number > 54 else (2000, 10, 2)
    nv, other = TICKETS[number]
    return (f"50:1:50000,20:235018200:{matter}:100,10:902000405:{gigantuar}:100:1,"
            f"10:906000105:{moogle}:100:1:0:0:0:1100000100,20:{nv}:4:100,20:{other}:15:100,20:107005000:2:100")


REWARDS = {f"760{n}": last_rounds(n) for n in TICKETS}
# Not in the game's ranking table: the same rewards as Rosfield, with its own emblem
# (https://exvius.fandom.com/wiki/To_Liberate_God#Ranking_Rewards)
SAME_AS = {"65053": ("65058", "4000309"),
           "65028": ("65028", "4000112")}       # the table repeats the March 2022 emblem; this is the one of May 2022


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
        source, emblem = SAME_AS.get(event, (LIKE.get(event, event), None))
        top = [r[REWARD] for r in ranking if r[SEASON] == source + "1" and r[FIRST_RANK] == "1"]
        if event in REWARDS:
            top = [REWARDS[event]]
        if len(top) != 1:
            raise SystemExit(f"{event}: found {len(top)} top ranks")
        items = sorted(top[0].split(","), key=lambda item: item.split(":")[0] == EMBLEM)  # the emblem goes last
        if event in LIKE and items[-1].split(":")[0] == EMBLEM:
            items.pop()
        if (items[-1].split(":")[0] == EMBLEM) == (event in NO_EMBLEM):
            raise SystemExit(f"{event}: emblem missing or not expected")
        if emblem:
            items[-1] = f"{EMBLEM}:{emblem}:1"
        new += [(event, first + i * STEP, item) for i, item in enumerate(items)]
    files = {source: (args.files / source).read_bytes() for source in (CLIENT, SERVER)}
    old = [r for raw in files.values() for r in rows(raw)]
    used, extra = {r[ID] for r in old}, b""     # one number for the app and the server, free in both
    between = {}                                # row to put them after -> rows

    def add(event: str, number: int, points: int, item: str, shown: str, own: list) -> None:
        nonlocal extra
        if str(number) in used:
            raise SystemExit(f"reward {number} is taken")
        used.add(str(number))
        row = {ID: str(number), EVENT: event, POINTS: str(points), REWARD: item, SHOWN: shown}
        line = json.dumps(row, separators=(",", ":")).encode() + b"\n"
        if points > max(int(r[POINTS]) for r in own):
            extra += line
        else:
            before = max((r for r in own if int(r[POINTS]) < points), key=lambda r: int(r[POINTS]))
            between[before[ID]] = between.get(before[ID], b"") + line

    for event, missing in COMPLETE.items():
        own = [r for r in old if r[EVENT] == event]
        for row, (points, item) in missing.items():
            add(event, int(event) * 100 + row, points, item, "1", own)
        old += [{ID: str(int(event) * 100 + row), EVENT: event, POINTS: str(points), REWARD: item}
                for row, (points, item) in missing.items()]
    for event, first in EVENTS.items():
        mine = [r for r in old if r[EVENT] == event]
        if not mine or (max(int(r[POINTS]) for r in mine) >= first) != (event in BEFORE_LAST):
            raise SystemExit(f"the list of {event} is missing or already goes this far")
        added = [(points, item) for e, points, item in new if e == event]
        start = max(int(r[ID]) for r in mine) + 1
        if any(str(start + i) in used for i in range(len(added))):
            start = int(event) * 1000 + 1       # no room before the next list: longer numbers
        for number, (points, item) in enumerate(added, start):
            add(event, number, points, item, "2", mine)
    fragments = 0
    for item, (amount, numbers) in FRAGMENTS.items():
        for number in numbers:                  # numbers of their own, so the ranking rewards keep theirs
            event = "65062" if number == 44 else f"760{number}"
            add(event, int(event) * 1000 + 101, FRAGMENTS_AT, f"20:{item}:{amount}:100", "2",
                [r for r in old if r[EVENT] == event])
            fragments += 1
    for source, target in ((CLIENT, "native/" + CLIENT), (SERVER, SERVER.replace("exvius/data/", ""))):
        raw = files[source]
        path = args.out / target
        path.parent.mkdir(parents=True, exist_ok=True)
        lines, placed = [], 0
        for line in (raw + (b"" if raw.endswith(b"\n") else b"\n")).splitlines(keepends=True):
            lines.append(line)
            after = between.get(json.loads(line)[ID]) if line.strip() else None
            if after:
                lines.append(after)
                placed += 1
        if placed != len(between):
            raise SystemExit(f"{source}: {len(between) - placed} rows are missing")
        path.write_bytes(b"".join(lines) + extra)
        print(f"  {target}: {len(new) + sum(map(len, COMPLETE.values())) + fragments} rewards added")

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
