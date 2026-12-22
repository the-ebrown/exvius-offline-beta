#!/usr/bin/env python3
"""Colosseum payout patch inside libgame.so (Elvlin's offline server).

Raises the normal Colosseum battle win payout from 100 pts to 250 pts (default),
so each 1,000-point stage takes 4 normal wins + 1 boss fight = 5 orbs total
instead of 11 orbs. Existing clamping to the round's target points (1,000) is
preserved.

Patches the two identical ARM64 sites in the offline server (Colosseum state
preview + battle-start settlement):
    mov  w11, #0x64            ; 100 -> points (default 250 = 0xfa)
    subs x10, x9, x8           ; remaining = round_target - current_points
    cmp  x10, #0x64            ; 100 -> points (default 250 = 0xfa)
    csel x10, x10, x11, lt     ; min(remaining, points)

Standalone check:
    python3 scripts/patch_native_colosseum.py path/to/libgame.so --check
"""

from __future__ import annotations

import argparse
import struct
import sys
from pathlib import Path

DEFAULT_POINTS = 250

# mov w11, #0x64 ; subs x10, x9, x8 ; cmp x10, #0x64 ; csel x10, x10, x11, lt
PATTERN = bytes.fromhex("8b0c8052" "2a0108eb" "5f9101f1" "4ab18b9a")
EXPECTED_HITS = 2


def build_replacement(points: int) -> bytes:
    if not (1 <= points <= 4095):
        sys.exit(f"Colosseum patch: --points must be between 1 and 4095 (got {points}).")
    w_mov = 0x52800000 | (points << 5) | 11         # mov w11, #points
    w_cmp = 0xF100001F | (points << 10) | (10 << 5)  # cmp x10, #points
    return (
        struct.pack("<I", w_mov)
        + PATTERN[4:8]
        + struct.pack("<I", w_cmp)
        + PATTERN[12:16]
    )


def apply(lib: Path, points: int = DEFAULT_POINTS, check_only: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    hits: list[int] = []
    pos = 0
    while True:
        idx = data.find(PATTERN, pos)
        if idx < 0:
            break
        hits.append(idx)
        pos = idx + 4

    if len(hits) != EXPECTED_HITS:
        sys.exit(
            f"Colosseum patch: expected {EXPECTED_HITS} matches, found {len(hits)}. "
            "Either libgame.so is already patched (use a fresh decode) or upstream changed Colosseum."
        )

    replacement = build_replacement(points)
    sites = ", ".join(f"{h:#x}" for h in hits)
    if check_only:
        print(f"  Would patch Colosseum win payout (100 -> {points} pts): {len(hits)} sites ({sites})")
        return

    for h in hits:
        data[h:h + len(replacement)] = replacement
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: Colosseum win payout (100 -> {points} pts, {len(hits)} sites: {sites})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--points", type=int, default=DEFAULT_POINTS, help=f"points per normal win (default: {DEFAULT_POINTS})")
    ap.add_argument("--check", action="store_true", help="only report where the patch would apply")
    args = ap.parse_args()
    apply(args.lib, points=args.points, check_only=args.check)


if __name__ == "__main__":
    main()
