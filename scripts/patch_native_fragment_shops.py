#!/usr/bin/env python3
"""Memory Fragment shops open while you hold their fragments: patch inside libgame.so (game client).

The data pack lists the thirteen World of Visions shops on Shop > Exchanges (scripts/patch_fragment_shops.py). When the
game builds that list it already leaves out a shop that has no schedule; this patch also leaves out a shop whose
currency is a Memory Fragment the player holds none of. Other shops are not affected.

No fixed addresses: the place is found through exported symbols and exact instructions, and the build stops if anything
differs. Called by scripts/build_release.py. Standalone:
  python3 scripts/patch_native_fragment_shops.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (Asm, b, check_words, cmp_imm, ldr_x, mov_reg, movz, program_headers, server_segment)
from patch_native_multitouch import Game

ITEM_TYPE, ITEM_ID = 0xA0, 0xA4                 # VariableStoreScheduleInfo: the shop's currency
ITEM = 20                                       # reward type of ordinary items
FIRST, LAST = 235039900, 235059800              # Memory Fragments, from The Fleeting Fate of the Jumi to Rosfield
CURRENT = "_ZN29VariableStoreScheduleInfoList19getCurrentStoreInfoEil"
SET_ITEM = "_ZN25VariableStoreScheduleInfo19setExchangeItemInfoEPKc"
LIST = "_ZN16UserItemInfoList6sharedEv"
COUNT = "_ZN22UserItemInfoListCommonI12UserItemInfoE10getItemNumEi"
SCENE = ("_ZN24sgShopSummonCoinTopScene11initConnectEv", "_ZN24sgShopSummonCoinTopScene10initLayoutEv")


def stop(why: str):
    sys.exit(f"Fragment shops patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the Exchanges screen.")


def ldr_w(rt, rn, off): return 0xB9400000 | off // 4 << 10 | rn << 5 | rt
def str_w(rt, rn, off): return 0xB9000000 | off // 4 << 10 | rn << 5 | rt
def movk16(rd, imm): return 0x72A00000 | imm << 5 | rd
def cmp_w(rn, rm): return 0x6B00001F | rm << 16 | rn << 5


def find(data: bytes) -> dict:
    game = Game(data)
    start, _ = game.symbol(SCENE[0])
    end, _ = game.symbol(SCENE[1])              # the list builder has no symbol of its own; it sits between these two
    words = struct.unpack_from(f"<{(end - start) // 4}I", data, game.offset(start))
    # mov w1, w26 ; bl getCurrentStoreInfo ; cbz x0, next ; ldr x27, [x19, #0x5d8] ; ldr x28, [x19, #0x5e0] ; mov x25, x0
    hits = [i for i in range(len(words) - 6) if words[i] == 0x2A1A03E1 and words[i + 1] >> 26 == 0x25
            and words[i + 2] & 0xFF00001F == 0xB4000000
            and words[i + 3:i + 6] == (ldr_x(27, 19, 0x5D8), ldr_x(28, 19, 0x5E0), mov_reg(25, 0))]
    if len(hits) != 1:
        stop(f"expected 1 place that skips unscheduled shops, found {len(hits)}")
    from patch_native_clash import plt_stub
    i = hits[0]
    call = start + 4 * (i + 1)
    imm = words[i + 1] & 0x3FFFFFF
    if call + 4 * (imm - (1 << 26) if imm >> 25 else imm) != plt_stub(data, CURRENT):
        stop("the shop list no longer asks for the shop's schedule")
    game.expect(SET_ITEM, str_w(9, 19, ITEM_TYPE), str_w(8, 19, ITEM_ID))
    at = call + 4
    skip = (words[i + 2] >> 5) & 0x7FFFF
    return {"at": at, "resume": at + 4, "next": at + 4 * (skip - (1 << 19) if skip >> 18 else skip),
            "list": game.symbol(LIST)[0], "count": game.symbol(COUNT)[0], "offset": game.offset}


def build_code(base: int, f: dict) -> list:
    a = Asm(base)
    a.branch("cbz", "skip", 0)
    a.emit(ldr_w(8, 0, ITEM_TYPE), cmp_imm(8, ITEM)); a.branch("b.cond", "keep", "ne")
    a.emit(ldr_w(8, 0, ITEM_ID))
    for limit, outside in ((FIRST, "lt"), (LAST, "gt")):
        a.emit(movz(9, limit & 0xFFFF), movk16(9, limit >> 16), cmp_w(8, 9)); a.branch("b.cond", "keep", outside)
    a.emit(mov_reg(25, 0))                      # x25 is about to be overwritten with x0 anyway
    a.call(f["list"])
    a.emit(ldr_w(1, 25, ITEM_ID))
    a.call(f["count"])
    a.emit(cmp_w(0, 31), mov_reg(0, 25)); a.branch("b.cond", "keep", "gt")
    a.label("skip")
    a.tail(f["next"])
    a.label("keep")
    a.tail(f["resume"])
    return a.finish()[0]


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    seg = server_segment(bytes(data))
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words = build_code(cave_va, f)
    end = cave + 4 * len(words)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")
    jump = b(f["at"], cave_va)
    listing = check_words([jump], f["at"]) + check_words(words, cave_va)
    if verbose:
        print("\n".join("    " + line for line in listing))
    if check_only:
        print(f"  Would patch the Memory Fragment shops: site {f['at']:#x}, new code at {cave_va:#x}")
        return
    struct.pack_into("<I", data, f["offset"](f["at"]), jump)
    struct.pack_into(f"<{len(words)}I", data, cave, *words)
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: Memory Fragment shops open while you hold their fragments (site {f['at']:#x})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patch would go")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
