#!/usr/bin/env python3
"""Give World of Visions and Dark Visions events their original points and reward list.

Elvlin's server only pays an event properly when rules/event_archive.json (in his game-assets.apk) has a
"world_of_visions" entry for it. Without one it uses small stand-in points and the first event's rewards, so the last
rewards can't be reached. This adds the missing entries and puts the file in our custom-rules.apk overlay, next to the
friends, notices and summons already in it. The point values need an app built with
scripts/patch_native_event_scoring.py.

  python3 scripts/patch_event_scoring.py --game-assets game-assets.apk --overlay mods/custom-r36/static/client/custom-rules.apk

  --game-assets  Elvlin's newest game-assets.apk, or his data packs, oldest first (the newest copy is used)
  --overlay      our custom-rules.apk, changed in place

Run it after build_notices.py, which writes the overlay from scratch. If Elvlin adds an entry for one of these events
himself, his is kept.
"""
import argparse
import io
import json
import zipfile
from pathlib import Path

from patch_summon_odds import newest_assets

ARCHIVE = "assets/rules/event_archive.json"


WIKI = "https://exvius.fandom.com/wiki/"
LISTS = "data/mst_decoded/F_SEASON_EVENT_REWARD_MST.ndjson#"
NO_CAP = 100_000_000                            # points: some final battles had no limit for damage
EARLY = {"ko_max": 10000, "ko_step": 1000, "chain_max": 10000}   # until 2023; later events use the server's own numbers


def key(name: str, area: int, stage: int = None) -> str:
    """The app patch writes a number as one character counted from "0", so area 10 is ":"."""
    return name + chr(48 + area) + ("" if stage is None else str(stage))


def event(schedule: str, page: str, final: int, clears: list, damage: list, received: int = 0) -> tuple:
    """clears and damage: one entry per area, in the order of the areas in the list (None: no such area).
    received: most points for damage received in the early events; 0 for a later event."""
    out = {"final_mission": str(final), "final_damage_cap": damage[-1]}
    for area, (stages, most) in enumerate(zip(clears, damage, strict=True), 1):
        if stages is None:
            continue
        stages = stages if isinstance(stages, dict) else dict(enumerate(stages, 1))
        out.update({key("clear", area, stage): value for stage, value in stages.items()})
        out[key("damage", area)] = most
    if received:
        out.update(EARLY, received_max=received,
                   damage_received_penalty_source="Exvius Custom: not known, so To Liberate God's, in proportion")
    out.update(reward_source=LISTS + schedule, scoring_source=f"{WIKI}{page}#Scoring_Rules")
    return schedule, out


# By area. The reward list is the one the game's own challenges name with the area, as in "65045:9944" (F_CHALLENGE rows
# of mst/Ver*_67456bd9.dat); for 9948 it is the one with the emblem and the last points given on the wiki.
THREE, TWO = [30000, 80000, 100000], [30000, 100000]
EVENTS = {
    # Trials of Mana: area 9 is the story, and the last battle is area 10, stage 3
    "943": event("65019", "Battle_with_the_Benevodons", 9431003, [THREE] * 7 + [[200000], None, {3: 250000}],
                 [30000] * 8 + [None, NO_CAP], 10000),
    # Xenogears
    "951": event("65025", "Celestial_Machinery", 9510601, [THREE] * 5 + [[200000]],
                 [17000] * 2 + [29000] * 2 + [64000, 130000], 10000),
    # Visectrum
    "954": event("65027", "Battle_at_Visectrum%27s_Peak", 9540701, [[30000, 80000]] * 5 + [[200000] * 2, [250000]],
                 [11000, 17000, 23000, 29000, 240000, 100000, NO_CAP], 20000),
    # The Adventure of Dai
    "957": event("65030", "DRAGON_QUEST_The_Adventure_of_Dai", 9570601, [[30000, 70000]] * 5 + [[200000]],
                 [17000] * 5 + [130000], 20000),
    # Final Fantasy X
    "961": event("65033", "Footsteps_of_the_High_Summoner", 9610801,
                 [[30000, 80000]] * 4 + [[80000, 200000]] * 2 + [[100000, 200000], [200000]],
                 [17000] * 4 + [29000] * 2 + [52000, 130000], 20000),
    # Legend of Mana
    "9915": event("65023", "The_Fleeting_Fate_of_the_Jumi", 99150701,
                  [[60000, 160000, 200000]] * 5 + [[60000, 160000, 200000, 400000], [500000]],
                  [17000] * 3 + [29000] * 2 + [52000, 130000], 20000),
    # Final Fantasy VII
    "9922": event("65037", "Battles_Begin_in_the_City_of_Mako", 99220701, [TWO] * 6 + [[200000]],
                  [17000] * 4 + [29000, 52000, 130000], 20000),
    "9939": event("65042", "A_Fate_Written_Before_Time", 99390701, [TWO] * 6 + [[200000]],
                  [17000] * 4 + [29000, 52000, 215000], 20000),
    # Final Fantasy XIII
    "9944": event("65045", "Cast_from_Paradise", 99440701, [TWO] * 6 + [[200000]],
                  [17000] * 4 + [29000, 52000, 290000], 20000),
    # The Adventure of Dai, second event
    "9948": event("65047", "DRAGON_QUEST_The_Adventure_of_Dai_(Update)", 99480601, [[42000, 62000]] * 5 + [[200000]],
                  [17000] * 5 + [290000]),
    # Final Fantasy XV
    "9950": event("65049", "The_Long_Road", 99500701, [[5000, 10000]] * 6 + [[200000]],
                  [17000] * 4 + [29000, 52000, 290000]),
    # Dark Visions Abyss 7. The wiki has the rules of Abyss 9; Abyss 7 has the same reward steps
    "2006": event("68007", "Dark_Visions_Abyss/JP", 20060201, [[80000], [80000]], [NO_CAP] * 2),
}


