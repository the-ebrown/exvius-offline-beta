#!/usr/bin/env python3
"""Twinkling Treant (area 6998, the raid that gives Christmas Thief Xon) stays open all year, on the Event tab.

Elvlin's lists open it from 2026-12-10 to 2026-12-31 on the Special tab. It is the only event with an end, and the end
has a year, so it would not come back by itself. Two lists have the dates: event_archive.json puts it on the Vortex,
raid_archive.json runs the raid. The end is moved and not removed, since the server may count on it being there;
2037-12-31 is what the game itself uses for "always open".

  python3 scripts/patch_twinkling_treant.py --game-assets game-assets.apk --overlay PACK/static/client/custom-rules.apk

  --game-assets  Elvlin's newest game-assets.apk, or his data packs, oldest first (the newest copy is used)
  --overlay      our custom-rules.apk, changed in place

Run it after build_notices.py and patch_event_scoring.py, which write the overlay and the same event list.
"""
import argparse
import io
import json
import zipfile
from pathlib import Path

from patch_event_scoring import newest_assets

EVENTS, RAIDS = "assets/rules/event_archive.json", "assets/rules/raid_archive.json"
AREA, NAME = "6998", "Twinkling Treant"
END = "2037-12-31"


def entry(data: dict, key: str, what: str) -> dict:
    found = [e for e in data["events"] if e.get(key) == AREA]
    if len(found) != 1 or found[0]["name"] != NAME or "ends" not in found[0]:
        raise SystemExit(f"{what}: {NAME} has other data now. If it has no end any more, this script is not needed")
    return found[0]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, nargs="+", required=True)
    ap.add_argument("--overlay", type=Path, required=True)
    args = ap.parse_args()

    with zipfile.ZipFile(args.overlay) as z:
        files = [(i, z.read(i)) for i in z.infolist()]
    ours = {i.filename: data for i, data in files}
    with zipfile.ZipFile(io.BytesIO(newest_assets(args.game_assets))) as z:
        events, raids = (json.loads((ours.get(n) or z.read(n)).decode("utf-8-sig")) for n in (EVENTS, RAIDS))

    event, raid = entry(events, "area", "event list"), entry(raids, "event_id", "raid list")
    event.update(ends=END, vortex_tab=0, vortex_category="event")
    raid["ends"] = END

    new = {EVENTS: events, RAIDS: raids}
    files = [(i, d) for i, d in files if i.filename not in new]
    for name, content in new.items():
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))  # fixed date: the same input gives the same file
        info.compress_type = zipfile.ZIP_DEFLATED
        files.append((info, json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()))
    with zipfile.ZipFile(args.overlay, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for info, data in files:
            z.writestr(info, data)
    print(f"{NAME}: on the Event tab, open until {END}")


if __name__ == "__main__":
    main()
