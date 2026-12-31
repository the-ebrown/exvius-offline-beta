#!/usr/bin/env python3
"""World of Visions battles pay the unit bonuses of every event: patch inside libgame.so (offline server).

After a World of Visions battle the server adds the bonus of the party's units only for two events, To Liberate God and
Rosfield: it compares the number of the event's reward list with "65053" and "65058". The party screen shows the bonus
of any event (scripts/patch_event_bonuses.py), so without this patch it was shown but never paid. With it the server
always looks. An event without bonuses gets none, as in all other battles.

No fixed addresses: the place is found by its exact instructions, and the build stops if anything differs. Called by
scripts/build_release.py. Standalone:
  python3 scripts/patch_native_event_bonus.py path/to/libgame.so [--check]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import server_segment

LENGTH = 0xF100153F                             # cmp x9, #5: the number has five characters
START, REST = 0x5286A6C9, 0x72A6A609            # w9 = "65", then "05"
THREE, EIGHT = 0x5280066C, 0x52800709           # w12 = "3", w9 = "8"


def stop(why: str):
    sys.exit(f"Event bonus patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the World of Visions bonuses.")


def target(words: tuple, i: int) -> int:
    """Where the conditional branch at i goes."""
    imm = words[i] >> 5 & 0x7FFFF
    return i + imm - ((imm & 0x40000) << 1)


def apply(lib: Path, check_only: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    seg = server_segment(bytes(data))
    words = struct.unpack_from(f"<{seg['filesz'] // 4}I", data, seg["offset"])
    sites = [i for i, w in enumerate(words) if w == LENGTH and words[i + 1] & 0xFF00001F == 0x54000001
             and START in words[i + 2:i + 8] and REST in words[i + 2:i + 10]
             and THREE in words[i + 2:i + 12] and EIGHT in words[i + 10:i + 22]]
    if len(sites) != 1:
        stop(f"the check for the two events was found {len(sites)} times")
    i = sites[0]
    skip = target(words, i + 1)
    ends = [j for j in range(i + 10, i + 26) if words[j] & 0xFF00001F == 0x54000001 and target(words, j) == skip]
    if len(ends) != 1:
        stop("the check for the two events ends differently")
    pay = ends[0] + 1                           # sets up and calls the bonus code
    matches = [j for j in range(i + 2, pay) if words[j] & 0xFF00001F == 0x54000000 and target(words, j) == pay]
    if len(matches) != 1 or not any(w >> 26 == 0x25 for w in words[pay:pay + 6]):
        stop("the bonus code is called differently")
    if check_only:
        print("  Would patch the World of Visions bonuses: 1 instruction")
        return
    struct.pack_into("<I", data, seg["offset"] + 4 * i, 0x14000000 | (pay - i))
    lib.write_bytes(bytes(data))
    print("  Patched libgame.so: World of Visions battles pay every event's unit bonuses (1 instruction)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report whether the patch would apply")
    args = ap.parse_args()
    apply(args.lib, args.check)


if __name__ == "__main__":
    main()
