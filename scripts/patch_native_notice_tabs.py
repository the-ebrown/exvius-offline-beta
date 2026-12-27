#!/usr/bin/env python3
"""Notices tabs: patch inside libgame.so (Elvlin's offline server).

Each post in changelog.json has a "tab". The server only knows "important" (tab 4); anything else goes to Change Log
(tab 0), so Events (1), Summons (2) and Campaigns (3) always stay empty although the game can show them.

The server already checks for a 9-letter tab name. This replaces the comparison inside that check: a 9-letter name
ending in "t" (important) is still tab 4, and one ending in a digit 0-4 is that tab. scripts/build_notices.py writes
the names (TABS). Without this patch such posts show in Change Log.

The spot is found by its instructions, and the build stops if it is not found exactly once.

  python3 scripts/patch_native_notice_tabs.py path/to/libgame.so [--check]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import check_words, nop

BEFORE = [0xF85783A9,  # ldur x9, [x29, #-0x88]      tab name, when stored outside the string object
          0x7200011F,  # tst w8, #1
          0xD28DAD2B, 0xF2ADEE0B, 0x9A890329, 0xF2CE8E4B,  # x11 = "importan"; x9 = tab name
          0xF940012A, 0x39402129, 0xF2EDCC2B, 0xEB0B015F,  # compare the first 8 letters
          0x52800E8A, 0x7A4A0120,  # and the 9th with "t"
          0x1A9F17E9,  # cset w9, eq
          0x531E7538]  # lsl w24, w9, #2             tab = 4 or 0
AFTER = [0xF85783A9, 0x7200011F, 0x9A890329,         # x9 = tab name, as before
         0x39402129,                                 # ldrb w9, [x9, #8]     9th letter
         0x5280008A,                                 # mov w10, #4
         0x7100001F | ord("t") << 10 | 9 << 5,       # cmp w9, #'t'
         0x1A800000 | 24 << 16 | 10 << 5 | 24,       # csel w24, w10, w24, eq   (w24 starts at 0)
         0x51000000 | ord("0") << 10 | 9 << 5 | 9,   # sub w9, w9, #'0'
         0x7100001F | 4 << 10 | 9 << 5,              # cmp w9, #4
         0x1A800000 | 24 << 16 | 9 << 12 | 9 << 5 | 24]  # csel w24, w9, w24, ls
AFTER += [nop()] * (len(BEFORE) - len(AFTER))


def apply(lib: Path, check_only: bool = False) -> None:
    data = lib.read_bytes()
    old, new = (struct.pack(f"<{len(w)}I", *w) for w in (BEFORE, AFTER))
    if (found := data.count(old)) != 1:
        sys.exit(f"Notices tabs patch: expected 1 match, found {found}. Either this library is already patched (use a "
                 "fresh decode) or upstream changed the notices code.")
    check_words(AFTER, 0)
    where = data.find(old)
    if check_only:
        print(f"  Would patch the Notices tabs at file offset {where:#x}")
        return
    lib.write_bytes(data.replace(old, new))
    print(f"  Patched libgame.so: posts can use every Notices tab (file offset {where:#x})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patch would go")
    args = ap.parse_args()
    apply(args.lib, args.check)


if __name__ == "__main__":
    main()
