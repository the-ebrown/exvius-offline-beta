#!/usr/bin/env python3
"""Notices tabs: patch inside libgame.so (Elvlin's offline server).

changelog.json has two lists. The server writes "entries" for the game as tab 1, Change Log, and "important" as tab 4,
Important. The game also sorts posts into tab 2, Summons, and tab 3, Campaigns, but shows all posts except Important in its
first tab, and has no number that leads to Events.

This makes the server use the "tab" of each post in "important": a 9-letter name ending in a digit is that tab, with 5 for
Events (scripts/build_notices.py writes the names, see TABS). Anything else, like Elvlin's "important", stays Important.
Without this patch all of them show in Important.
  1. Server, reading a post: new code looks up "tab" and passes the number on, where the server passed a fixed 4.
  2. Server, writing it out: it wrote "4" for Important and "1" for the rest; now the number itself (posts in "entries"
     have number 0 and keep their "1").
  3. Game, first tab: only tab 1 posts, so posts for other tabs do not show in Change Log as well.
  4. Game, Events: gets the tab 5 posts. This reuses the loop that looks for tab 4 in the list without Important posts,
     which never finds any.

No fixed addresses: every spot is found by its instructions, and the build stops if one is not found exactly once.

  python3 scripts/patch_native_notice_tabs.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (b, bcond, bl, check_words, dynamic_symbols, movz, nop, program_headers, server_segment,
                                word_at)

# Reading a post in "important": x22 = the post, w7 = its tab
READ = [0xF85503A6,  # ldur x6, [x29, #-0xb0]
        0xD10143A0, 0x9102A3E2, 0x910143E3, 0xD101A3A4, 0xD10203A5,  # x0, x2-x5 = the post's texts
        0x2A1703E1,  # mov w1, w23
        0x52800087,  # mov w7, #4
        0x110006F4,  # add w20, w23, #1
        None]        # bl write_post
# Just after the server looks up "tab" for a post in "entries"; the call before this is the text lookup
LOOKUP = [None,        # bl get_text(x0 = post, x1 = key, x2 = default) -> x8
          0x385683A8,  # ldurb w8, [x29, #-0x98]
          0xF85703A9,  # ldur x9, [x29, #-0x90]
          0x2A1F03F8]  # mov w24, wzr
# In write_post: the tab as text, w23 = tab
WRITE = [0x52800048,   # mov w8, #2
         0x710012FF,   # cmp w23, #4
         0x52800629,   # mov w9, #'1'
         0x5280068A,   # mov w10, #'4'
         0x390203E8,   # strb w8, [sp, #0x80]
         0x910203E0,   # add x0, sp, #0x80
         0x1A890148]   # csel w8, w10, w9, eq
WRITE_NEW = {1: 0x710002FF,   # cmp w23, #0
             3: 0x1100C2EA,   # add w10, w23, #'0'
             6: 0x1A891148}   # csel w8, w10, w9, ne

# In InformationListScene::createNoticeMstList: x21 = all posts except Important (x25, w26 = how many), x19 = the screen
GAME_SORT = "_ZN20InformationListScene19createNoticeMstListEv"
FIRST_TAB = [0xF9400908, 0xF9431260, 0xF9400101, None,  # adds the first post
             0xF100073F, 0x54000140, 0x52800036,
             0xF9401AA8, 0xF9431260, 0xF9400908, 0xF8767901, None,  # then the others in a loop
             0x910006D6, 0xEB16033F, 0x54FFFF21]
EVENTS = [0x7100075F, 0x540001EB, 0xAA1F03FA, 0x14000004, 0x9100075A, 0xEB1A033F, 0x54000140,
          0xF9401AA8, 0xF9400908, 0xF87A7901, 0xB9402828,
          0x7100111F,  # cmp w8, #4
          0x54FFFF01,
          0xF9434260]  # ldr x0, [x19, #0x680]    Important
EVENTS_NEW = {11: 0x7100151F,  # cmp w8, #5
              13: 0xF9431E60}  # ldr x0, [x19, #0x638]    Events


def first_tab_code(pc: int, add_post: int) -> list:
    words = [movz(22, 0),
             0xF9401AA8, 0xF9400908, 0xF8767901,       # x1 = post x22
             0xB9402828, 0x7100051F, bcond(0, "ne", 12),  # its tab; skip if not 1
             0xF9431260,                               # ldr x0, [x19, #0x620]    first tab
             bl(pc + 4 * 8, add_post),
             0x910006D6, 0xEB16033F, bcond(4 * 11, "ne", 4)]
    return words + [nop()] * (len(FIRST_TAB) - len(words))


def stop(why: str):
    sys.exit(f"Notices tabs patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the notices code.")


def find_words(data: bytes, seg: dict, pattern: list, what: str) -> int:
    """Address of the only place in the server code with these instructions (None = a bl)."""
    lead = next(i for i, w in enumerate(pattern) if w is not None)
    first, start, end = struct.pack("<I", pattern[lead]), seg["offset"], seg["offset"] + seg["filesz"]
    hits, at = [], data.find(first, start, end)
    while at >= 0:
        base = at - 4 * lead
        if (at - start) % 4 == 0:
            words = struct.unpack_from(f"<{len(pattern)}I", data, base)
            if all(w >> 26 == 0x25 if p is None else w == p for p, w in zip(pattern, words)):
                hits.append(base - start + seg["vaddr"])
        at = data.find(first, at + 1, end)
    if len(hits) != 1:
        stop(f"expected 1 match for {what}, found {len(hits)}")
    return hits[0]


def bl_target(data: bytes, seg: dict, pc: int) -> int:
    imm = word_at(data, seg, pc) & 0x3FFFFFF
    return pc + 4 * (imm - (1 << 26) if imm >> 25 else imm)


def build_code(base: int, get_text: int, write_post: int) -> list:
    def pair(op, rt, rt2, off): return op | (off // 8) << 15 | rt2 << 10 | 31 << 5 | rt
    stp, ldp = 0xA9000000, 0xA9400000
    words = [0xD10283FF]                                              # sub sp, sp, #0xa0
    words += [pair(stp, 29, 30, 0x90)] + [pair(stp, r, r + 1, 8 * r) for r in (0, 2, 4)]
    words += [0xF9001BE6,                                             # str x6, [sp, #0x30]
              movz(9, 0x7406), 0xF2A00009 | 0x6261 << 5, 0xF90023E9,  # key "tab" at sp+0x40
              pair(stp, 31, 31, 0x58), 0xF90037FF,                    # empty default at sp+0x58
              0xAA1603E0, 0x910103E1, 0x910163E2, 0x9101C3E8]         # x0 = post, x1 = key, x2 = default, x8 = sp+0x70
    words.append(bl(base + 4 * len(words), get_text))
    words += [0x52800087,                                             # mov w7, #4
              0x3941C3E9, 0x3941E7EA,                                 # w9 = 2 * length, w10 = 9th letter
              0x5100C54A,                                             # sub w10, w10, #'1'
              0x7100493F, 0x7A440942,                                 # cmp w9, #18; ccmp w10, #4, #2, eq
              0x1A8A84E7]                                             # csinc w7, w7, w10, hi: digit 1-5, else 4
    words += [pair(ldp, r, r + 1, 8 * r) for r in (0, 2, 4)]
    words += [0xF9401BE6, pair(ldp, 29, 30, 0x90), 0x910283FF]        # ldr x6; ldp x29, x30; add sp, sp, #0xa0
    words.append(b(base + 4 * len(words), write_post))
    return words


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    seg = server_segment(bytes(data))
    read = find_words(data, seg, READ, "reading a post") + 4 * (len(READ) - 1)
    lookup = find_words(data, seg, LOOKUP, "the tab lookup")
    write = find_words(data, seg, WRITE, "writing the tab")
    write_post, get_text = bl_target(data, seg, read), bl_target(data, seg, lookup)
    if not write_post < write < write_post + 0x400:
        stop("the tab is not written where expected")

    start, size = dynamic_symbols(bytes(data)).get(GAME_SORT, (None, 0))
    if start is None:
        stop("the game's notices screen was not found")
    code = {"vaddr": start, "offset": start, "filesz": size}  # game code: file offset = address
    first = find_words(data, code, FIRST_TAB, "the game's first tab")
    events = find_words(data, code, EVENTS, "the game's sorting into tabs")
    add_post = bl_target(data, code, first + 4 * 3)
    if bl_target(data, code, first + 4 * 11) != add_post:
        stop("the game does not fill its first tab as expected")

    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words = build_code(cave_va, get_text, write_post)
    end = cave + 4 * len(words)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")
    edits = [(read, bl(read, cave_va))] + [(write + 4 * i, w) for i, w in WRITE_NEW.items()]
    first_code = first_tab_code(first, add_post)
    game_edits = [(first + 4 * i, w) for i, w in enumerate(first_code)]
    game_edits += [(events + 4 * i, w) for i, w in EVENTS_NEW.items()]
    listing = check_words(first_code, first) + [line for at, w in edits for line in check_words([w], at)] + check_words(words, cave_va)
    if verbose:
        print("\n".join("    " + line for line in listing))
    if check_only:
        print(f"  Would patch the Notices tabs: sites {read:#x}, {write:#x}, {first:#x}, {events:#x}, new code at {cave_va:#x}")
        return
    for at, w in edits:
        struct.pack_into("<I", data, at - seg["vaddr"] + seg["offset"], w)
    for at, w in game_edits:
        struct.pack_into("<I", data, at, w)
    struct.pack_into(f"<{len(words)}I", data, cave, *words)
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: posts can use every Notices tab (sites {read:#x}, {write:#x}, {first:#x}, {events:#x})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patch would go")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
