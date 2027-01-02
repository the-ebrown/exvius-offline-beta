#!/usr/bin/env python3
"""Pages that move their own parts keep them moved. A fix for Elvlin's v0.2.14 and later, inside libgame.so.

LayoutCacheList::getObject fits every place to the screen since v0.2.14. It keeps the place from the first look and
writes the fitted one again at every later look, over anything a page changed in between. So folders on the Vortex
(Clash of Wills, Dark Visions) showed their list 76 too high under its own edge with the NEW marks off,
and our House Rules button was too high. (Pages that look squeezed are something else: patch_hidden_bars.)
This also remembers what was written last, in 16 more bytes at the end of each kept entry. A place that is neither the
original nor that was changed by the page, and stays as it is.

Second fix, an older mistake of his: a folder loads the parts of its banners with the start of the list added, and the
game adds that again when it draws a row. So the NEW mark was 203 too low, at the bottom of the banner. The original
game gives an empty name there instead of "gate_banner_offset"; now the folder does too.

If a later release fixes this himself, the build stops here: then remove this patch.
Called by scripts/build_release.py. Standalone, on a fresh decode:
  python3 scripts/patch_native_layout_lookup.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import bl, check_words, program_headers, ret, server_segment
from patch_native_clash_layout import Code, jump

LOOKUP = "_ZN15LayoutCacheList9getObjectERKNSt6__ndk112basic_stringIcNS0_11char_traitsIcEENS0_9allocatorIcEEEEb"
PLACE, ENTRY, FIRST, LAST = 9, 20, 0x48, 0x90          # x9 = the place, x20 = its entry: first look, and our 16 bytes
NOP, SIZE, BIGGER = 0xD503201F, 0x52801200, 0x52801400  # mov w0, #0x90 -> #0xa0
ADDED = (0xAA0003F4, 0xFFF8001F, 0x36000001)            # mov x20, x0 ; tbz w1, #0: after adding an entry


def pair_s(load: bool, a: int, b: int, base: int, at: int) -> int:
    return (0x2D400000 if load else 0x2D000000) | at // 4 << 15 | b << 10 | base << 5 | a


def pair_d(a: int, b: int, base: int, at: int) -> int:
    return 0x6D400000 | at // 8 << 15 | b << 10 | base << 5 | a


# How he writes the fitted place: stp s1, s0 ; str s2 ; ldr d0, [sp, #0x18] ; fcvt s0, d0 ; str s0
WRITE = [pair_s(False, 1, 0, PLACE, 0x24), 0xBD002D22, 0xFD400FE0, 0x1E624000, 0xBD003120]
HEIGHT = [0xFD400FE3, 0x1E624063]                       # ldr d3, [sp, #0x18] ; fcvt s3, d3: what our code needs first

FOLDER = "_ZN16GateDungeonScene9setLayoutEv"
OFFSET = b"gate_banner_offset\0"
# Makes that name on the stack: length * 2, its last two letters, a copy for later, the first 16 letters, the end
NAME = (0x381A03B6, 0x781B13B7, 0x3D8003E0, 0x3C9A13A0, 0x381B33BF)
NO_NAME = {0: 0x381A03BF, 3: 0xF81A13BF}                # length 0 and no letters: sturb wzr, stur xzr


def stop(why: str):
    sys.exit(f"Layout lookup patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed it; check if folders on the Vortex look right without this patch.")


def find(data: bytes) -> dict:
    code = Code(data)
    va, _ = code.game.symbol(LOOKUP)
    words = code.words(va, 0x800)                       # the size in the symbol table is the original game's, too small
    writes = [i for i in range(len(words) - 1) if list(words[i:i + len(WRITE)]) == WRITE]
    adds = [i for i in range(len(words) - 2) if words[i] >> 26 == 0x25 and words[i + 1] == ADDED[0]
            and words[i + 2] & ADDED[1] == ADDED[2]]
    if len(writes) != 1 or len(adds) != 1:
        stop("the place where it writes was not found")
    va_write = va + 4 * writes[0]
    add = jump(va + 4 * adds[0], words[adds[0]])
    body = code.words(add, 0x200)
    sizes = [i for i in range(len(body) - 1) if body[i] == SIZE and body[i + 1] >> 26 == 0x25]
    # Room for our bytes: nothing may use the entry past 0x90. The last field is str x9, [x20, #0x88]
    loads = {w & ~31 for w in words}
    if len(sizes) != 1 or 0xF9004689 not in body or not all(
            0xFD400000 | at // 8 << 10 | ENTRY << 5 in loads for at in range(FIRST, FIRST + 32, 8)):  # ldr d, [x20, #at]
        stop("its entries are kept differently")
    va, _ = code.game.symbol(FOLDER)
    words = code.words(va, 0x400)
    names = [i for i in range(8, len(words) - 4) if tuple(words[i:i + 5]) == NAME]
    if len(names) != 1:
        stop("the folder's list start was not found")
    texts = set()
    for i in range(names[0] - 8, names[0]):             # adrp x8 ; add x8, x8, #n just before
        if words[i] & 0x9F00001F == 0x90000008 and words[i + 1] & 0xFFC003FF == 0x91000108:
            page = (words[i] >> 5 & 0x7FFFF) << 2 | words[i] >> 29 & 3
            at = code.game.offset((va + 4 * i & ~4095) + ((page - ((page >> 20) << 21)) << 12) + (words[i + 1] >> 10 & 0xFFF))
            texts.add(data[at:at + len(OFFSET)])
    if texts != {OFFSET}:
        stop("the folder loads its banner parts differently")
    return {"write": va_write, "size": add + 4 * sizes[0], "name": va + 4 * names[0]}


def build_code() -> list:
    def same(goto: int) -> list:                        # s4-s7 against s16-s19, then b.eq goto (in instructions)
        return [0x1E202000 | 16 << 16 | 4 << 5,
                *(0x1E200400 | 16 + n << 16 | 4 + n << 5 for n in (1, 2, 3)), 0x54000000 | goto << 5]
    now = [pair_s(True, 4, 5, PLACE, 0x24), pair_s(True, 6, 7, PLACE, 0x2C)]
    first = [pair_d(16, 17, ENTRY, FIRST), pair_d(18, 19, ENTRY, FIRST + 16),
             *(0x1E624000 | r << 5 | r for r in (16, 17, 18, 19))]
    last = [pair_s(True, 16, 17, ENTRY, LAST), pair_s(True, 18, 19, ENTRY, LAST + 8)]
    write = [pair_s(False, 1, 0, PLACE, 0x24), pair_s(False, 2, 3, PLACE, 0x2C),
             pair_s(False, 1, 0, ENTRY, LAST), pair_s(False, 2, 3, ENTRY, LAST + 8), ret()]
    # still as at the first look -> write; still as written last -> write; else the page changed it -> leave it
    return now + first + same(1 + len(last) + 5 + 1) + last + same(2) + [ret()] + write


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    game, seg = Code(bytes(data)).game, server_segment(bytes(data))
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words = build_code()
    code = struct.pack(f"<{len(words)}I", *words)
    end = cave + len(code)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")
    at = f["write"]
    edits = {at: HEIGHT[0], at + 4: HEIGHT[1], at + 8: bl(at + 8, cave_va), at + 12: NOP, at + 16: NOP, f["size"]: BIGGER,
             **{f["name"] + 4 * i: word for i, word in NO_NAME.items()}}
    listing = [line for at, w in edits.items() for line in check_words([w], at)] + check_words(words, cave_va)
    if verbose:
        print("\n".join("    " + line for line in listing))
    if check_only:
        print("  Would patch the layout lookup:", ", ".join(f"{a:#x}" for a in edits), f"new code at {cave_va:#x}")
        return
    for at, word in edits.items():
        struct.pack_into("<I", data, game.offset(at), word)
    data[cave:end] = code
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched {lib.name}: pages can move their own parts again ({len(edits)} instructions)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report whether the patch would apply")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
