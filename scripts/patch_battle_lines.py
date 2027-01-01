#!/usr/bin/env python3
"""Fill in the battle dialogue that shows empty boxes ("TELLER_...@0", "MESSAGE_...@0"). Data only.

Global never got the English text of about 600 battle scenes: their message boxes have no name and no text. The lines are
in mods/battle_lines/lines.json: "lines" is a list of [speaker, text], "scenes" names a scene (number, skip flag,
condition, its parameter, commands) and which line belongs in which box. One scene number can have several scenes, so
all of these must match. Only empty boxes are filled; if Elvlin adds a text himself, his stays.

About 300 lines are Global's own: the same event exists under a newer number, or the same line in another scene. The
others are our translations of the Japanese lines.

  python3 scripts/patch_battle_lines.py --base DIR [DIR ...] --out PACK_DIR
The first DIR that has a table counts. Run it after patch_fragment_repeat.py, which changes the same two files.
"""
import argparse
import json
import re
import sys
from pathlib import Path

LINES = Path(__file__).resolve().parent.parent / "mods" / "battle_lines" / "lines.json"
TABLES = ("native/localized_texts/en/Ver*_dhR7sSxt.dat", "static/text_decoded/F_TEXT_BATTLE_SCRIPT.ndjson")
KEY = ("P_BATTLE_SCRIPT_INFO", "P_SKIP_FLG", "P_COND", "P_COND_PARAM", "P_COMMAND")
TEXT = "P_COMMAND_PARAM_LOCAL"
MESSAGE = "1"                                                   # the command that opens a message box
EMPTY = re.compile(r'\s*(\d*)\s*,\s*(?:"")?\s*,?\s*(?:"")?\s*(,\d+)?\s*')


def quoted(text: str) -> str:
    if set(text) & set("|^\r\n"):
        sys.exit(f"The game splits texts at | and ^: {text}")
    return '"' + text.replace('"', '""') + '"'


def fill(cell: str, commands: list, boxes: dict, lines: list) -> tuple[str, int]:
    """The cell holds the scene twice (one per language, split by ^), each with one part per command."""
    halves, count = [], 0
    for half in cell.split("^"):
        parts = half.split("|")
        if len(parts) != len(commands):
            sys.exit(f"{len(commands)} commands but {len(parts)} texts: {cell[:120]}")
        for box, line in boxes.items():
            if commands[int(box)] != MESSAGE:
                sys.exit(f"Command {box} is no message: {cell[:120]}")
            empty = EMPTY.fullmatch(parts[int(box)])
            if empty:
                name, text = lines[line]
                parts[int(box)] = f"{empty[1] or 0},{quoted(name) if name else ' '},{quoted(text)}{empty[2] or ''}"
                count += 1
        halves.append("|".join(parts))
    return "^".join(halves), count


def pack(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def unwrap(raw: bytes) -> tuple[dict, bool]:
    """A row of the table. The server's copy has it cut at ^: the first part is "key", the others are in "v"."""
    row = json.loads(raw) if raw.strip() else {}
    if set(row) == {"key", "v"}:
        whole = "^".join([row["key"], *row["v"]])
        return (json.loads(whole) if whole.endswith("}") else {}), True         # Elvlin's own rows end early: not ours
    return row, False


def wrap(row: dict, wrapped: bool) -> bytes:
    text = pack(row)
    if wrapped:
        first, *others = text.split("^")
        text = pack({"key": first, "v": others})
    return text.encode() + b"\r"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    data = json.loads(LINES.read_text(encoding="utf-8"))
    scenes = {tuple(s[:5]): s[5] for s in data["scenes"]}
    for pattern in TABLES:
        source = next((hits[0] for base in args.base if (hits := sorted(base.glob(pattern)))), None)
        if not source:
            sys.exit(f"{pattern} not found")
        rows, seen, filled, left = [], set(), 0, 0
        for raw in source.read_bytes().split(b"\n"):
            row, wrapped = unwrap(raw)
            key = tuple(row.get(k) for k in KEY)
            if key in scenes:
                seen.add(key)
                if wrap(row, wrapped) != raw:
                    sys.exit(f"{source.name}: scene {key[0]} is written in an unknown way")
                row[TEXT], count = fill(row[TEXT], key[4].split(":"), scenes[key], data["lines"])
                if count:
                    raw = wrap(row, wrapped)
                    filled += count
            for half in row.get(TEXT, "").split("^")[:1]:
                left += sum(c == MESSAGE and bool(EMPTY.fullmatch(p))
                            for c, p in zip(row.get("P_COMMAND", "").split(":"), half.split("|")))
            rows.append(raw)
        if not filled:
            sys.exit(f"{source.name}: no empty box to fill: already done, or a new release differs")
        path = args.out / Path(pattern).parent / source.name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\n".join(rows))
        print(f"  {source.name}: {filled // 2} boxes in {len(seen)} of {len(scenes)} scenes filled; {left} still empty")
        for key in scenes.keys() - seen:
            print(f"    not in the table (changed upstream?): {key[0]}")


if __name__ == "__main__":
    main()
