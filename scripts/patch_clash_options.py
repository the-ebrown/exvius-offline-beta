#!/usr/bin/env python3
"""Clash of Wills: add Aldhibah's missing challenge option (data only).

His list names 8 options, but option 8004, "Enemy HP Lock (50%)", has no row, only its name and description. With 7
options the screen miscounts the rows (it counts one when its right box is filled), doesn't scroll, and the last box
covers the Party button. The row is a copy of the next boss's, 8005 (3 stars, +65%), with Aldhibah's own number.
It stops if the option is there, or if any list has another gap or an odd number of options.
Usage: patch_clash_options.py --files DIR --out PACK_DIR
(DIR holds Ver*_ea60f5f4.dat, F_TFA_GAMBIT_MST.ndjson and F_TFA_GAMBIT_EVENT_MST.ndjson)
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ID, EVENT, LIST = "d1499fb3", "pvS5A4kE", "i1kVPwjL"
SWAP = (('"8005"', '"8004"'), ('"1:950400001"', '"1:950300001"'))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    lists = [json.loads(x) for x in (args.files / "F_TFA_GAMBIT_EVENT_MST.ndjson").read_text("utf-8").split("\n") if x.strip()]
    used = [(r[EVENT], x.strip()) for r in lists for x in r[LIST].split(",")]
    if odd := [e for e, n in Counter(e for e, _ in used).items() if n % 2]:
        sys.exit(f"Lists with an odd number of options: {odd}")
    for pattern, folder in (("Ver*_ea60f5f4.dat", "native/mst"), ("F_TFA_GAMBIT_MST.ndjson", "static/mst_decoded")):
        found = list(args.files.glob(pattern))
        if len(found) != 1:
            sys.exit(f"Expected one {pattern} in {args.files}, found {len(found)}")
        lines = found[0].read_bytes().decode("utf-8").split("\n")
        ids = [json.loads(x)[ID] if x.strip() else "" for x in lines]
        if missing := {x for _, x in used} - set(ids) - {"8004"} or "8004" in ids:
            sys.exit(f"{found[0].name}: not as expected ({missing})")
        row = lines[ids.index("8005")]
        for old, new in SWAP:
            if row.count(old) != 1:
                sys.exit(f"Option 8005 is not the known one: {row}")
            row = row.replace(old, new)
        lines.insert(ids.index("8005"), row)
        target = args.out / folder / found[0].name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes("\n".join(lines).encode("utf-8"))
        print(f"  {target}: option 8004 added")


if __name__ == "__main__":
    main()