def dark_visions(number: int, area: str, schedule: str) -> tuple:
    """A Global round of Dark Visions, from its page on the wiki."""
    received = 10000 if number < 20 else 20000 if number < 31 else 0
    last = None
    if number < 4:
        clears, damage = [[10000] * 5, [20000] * 5, [30000, 30000, 30000, 50000, 100000]], [30000] * 3
    elif number == 17:                          # its last battle is 4-3, although the mission is numbered 5-1
        clears, damage, last = [[50000, 100000]] * 3 + [[50000, 100000, 200000]], [30000] * 3 + [121415], 501
    elif number < 19:
        # The wiki only has the final battles of rounds 4 and 5: 150,000 and 200,000. Three finals: 150,000 twice
        final = {4: [[150000, 200000]], 5: [[150000], [150000], [200000]], 6: [[150000], [150000], [200000]]}.get(number, [[150000, 150000, 200000]])
        first = 6 if number == 16 else 4
        clears = [[50000, 100000]] * first + final
        damage = [30000] * first + [121415 if number > 11 else 30000] * len(final)
    else:                                       # round 19's are not on the wiki: like round 20
        clears = [[30000, 50000]] * 4 + [[80000, 80000], [80000]] if number > 30 else \
            [[30000, 80000]] * 4 + [[100000, 100000], [200000]]
        damage = ([50000] * 2 + [100000] * 2 + [240000] if number < 23 else [17000] * 4 + [50000]) + [NO_CAP]
    page = "Dark_Visions_-_The_Advent_of_Chaos" + (f"_{number}" if number > 1 else "")
    return event(schedule, page, int(f"{area}{last or len(clears) * 100 + len(clears[-1]):04}"), clears, damage, received)


# Rounds 1 to 32, with their reward list. The game's ranking table has exactly one season for each round, in this order;
# the areas its challenges name (F_CHALLENGE) and the rewards on the wiki agree.
DARK_VISIONS = """920:65000 922:65002 924:65004 925:65005 926:65006 927:65007 928:65008 929:65009 934:65010 935:65011
    936:65012 938:65014 939:65015 941:65017 942:65018 944:65020 945:65021 946:65022 949:65024 953:65026 955:65028 959:65031
    9918:65032 9919:65034 9925:65038 9926:65039 9931:65040 9934:65041 9937:65043 9945:65044 9949:65048 9953:65050"""
EVENTS.update({area: dark_visions(number, area, schedule) for number, (area, schedule) in
               enumerate((pair.split(":") for pair in DARK_VISIONS.split()), 1)})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, nargs="+", required=True)
    ap.add_argument("--overlay", type=Path, required=True)
    args = ap.parse_args()

    with zipfile.ZipFile(io.BytesIO(newest_assets(args.game_assets))) as z:
        archive = json.loads(z.read(ARCHIVE))
    for area, (schedule, scoring) in EVENTS.items():
        found = [e for e in archive["events"] if e.get("area") == area and e.get("native_mode") == "parade"]
        if len(found) != 1:
            raise SystemExit(f"event {area}: found {len(found)} times in Elvlin's list")
        if "world_of_visions" in found[0]:
            print(f"{found[0]['name']}: Elvlin has his own entry now, kept")
            continue
        if found[0].get("native_schedule", schedule) != schedule:   # since r58 some have the list, but not the points
            raise SystemExit(f"event {area}: Elvlin uses reward list {found[0]['native_schedule']}, we {schedule}")
        found[0].update(native_schedule=schedule, world_of_visions=scoring)
        print(f"{area} {found[0]['name']}: original points and reward list {schedule}")

    with zipfile.ZipFile(args.overlay) as z:
        files = [(i, z.read(i)) for i in z.infolist() if i.filename != ARCHIVE]
    info = zipfile.ZipInfo(ARCHIVE, (2026, 1, 1, 0, 0, 0))  # fixed date: the same input gives the same file
    info.compress_type = zipfile.ZIP_DEFLATED
    files.append((info, json.dumps(archive, ensure_ascii=False, separators=(",", ":")).encode()))
    with zipfile.ZipFile(args.overlay, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for info, data in files:
            z.writestr(info, data)
    print(f"Wrote {args.overlay}: {len(files)} files")


if __name__ == "__main__":
    main()
