#!/usr/bin/env python3
"""Give the monsters without an English name one (data only). Without it the name in battle is blank.

Upstream has about 1,750 such monsters in battles. In this order, a name comes from:
1. "by_id" in mods/monster_names/names.json;
2. another monster with the same Japanese name that has an English one (the most used, first within its own family);
3. "by_japanese_name": our own translations, in the style of the game's names;
4. "by_number": the family (the id without its last three digits), for monsters without any Japanese name either.
What is left stays blank and is counted. A monster name that upstream has is never changed.

It also corrects titles and challenges of the series bosses, from mods/monster_names/texts.json.

  python3 scripts/patch_monster_names.py --base DIR [DIR ...] --game-assets game-assets.apk [--overlay custom-rules.apk] --out PACK_DIR
Each DIR is laid out like a pack; the first that has a file wins. mst_text.bin must be the one the other scripts made
last, so this runs after them. scripts/new_release.py does it.
"""
import argparse
import collections
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_ability_awakenings import fnv1a64, patch_mst_text_bin  # noqa: E402
from patch_event_bonuses import EN, TEXT, Files, dump  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "mods/monster_names/names.json"
DECODED = {"4bQbA2FH": "F_TEXT_CHALLENGE_NAME", "AyVqkz2B": "F_TEXT_DUNGEON_NAME", "pa6vblsG": "F_TEXT_MISSION",
           "hge62ssc": "F_TEXT_SPCHALLENGE"}
RULES, KEY, TABLE = "assets/rules/content/battle/", "MST_MONSTER_NAME_", "0xkPiwVI"


def table(archives: list, name: str) -> list:
    """Rows of a battle table; the first archive that has it wins."""
    for z in archives:
        if RULES + name in z.namelist():
            return [x.split("\t") for x in z.read(RULES + name).decode("utf-8-sig").splitlines()[1:] if x]
    sys.exit(f"No archive has {name}")


def text_index(raw: bytes, name: str) -> int:
    """The number of a text file in mst_text.bin."""
    count = int.from_bytes(raw[24:28], "little")
    for i in range(count):
        if raw[80 + 64 * i:80 + 64 * i + 48].split(b"\0")[0] == name.encode():
            return i
    sys.exit(f"mst_text.bin does not list {name}")


def change_texts(raw: bytes, new: dict) -> bytes:
    """Give keys that mst_text.bin already has another text. The old text stays in the file, unused."""
    out = bytearray(raw)
    entries, bucket_at, strings = struct.unpack_from("<QQQ", raw, 48)       # after magic, version, size, counts, file list
    mask = (strings - bucket_at) // 4 - 1
    for key, text in new.items():
        want, spot = fnv1a64(key.encode()), fnv1a64(key.encode()) & mask
        while (number := struct.unpack_from("<I", raw, bucket_at + 4 * spot)[0]) != 0xFFFFFFFF:
            at = entries + 32 * number
            found, key_at, key_len = struct.unpack_from("<QII", raw, at)
            if found == want and raw[strings + key_at:strings + key_at + key_len] == key.encode():
                break
            spot = spot + 1 & mask
        else:
            sys.exit(f"mst_text.bin has no {key}")
        struct.pack_into("<II", out, at + 16, len(out) - strings, len(text.encode()))
        out += text.encode() + b"\0"
    struct.pack_into("<Q", out, 16, len(out))
    struct.pack_into("<Q", out, 72, len(out) - strings)
    return bytes(out)


