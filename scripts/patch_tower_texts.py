#!/usr/bin/env python3
"""Adds the texts of tower battles (Soul Palace Eltira) that are in no version of the data.

Without them the game shows the text's name, like TOWER_DECK_CHANGE on the Swap screen. All of the game's interface
texts are in one table that exists twice (Ver264 and Ver265), as plain lines NAME^English^English; mst_text.bin does
not hold it. Give the newest copies of both, for example from data pack quest-raid-event-data-r36:

  python3 scripts/patch_tower_texts.py --tables Ver264_0ThfQQWd.dat Ver265_0ThfQQWd.dat --out mods/custom-rNN
"""
import argparse
import sys
from pathlib import Path

NAMES = ("Ver264_0ThfQQWd.dat", "Ver265_0ThfQQWd.dat")
TEXTS = {
    "TOWER_DECK_CHANGE": "Choose the party to swap in.",
    "TOWER_MOOGLE_COMMENT": "Three parties, one tower! Swap them wisely, kupo!",
    # The pop-up shows one of the first two, then every reason that applies, with nothing in between
    "TOWER_NG_PARTY": "You can't start with these parties.",
    "TOWER_NG_LOAD_PARTY": "This party can't be loaded.",
    "TOWER_NG_PARTY_REASON_EMPTY": "<br>The party has no units.",
    "TOWER_NG_PARTY_REASON_EMPTY_PARTY": "<br>A party has no units.",
    "TOWER_NG_PARTY_REASON_SAME_UNIT": "<br>A unit is in more than one party.",
    "TOWER_NG_PARTY_REASON_UNIT_SERIES_IN_DECK": "<br>A party has the same unit more than once.",
    "TOWER_NG_PARTY_REASON_EQUIP_BEAST": "<br>An esper is used more than once.",
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tables", type=Path, nargs=2, required=True, help="the two tables, newest copies")
    ap.add_argument("--out", type=Path, required=True, help="data pack folder")
    args = ap.parse_args()
    if sorted(p.name for p in args.tables) != sorted(NAMES):
        sys.exit(f"Expected {' and '.join(NAMES)}")
    out = args.out / "native/localized_texts/en"
    out.mkdir(parents=True, exist_ok=True)
    for path in args.tables:
        text = path.read_bytes().decode("utf-8")
        lines = text.split("\n")
        have = {line.split("^")[0] for line in lines}
        if "BUFF_DESC_0" not in have:
            sys.exit(f"{path}: not the plain interface texts")
        new = {k: v for k, v in TEXTS.items() if k not in have}
        body = text if text.endswith("\n") else text + "\n"
        body += "".join(f"{k}^{v}^{v}\n" for k, v in new.items())
        (out / path.name).write_bytes(body.encode("utf-8"))
        print(f"{path.name}: added {len(new)} of {len(TEXTS)} texts")


if __name__ == "__main__":
    main()
