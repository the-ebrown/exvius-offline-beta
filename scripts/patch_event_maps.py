#!/usr/bin/env python3
"""Fix three event screens whose map cannot be shown.

Usage: python3 scripts/patch_event_maps.py --files DIR --out PACK_DIR

DIR holds the current game files (mst/, common_lang/, en/), as on the tablet.
Only changed files are written, under PACK_DIR/native/.

1. Cast from Paradise (area 9944) names map975_1.jpg, which the English map
   archive lacks. The original run of the event (area 973) has the same battle
   layout and uses map973_1.jpg, which is there.
2. Dark Visions 38 and 46 (JP): the parade2/parade3 archives hold plain images
   but are marked as encrypted (UserString CRI_CFATTR:...), so the game would
   scramble them. The mark is set to <NULL>. See Elvlin/exvius-offline#335.
"""
import argparse
import json
import struct
from pathlib import Path

AREA_TABLE = "mst/Ver*_Fvix6V0n.dat"
AREA_ID, AREA_MAP = "uv60hgDW", "7DTnc2Lt"
ARCHIVES = [
    "common_lang/sd/area/Ver*_area_parade2_K4shv2U7.cpk",
    "common_lang/sd/area/Ver*_area_parade3_K4shv2U7.cpk",
    "en/sd/area/area_parade2_K4shv2U7.cpk",
    "en/sd/area/area_parade3_K4shv2U7.cpk",
]


def fix_area_map(raw: bytes) -> bytes:
    lines = raw.split(b"\n")
    done = 0
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        row = json.loads(line)
        if row[AREA_ID] == "9944" and row[AREA_MAP] == "map975_1.jpg":
            lines[i] = line.replace(b'"map975_1.jpg"', b'"map973_1.jpg"')
            done += 1
    if done > 1:
        raise ValueError("more than one row for area 9944")
    return b"\n".join(lines)


def clear_mark(raw: bytes) -> bytes:
    """Point the constant UserString column of a plain TOC at '<NULL>'."""
    toc = raw.index(b"TOC ", 0x800) + 16
    if raw[toc:toc + 4] != b"@UTF":
        raise ValueError("file list is scrambled; not the archive this fix is for")
    base = toc + 8
    strings = base + struct.unpack_from(">I", raw, toc + 12)[0]
    data = base + struct.unpack_from(">I", raw, toc + 16)[0]
    columns = struct.unpack_from(">H", raw, toc + 24)[0]
    size = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 8, 7: 8, 8: 4, 9: 8, 10: 4, 11: 8}

    def text(offset):
        start = strings + offset
        return raw[start:raw.index(b"\0", start)]

    null = raw.index(b"<NULL>\0", strings, data) - strings
    pos = toc + 32
    for _ in range(columns):
        flags = raw[pos]
        name = text(struct.unpack_from(">I", raw, pos + 1)[0])
        pos += 5
        if flags & 0xF0 == 0x30:
            if name == b"UserString" and flags & 15 == 10:
                if text(struct.unpack_from(">I", raw, pos)[0]).startswith(b"CRI_CFATTR:"):
                    return raw[:pos] + struct.pack(">I", null) + raw[pos + 4:]
                return raw
            pos += size[flags & 15]
    raise ValueError("no constant UserString column")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--files", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    for pattern, fix in [(AREA_TABLE, fix_area_map)] + [(a, clear_mark) for a in ARCHIVES]:
        found = sorted(args.files.glob(pattern))
        if len(found) != 1:
            raise SystemExit(f"{pattern}: found {len(found)} files, need the newest one")
        path = found[0].relative_to(args.files).as_posix()
        old = found[0].read_bytes()
        new = fix(old)
        if len(new) != len(old):
            raise ValueError(f"{path}: length changed")
        if new == old:
            print(f"already fine: {path}")
            continue
        dest = args.out / "native" / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(new)
        print(f"fixed: {path} ({sum(a != b for a, b in zip(old, new))} bytes changed)")


if __name__ == "__main__":
    main()
