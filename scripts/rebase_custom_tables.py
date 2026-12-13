#!/usr/bin/env python3
"""Re-apply Exvius Custom table edits on top of a newer upstream data pack (three-way, row by row).

Upstream packs replace whole files, so a new upstream pack that ships a table we patch either drops our
rows (if it loads after our pack) or has its own fixes undone by our older copy (if ours loads after it).
This rebuilds each such table as: the new upstream file + every row we changed relative to the upstream
file our copy was built from. A row both sides changed is merged column by column; if both changed the
same column to different values, the script stops and lists them.

  base     = the upstream pack our current custom copy was built from (e.g. exvius-content-r49.zip)
  ours     = our newest custom pack holding the table (e.g. dist/exvius-custom-r9.zip)
  upstream = the new upstream pack (e.g. exvius-content-r52.zip)

Tables handled (only those present in all three packs are rebuilt): the NDJSON master tables below and
their static/mst_decoded mirrors. M9K0SJgR.i is regenerated from the merged recipe table. Text tables and
mst_text.bin are handled by scripts/rebase_custom_text.py.

Usage:
  python3 scripts/rebase_custom_tables.py --base exvius-content-r49.zip \\
    --ours dist/exvius-custom-r9.zip --upstream exvius-content-r52.zip --out mods/custom-r11
"""
import argparse
import json
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_ability_awakenings import build_sublimation_index  # noqa: E402

TABLES = [
    "native/mst/Ver669_TK61DudV.dat",            # F_ABILITY_MST
    "native/mst/Ver404_7FGj2bCh.dat",            # F_ABILITY_EXPLAIN_MST
    "native/mst/Ver276_M9K0SJgR.dat",            # F_SUBLIMATION_RECIPE_MST
    "static/mst_decoded/F_ABILITY_MST.ndjson",
    "static/mst_decoded/F_ABILITY_EXPLAIN_MST.ndjson",
    "static/mst_decoded/F_SUBLIMATION_RECIPE_MST.ndjson",
]
RECIPES, RECIPE_INDEX = "native/mst/Ver276_M9K0SJgR.dat", "native/mst/M9K0SJgR.i"
IGNORED_COLUMNS = {"provenance", "source"}  # notes only, not read by the game


def load(raw: bytes) -> tuple:
    """(rows in file order as dicts, original line of each row by id(), row key columns, separators)."""
    lines = [line for line in raw.decode("utf-8").splitlines() if line.strip()]
    rows = [json.loads(line) for line in lines]
    original = {id(r): line for r, line in zip(rows, lines)}
    seps = (", ", ": ") if lines[0].startswith('{"') and '": ' in lines[0][:80] else (",", ":")
    first = next(iter(rows[0]))
    if len({r[first] for r in rows}) == len(rows):
        return rows, original, (first,), seps
    second = list(rows[0])[1]
    return rows, original, (first, second), seps


def same(a: dict, b: dict) -> bool:
    """Equal apart from note columns."""
    if a is None or b is None:
        return a is b
    return {k: v for k, v in a.items() if k not in IGNORED_COLUMNS} == \
        {k: v for k, v in b.items() if k not in IGNORED_COLUMNS}


def key_of(row: dict, cols: tuple):
    return tuple(row.get(c) for c in cols)


def merge(name: str, base: bytes, ours: bytes, upstream: bytes) -> tuple:
    b_rows, _, cols, _ = load(base)
    o_rows, o_line, _, _ = load(ours)
    n_rows, n_line, _, seps = load(upstream)
    lines = {**o_line, **n_line}
    b = {key_of(r, cols): r for r in b_rows}
    o = {key_of(r, cols): r for r in o_rows}
    n = {key_of(r, cols): r for r in n_rows}
    conflicts, stats = [], {"changed": 0, "added": 0, "removed": 0, "column_merged": 0}

    out = []
    for k, n_row in n.items():
        if k not in o and k in b:                    # we removed it
            stats["removed"] += 1
            continue
        o_row = o.get(k)
        b_row = b.get(k)
        if o_row is None or same(o_row, b_row):      # untouched by us (note columns aside)
            out.append(n_row)
            continue
        if b_row is None or same(n_row, b_row):      # only we changed (or both added the same key)
            if b_row is None and o_row != n_row:
                conflicts.append(f"{k}: added by both sides with different contents")
            out.append(o_row)
            stats["changed"] += 1
            continue
        merged = dict(n_row)                         # both changed: column by column
        for col in set(o_row) | set(n_row):
            ov, bv, nv = o_row.get(col), b_row.get(col), n_row.get(col)
            if ov == bv or ov == nv:
                continue
            if nv != bv and col not in IGNORED_COLUMNS:
                conflicts.append(f"{k} column {col}: base={bv!r} ours={ov!r} upstream={nv!r}")
            merged[col] = ov
        out.append(merged)
        stats["column_merged"] += 1
    for k, o_row in o.items():                        # rows we added
        if k not in b and k not in n:
            out.append(o_row)
            stats["added"] += 1
    if conflicts:
        sys.exit(f"{name}: {len(conflicts)} conflicting change(s):\n  " + "\n  ".join(conflicts[:40]))
    # untouched rows keep their exact original text; merged rows use the upstream file's style
    text = "".join((lines.get(id(r)) or json.dumps(r, ensure_ascii=False, separators=seps)) + "\n" for r in out)
    return text.encode("utf-8"), stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", type=Path, required=True, help="upstream pack our custom copy was built from")
    ap.add_argument("--ours", type=Path, required=True, help="newest custom pack holding the tables")
    ap.add_argument("--upstream", type=Path, required=True, help="new upstream pack")
    ap.add_argument("--out", type=Path, required=True, help="staging directory for the new custom pack")
    args = ap.parse_args()

    with zipfile.ZipFile(args.base) as zb, zipfile.ZipFile(args.ours) as zo, zipfile.ZipFile(args.upstream) as zn:
        present = [t for t in TABLES if t in zb.namelist() and t in zo.namelist() and t in zn.namelist()]
        for table in present:
            data, stats = merge(table, zb.read(table), zo.read(table), zn.read(table))
            dest = args.out / table
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            print(f"  {table}: {stats}")
            if table == RECIPES:
                (args.out / RECIPE_INDEX).write_bytes(build_sublimation_index(data))
                print(f"  {RECIPE_INDEX}: rebuilt from the merged recipes")
        skipped = [t for t in TABLES if t not in present]
        if skipped:
            print("  not in all three packs (left as is): " + ", ".join(skipped))


if __name__ == "__main__":
    main()
