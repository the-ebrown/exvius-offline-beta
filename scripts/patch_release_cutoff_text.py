#!/usr/bin/env python3
"""The rules screen of Dark Visions Abyss says that everyone may come (data only).

Goes with scripts/patch_native_release_cutoff.py, which lifts the ban on newer and Global-only units. Changes the two
texts of rule 4506 in the English table, in Elvlin's copy of it and in mst_text.bin.

  python3 scripts/patch_release_cutoff_text.py --base DIR [DIR ...] --out PACK_DIR
Each DIR is laid out like a pack; the first that has a file wins. mst_text.bin must be the one the other scripts made,
so run this after patch_monster_names.py. scripts/new_release.py does.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_ability_awakenings import patch_mst_text_bin  # noqa: E402
from patch_event_bonuses import EN, TEXT, Files, dump  # noqa: E402
from patch_monster_names import change_texts, text_index  # noqa: E402

NEW = {
    "MST_RULE_COND_4506": ("Val and Careena cannot join.", "All units, equipment, materia and<br>vision cards are allowed."),
    "MST_RULE_DESC_4506": ("Only parties that meet these conditions", "House rule: no restrictions."),
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    f = Files(args.base, args.out)

    def swap(rows: list, key_of, text_of, make) -> list:
        """The rows with the new texts; stops unless each was there once with the text we know."""
        found = []
        for i, row in enumerate(rows):
            if row.strip() and (key := key_of(row)) in NEW:
                if not text_of(row).startswith(NEW[key][0]):
                    sys.exit(f"{key} has another text now: {text_of(row)}")
                found.append(key)
                rows[i] = make(row, NEW[key][1])
        if sorted(found) != sorted(NEW):
            sys.exit(f"Expected {sorted(NEW)}, found {found}")
        return rows

    path = f.find(f"{EN}Ver*_a6kiwI22.dat")
    table = "\n".join(swap(path.read_bytes().decode().split("\n"), lambda r: r.split("^")[0], lambda r: r.split("^")[1],
                           lambda r, new: "^".join([r.split("^")[0]] + [new] * (len(r.split("^")) - 1)))).encode()
    f.write(path, table)
    decoded = f.find(TEXT + "F_TEXT_RULE_DESCRIPTION.ndjson")
    f.write(decoded, "\n".join(swap(
        decoded.read_bytes().decode().split("\n"), lambda r: json.loads(r)["key"], lambda r: json.loads(r)["v"][0],
        lambda r, new: dump({**(row := json.loads(r)), "v": [new] * len(row["v"])}))).encode())
    index = f.find(EN + "mst_text.bin")
    raw = index.read_bytes()
    f.write(index, patch_mst_text_bin(change_texts(raw, {k: new for k, (_, new) in NEW.items()}), [],
                                      {text_index(raw, path.name): len(table)}))
    print("Dark Visions Abyss: the rules screen says that everyone may come")


if __name__ == "__main__":
    main()
