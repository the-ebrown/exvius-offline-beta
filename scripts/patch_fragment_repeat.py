#!/usr/bin/env python3
"""Let the Daily Fragment Challenge and the other fragment trials use the Repeat menu (data only).

The app turns Repeat off for "fragment quests", and knows them by the two party conditions of rule 3301 in one order:
first 1017 (a certain unit must be in the party), then 1018 (no two of the same unit). Swapped, both conditions still
count, but the check no longer matches. All 13 fragment trials share this rule. Fat Chocobo's two lines before and after
the daily challenge are removed, so nothing has to be tapped away between repeats.

  python3 scripts/patch_fragment_repeat.py --files DIR --out PACK_DIR
DIR is a copy of the app's files folder with UNPATCHED tables. scripts/new_release.py runs this.
"""
import argparse
from pathlib import Path

RULE, OLD, NEW = b'"Nd1B6ioG":"3301"', b'"1017:0,1018:0"', b'"1018:0,1017:0"'
SCRIPT = b"950010101"
STATIC = "exvius/data/static/"


def edit(files: Path, out: Path, found: list, target: str, change, expected: int) -> None:
    if len(found) != 1:
        raise SystemExit(f"{target}: expected one file in {files}, found {len(found)}")
    lines, hits = [], 0
    for line in found[0].read_bytes().split(b"\n"):
        new = change(line)
        hits += new != line
        if new is not None:
            lines.append(new)
    if hits != expected:
        raise SystemExit(f"{found[0].name}: {hits} rows to change, expected {expected}: already changed, or a new release differs")
    path = out / target / found[0].name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\n".join(lines))
    print(f"  {found[0].name}: {hits} rows")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    def rule(line: bytes):
        return line.replace(OLD, NEW) if RULE in line else line

    def talk(line: bytes):
        return None if SCRIPT in line and b"Fat Chocobo" in line else line

    f = args.files
    edit(f, args.out, list((f / "mst").glob("Ver*_7s4egUBN.dat")), "native/mst", rule, 1)
    edit(f, args.out, list((f / STATIC / "mst_decoded").glob("F_RULE_MST.ndjson")), "static/mst_decoded", rule, 1)
    edit(f, args.out, list((f / "localized_texts/en").glob("Ver*_dhR7sSxt.dat")), "native/localized_texts/en", talk, 2)
    edit(f, args.out, list((f / STATIC / "text_decoded").glob("F_TEXT_BATTLE_SCRIPT.ndjson")), "static/text_decoded", talk, 2)


if __name__ == "__main__":
    main()
