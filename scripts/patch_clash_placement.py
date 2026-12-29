#!/usr/bin/env python3
"""Clash of Wills: put Aldhibah's base form in its place (data only).

Every boss stands on the same spot, and its layout file (monster_cgg) centers the picture there. The one of Aldhibah's
base form is off, so it stood too high and in the middle of the party. This moves the picture and its shadow to where
the evolved form has them. The game reads layout files from its archives, so the whole archive goes in the pack.
On a new release that ships Ver*_monster_sg_common.cpk, run it on that copy.
Usage: patch_clash_placement.py --archive Ver87_monster_sg_common.cpk --out PACK_DIR
"""
import argparse
import hashlib
import sys
from pathlib import Path

import cpk

NAME = "monster_cgg_900000058.csv"
PACKED_SHA = "21e11ba16d95422f4633b42f967508ebb7fe3e231d0b156186ba23c75a625591"  # the only version known: the file below is written from it
SHEET_X = (56, 352, 648, 944)
LAYOUT = "".join(f"0,2,-90,-174,0,0,100,0,{x},88,184,184,0,-80,-27,0,0,100,0,16,576,176,40,0,\r\n" for x in SHEET_X) \
    + "0,1,-90,-174,0,0,100,0,1240,88,184,184,0,\r\n"  # it was -41,-195 and -31,-48


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    data = args.archive.read_bytes()
    try:
        files = cpk.listing(data)
    except Exception:
        data = cpk.unscramble(data)
        files = cpk.listing(data)
    if NAME not in files:
        sys.exit(f"{NAME} is not in {args.archive}")
    if hashlib.sha256(cpk.read(data, files[NAME])[0]).hexdigest() != PACKED_SHA:
        sys.exit(f"{NAME} is not the known one: already patched, or changed by a new release")
    target = args.out / "native/common_lang/sd/monster" / args.archive.name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(cpk.replace_file(data, NAME, LAYOUT.encode()))
    print(f"  {target}: {NAME} moved 49 left, 21 down")


if __name__ == "__main__":
    main()
