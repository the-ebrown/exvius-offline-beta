#!/usr/bin/env python3
"""Clash of Wills help: three offline pages instead of the four original ones (data only).

The help is a list of pictures per topic (F_PICTURE_STORY_MST). This puts the pages of mods/clash/help, drawn by
draw_clash_help.py, in the list for the event screen, and the corrected first page in the one for the difficulty
screen. The game only finds help pictures inside its archives, so they are added to tuto2.cpk; everything in it stays.
On a new release that ships Ver*_PSDIR8b1.dat or Ver*_tuto2.cpk, run it on those copies.
Usage: patch_clash_help.py --files DIR --out PACK_DIR
(DIR holds the unpatched Ver*_PSDIR8b1.dat, F_PICTURE_STORY_MST.ndjson and Ver*_tuto2.cpk)
"""
import argparse
import json
import sys
from pathlib import Path

import cpk

ART = Path(__file__).resolve().parent.parent / "mods" / "clash" / "help"
TOPIC, PAGES = "2Gszu9xN", "r3s2vGfq"
CHANGES = {
    "90015": (",".join(f"global_tfa_tuto1000_{n}.png" for n in (1, 2, 3, 4)),
              ",".join(f"clash_help_{n}.png" for n in (1, 2, 3))),
    "90017": ("global_tfa_tuto3000_1.png,global_tfa_tuto3000_2.png",
              "clash_help_difficulty.png,global_tfa_tuto3000_2.png"),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    for pattern, folder in (("Ver*_PSDIR8b1.dat", "native/mst"), ("F_PICTURE_STORY_MST.ndjson", "static/mst_decoded")):
        found = list(args.files.glob(pattern))
        if len(found) != 1:
            sys.exit(f"Expected one {pattern} in {args.files}, found {len(found)}")
        text, done = found[0].read_bytes().decode("utf-8"), 0
        lines = text.split("\n")
        for i, line in enumerate(lines):
            if not line.strip() or (row := json.loads(line))[TOPIC] not in CHANGES:
                continue
            old, new = CHANGES[row[TOPIC]]
            if row[PAGES] != old or line.count(old) != 1:
                sys.exit(f"{found[0].name}: topic {row[TOPIC]} has other pages than expected: {row[PAGES]}")
            lines[i], done = line.replace(old, new), done + 1
        if done != len(CHANGES):
            sys.exit(f"{found[0].name}: {done} of {len(CHANGES)} topics found")
        target = args.out / folder / found[0].name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes("\n".join(lines).encode("utf-8"))
        print(f"  {target}: {done} help topics")
    art = args.out / "native/en/sd/tuto"
    art.mkdir(parents=True, exist_ok=True)
    found = list(args.files.glob("Ver*_tuto2.cpk"))
    if len(found) != 1:
        sys.exit(f"Expected one Ver*_tuto2.cpk in {args.files}, found {len(found)}")
    pictures = {f.name: (f.read_bytes(), f.stat().st_size) for f in sorted(ART.glob("*.png"))}
    used = {name for _, new in CHANGES.values() for name in new.split(",") if name.startswith("clash_help")}
    if set(pictures) != used:
        sys.exit(f"Pictures in {ART} and in the lists differ: {sorted(set(pictures) ^ used)}")
    (art / found[0].name).write_bytes(cpk.add_files(cpk.unscramble(found[0].read_bytes()), pictures))
    print(f"  {art / found[0].name}: {len(pictures)} pictures added")


if __name__ == "__main__":
    main()