def correct(f: Files, raw: bytes) -> bytes:
    """Put the corrected titles in their tables, and in mst_text.bin."""
    changed, added, sizes = {}, [], {}
    for table_name, texts in json.loads(DATA.with_name("texts.json").read_text()).items():
        path, decoded = f.find(f"{EN}Ver*_{table_name}.dat"), f.find(f"{TEXT}{DECODED[table_name]}.ndjson")
        lines = [x for x in path.read_bytes().decode().split("\n") if x]
        have = {x.split("^")[0] for x in lines}
        lines = [f"{k}^{texts[k]}^{texts[k]}" if (k := x.split("^")[0]) in texts else x for x in lines]
        more = [k for k in texts if k not in have]
        data = "".join(x + "\n" for x in [*lines, *(f"{k}^{texts[k]}^{texts[k]}" for k in more)]).encode()
        f.write(path, data)
        rows = [x for x in decoded.read_text().splitlines() if x and json.loads(x)["key"] not in texts]
        f.write(decoded, "".join(x + "\n" for x in [*rows, *(dump({"key": k, "v": [v, v]}) for k, v in texts.items())]).encode())
        number = text_index(raw, path.name)
        sizes[number] = len(data)
        changed |= {k: v for k, v in texts.items() if k in have}
        added += [(number, k, texts[k]) for k in more]
    print(f"Corrected {len(changed)} titles and challenges, added {len(added)}")
    return patch_mst_text_bin(change_texts(raw, changed), added, sizes)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, nargs="+", required=True)
    ap.add_argument("--game-assets", type=Path, required=True)
    ap.add_argument("--overlay", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    f, ours = Files(args.base, args.out), json.loads(DATA.read_text())
    archives = [zipfile.ZipFile(p) for p in (args.overlay, args.game_assets) if p]
    japanese = {r[0]: r[1] for r in table(archives, "F_MONSTER_MST.tsv")}
    fighting = {r[1] for r in table(archives, "F_BATTLE_GROUP_MST.tsv")}

    path = f.find(f"{EN}Ver*_{TABLE}.dat")
    lines = path.read_bytes().decode().split("\n")
    names = {}
    for line in lines:
        key, _, value = line.partition("^")
        if key.startswith(KEY):
            names[key[len(KEY):]] = value.split("^")[0].strip() or names.get(key[len(KEY):], "")
    twins, family = collections.defaultdict(collections.Counter), collections.defaultdict(set)
    for k, name in names.items():
        if name:
            twins[japanese.get(k)][name] += 1
            family[k[:-3]].add(name)
    twins.pop(None, None)
    twins.pop("", None)

    new, sources, blank = {}, collections.Counter(), []
    for k in sorted(fighting):
        if names.get(k):
            continue
        j = japanese.get(k)
        if k in ours["by_id"]:
            new[k], source = ours["by_id"][k], "by id"
        elif j and j in twins:
            near = {n: c for n, c in twins[j].items() if n in family[k[:-3]]} or twins[j]
            best = max(near, key=lambda n: twins[j][n])
            new[k], source = best, "same Japanese name"
        elif j and j in ours["by_japanese_name"]:
            new[k], source = ours["by_japanese_name"][j], "translated"
        elif not j and k[:-3] in ours["by_number"]:
            new[k], source = ours["by_number"][k[:-3]], "family"
        else:
            blank.append((k, j))
            continue
        sources[source] += 1
    if not new:
        sys.exit("Nothing to do: every monster has a name")
    if bad := [n for n in new.values() if "^" in n or not re.fullmatch(r"[ -~À-ÿ]+", n)]:
        sys.exit(f"Not a usable name: {bad[:5]}")

    lines = [x for x in lines if not (x.startswith(KEY) and x.split("^")[0][len(KEY):] in new)]
    while lines and not lines[-1]:
        lines.pop()
    raw = "".join(x + "\n" for x in [*lines, *(f"{KEY}{k}^{n}^{n}" for k, n in new.items())]).encode()
    f.write(path, raw)

    decoded = f.find(TEXT + "F_TEXT_MONSTER_NAME.ndjson")
    keep = [x for x in decoded.read_text().splitlines() if x and json.loads(x)["key"][len(KEY):] not in new]
    f.write(decoded, "".join(x + "\n" for x in [*keep, *(dump({"key": KEY + k, "v": [n, n]}) for k, n in new.items())]).encode())

    index = f.find(EN + "mst_text.bin")
    old = index.read_bytes()
    if taken := [k for k in new if f"{KEY}{k}\0".encode() in old]:
        sys.exit(f"mst_text.bin already has a name for {taken[:5]}")
    number = text_index(old, path.name)
    named = patch_mst_text_bin(old, [(number, KEY + k, n) for k, n in new.items()], {number: len(raw)})
    f.write(index, correct(f, named))
    print(f"Named {len(new)} monsters ({', '.join(f'{n} {s}' for s, n in sources.items())}); {len(blank)} stay blank")
    for k, j in blank:
        if j:
            print(f"  no name for {k}: {j}")


if __name__ == "__main__":
    main()
