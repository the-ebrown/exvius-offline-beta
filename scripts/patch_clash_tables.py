#!/usr/bin/env python3
"""Give every Clash of Wills boss its own ranking rewards and gambits, and repair the emblem names.

The offline server numbers the bosses in its own order: areas 7100-7102, then 9500-9529, then 7103 and 7104. The
game's tables number them in release order (7100-7104, then 9500-9529), so 32 of the 35 bosses showed the ranking
rewards and got the gambits of another boss. Saves already hold the server's numbers, so this renumbers the rows of the
two tables to the server's order instead; no app or save change is needed. It stops if a table does not look as expected,
for example because a newer release fixed the order.

Emblem names in the emblem table have "?" where a space belongs (the Rewards page reads that table).

  python3 scripts/patch_clash_tables.py --files DIR --out PACK_DIR
DIR is a copy of the app's files folder with UNPATCHED tables (from the game's own data packs).
"""
import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = "exvius/data/static/mst_decoded/"
GAMBITS = ("*_a46f3a95.dat", "F_TFA_GAMBIT_EVENT_MST.ndjson")
RANKING = ("*_RU2MH9o5.dat", "F_SUMALLY_REWARD_MST.ndjson")
EMBLEMS = ("*_SuM2XA05.dat", "F_EMBLEM_ITEM_MST.ndjson")
EVENT, RANKING_ID, RANGE_FROM, REWARD = "pvS5A4kE", "L84eYzxv", "ip94Nqb7", "dX6cor8j"
EVENT_BASE, RANKING_BASE = 7100000, 710001
EMBLEM_ID, NAME, EXPLAIN = "0w6XzofV", "G4L0YIB2", "T7aEx3Mj"
CLASH_EMBLEMS = range(90045, 90190)


def server_position(area: int) -> int:
    """The boss's place in the server's own order (libgame.so, where it creates a season)."""
    if 7100 <= area <= 7102:
        return area - 7100
    if 9500 <= area <= 9529:
        return area - 9497
    if area in (7103, 7104):
        return area - 7070
    raise SystemExit(f"Unknown Clash area {area}")


def rewrite(files: Path, out: Path, names: tuple, change) -> int:
    """Apply change(row) to both copies of a table (client and server). Other lines stay byte for byte."""
    client = list((files / "mst").glob(names[0]))
    assert len(client) == 1, f"{names[0]}: {client}"
    results = []
    for src, dest in ((client[0], f"native/mst/{client[0].name}"),
                      (files / STATIC / names[1], f"static/mst_decoded/{names[1]}")):
        lines, changed = src.read_text(encoding="utf-8").split("\n"), 0
        for i, line in enumerate(lines):
            if not line.strip():
                continue
            row = json.loads(line)
            new = change(dict(row))
            if new != row:
                lines[i] = json.dumps(new, ensure_ascii=False, separators=(",", ":"))
                changed += 1
        path = out / dest
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines), encoding="utf-8")
        results.append((changed, [json.loads(x) for x in lines if x.strip()]))
    assert results[0] == results[1], f"{names}: the client's and the server's table differ"
    return results[0][0]


def rows(files: Path, name: str) -> list[dict]:
    return [json.loads(x) for x in (files / STATIC / name).read_text(encoding="utf-8").split("\n") if x.strip()]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    bosses = json.loads((ROOT / "mods/clash/bosses.json").read_text(encoding="utf-8"))
    seasons = json.loads((ROOT / "mods/clash/season_rewards.json").read_text(encoding="utf-8"))
    place = {b["num"] - 1: server_position(int(b["area"])) for b in bosses}
    assert sorted(place) == sorted(place.values()) == list(range(35))

    # The tables must still be in release order: each list's top emblem belongs to the boss with that number.
    top = {r[RANKING_ID]: r[REWARD] for r in rows(args.files, RANKING[1]) if r[RANGE_FROM] == "1"}
    for b in bosses:
        emblem = next(x["emblem"] for x in seasons[b["dungeon"]]["ranks"][0]["rewards"] if "emblem" in x)
        have = top[str(RANKING_BASE + b["num"] - 1)]
        # List 11 (Shenmon) shows its neighbour's emblem in the original table
        if f"26:{emblem}:" not in have and b["num"] != 11:
            raise SystemExit(f"Ranking list {b['num']} is not {b['boss']}'s ({have[:40]}): table order changed")
    assert {r[EVENT] for r in rows(args.files, GAMBITS[1])} == {str(EVENT_BASE + n) for n in range(35)}

    def move(key: str, base: int):
        ids = {str(base + n): str(base + p) for n, p in place.items()}
        return lambda row: {**row, key: ids.get(row[key], row[key])}

    def ranking(row: dict) -> dict:
        # List 11 (Shenmon) is a copy of list 10 (Dream Wraith): give it Shenmon's own Gold, Silver and Bronze
        if row[RANKING_ID] == str(RANKING_BASE + 10):
            row[REWARD] = re.sub(r"\b26:(9008[345]):", lambda m: f"26:{int(m[1]) + 4}:", row[REWARD])
        return move(RANKING_ID, RANKING_BASE)(row)

    def emblem(row: dict) -> dict:
        if int(row[EMBLEM_ID]) in CLASH_EMBLEMS:
            for key in (NAME, EXPLAIN):
                row[key] = re.sub(r"\s*\?\s*", " ", row[key])
        return row

    print("gambit rows moved:", rewrite(args.files, args.out, GAMBITS, move(EVENT, EVENT_BASE)))
    print("ranking rows moved:", rewrite(args.files, args.out, RANKING, ranking))
    print("emblem names repaired:", rewrite(args.files, args.out, EMBLEMS, emblem))


if __name__ == "__main__":
    main()
