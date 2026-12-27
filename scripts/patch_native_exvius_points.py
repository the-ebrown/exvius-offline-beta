#!/usr/bin/env python3
"""EXVIUS Points rewards repeat: patch inside libgame.so (Elvlin's offline server).

You earn 1 point per 1,000 Lapis spent. The reward list (F_EXVIUS_POINT_REWARD_MST) ends at 300 points, and the
server pays a reward only while the total goes past it for the first time, so nothing is paid after 300. The game's
own points screen is built for a list that starts over; only the server side is missing.

The save keeps counting the total points ever earned, as before. This patch starts a new round every 300 points:
  1. Payout: a reward is mailed each time the total passes it in a round (5, 305, 605, ...).
  2. Shop: the game is given the points of the current round. Right after a purchase that is the round's old points
     plus the new ones (298 + 5 = 303), which the game's screen shows as finishing the list and starting over.
  3. Menu page: "EXVIUS Points", "Earned" and "Next reward" use the current round.
A single purchase pays each reward at most once (a second time would take 300,000 Lapis in one purchase).

No fixed addresses: every spot is found by its instructions, strings or an exported symbol, and the build stops if one
is not found exactly once. If Elvlin changes the end of the reward list, change ROUND.

Called by scripts/build_release.py. Standalone:
  python3 scripts/patch_native_exvius_points.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (add_imm, add_reg, b, bl, cbz, check_words, cstr_at, disasm, dynamic_symbols,
                                live_after, movz, nop, program_headers, ret, sdiv, server_segment, string_refs,
                                sub_reg, word_at)

ROUND = 300
BIAS = 10 * ROUND  # keeps the divisions below on positive numbers; rewards may go up to this many points

# Payout loop: x8 = the reward's points, then old total and new total from the stack
PAYOUT = [0xF85D03A8,  # ldur x8, [x29, #-0x30]
          0xF94033E9,  # ldr x9, [sp, #0x60]   old total
          0xEB09011F,  # cmp x8, x9
          None,        # b.le next reward
          0xF9402BE9,  # ldr x9, [sp, #0x50]   new total
          0xEB09011F,  # cmp x8, x9
          None]        # b.gt next reward
# Handing the total to the game after each request: w21 = new total, w22 = old total, w24 = 1 after a purchase
SHOW = [0x9A88B015,  # csel x21, x0, x8, lt
        0xAA1403E0,  # mov x0, x20
        0x2A1503E1,  # mov w1, w21
        None,        # bl UserExviusPointInfo::setCurrentPoint
        None,        # cbz w24, ...
        0x4B1602A1]  # sub w1, w21, w22


def stop(why: str):
    sys.exit(f"EXVIUS Points patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the points code.")


def branch_target(pc: int, word: int) -> int:
    imm = word & 0x3FFFFFF
    return pc + 4 * (imm - (1 << 26) if imm >> 25 else imm)


def cond_target(pc: int, word: int) -> int:
    imm = (word >> 5) & 0x7FFFF
    return pc + 4 * (imm - (1 << 19) if imm >> 18 else imm)


def find_words(data: bytes, seg: dict, pattern: list, what: str) -> int:
    """Address of the only place in the server code with these instructions (None = anything)."""
    first, start, end = struct.pack("<I", pattern[0]), seg["offset"], seg["offset"] + seg["filesz"]
    hits, at = [], data.find(first, start, end)
    while at >= 0:
        if (at - start) % 4 == 0 and all(
                w is None or w == struct.unpack_from("<I", data, at + 4 * i)[0] for i, w in enumerate(pattern)):
            hits.append(at - start + seg["vaddr"])
        at = data.find(first, at + 4 - (at - start) % 4, end)
    if len(hits) != 1:
        stop(f"expected 1 match for the {what}, found {len(hits)}")
    return hits[0]


def refs_near(data: bytes, seg: dict, start: int, length: int) -> set:
    return {cstr_at(data, seg, t) for t in string_refs(disasm(data, seg, start, start + 4 * length)).values()}


def find_sites(data: bytes, seg: dict) -> dict:
    word = lambda va: word_at(data, seg, va)
    payout = find_words(data, seg, PAYOUT, "reward payout check")
    w_le, w_gt = word(payout + 12), word(payout + 24)
    skip = cond_target(payout + 12, w_le)
    if (w_le & 0xFF00001F, w_gt & 0xFF00001F) != (0x5400000D, 0x5400000C) or skip != cond_target(payout + 24, w_gt):
        stop("the reward payout check does not branch as expected")

    show = find_words(data, seg, SHOW, "hand-over to the game")
    setter, _ = dynamic_symbols(data).get("_ZN19UserExviusPointInfo15setCurrentPointEi", (None, 0))
    if setter is None or word(show + 12) >> 26 != 0x25 or branch_target(show + 12, word(show + 12)) != setter:
        stop("the hand-over to the game does not call setCurrentPoint")
    if word(show + 16) & 0xFF00001F != 0x34000018:
        stop("the hand-over to the game does not test w24")

    # The function that returns the saved total: the payout code calls it, and it reads exvius_point_progress.
    # The menu page's own call to it is followed by the key "exvius_points".
    code = data[seg["offset"]:seg["offset"] + seg["filesz"]]
    words = struct.unpack(f"<{len(code) // 4}I", code[:len(code) // 4 * 4])
    at = (payout - seg["vaddr"]) // 4
    totals = {branch_target(seg["vaddr"] + 4 * i, words[i]) for i in range(at - 0xC0, at) if words[i] >> 26 == 0x25}
    totals = [t for t in totals if seg["vaddr"] <= t < seg["vaddr"] + seg["filesz"]
              and {"exvius_point_progress", "currencies"} <= refs_near(data, seg, t, 30)]
    if len(totals) != 1:
        stop(f"expected 1 function that reads the saved total, found {len(totals)}")
    calls = [seg["vaddr"] + 4 * i for i, w in enumerate(words)
             if w >> 26 == 0x25 and branch_target(seg["vaddr"] + 4 * i, w) == totals[0]]
    pages = [c for c in calls if "exvius_points" in refs_near(data, seg, c, 8)]
    if len(calls) != 4 or len(pages) != 1:
        stop(f"expected 4 uses of the total and 1 menu page, found {len(calls)} and {len(pages)}")
    return {"payout": payout, "skip": skip, "show": show, "setter": setter, "total": totals[0], "page": pages[0]}


def udiv_w(rd, rn, rm): return 0x1AC00800 | rm << 16 | rn << 5 | rd
def msub_w(rd, rn, rm, ra): return 0x1B008000 | rm << 16 | ra << 10 | rn << 5 | rd
def udiv_x(rd, rn, rm): return 0x9AC00800 | rm << 16 | rn << 5 | rd
def msub_x(rd, rn, rm, ra): return 0x9B008000 | rm << 16 | ra << 10 | rn << 5 | rd


def build_code(base: int, f: dict) -> tuple:
    words, entry = [], {}
    pc = lambda: base + 4 * len(words)

    entry["due"] = pc()                    # x8 = reward, x9 = old total, x10 = new total -> x0 = 0 if not due
    words += [movz(11, ROUND), movz(12, BIAS),
              sub_reg(13, 10, 8), add_reg(13, 13, 12), sdiv(13, 13, 11),
              sub_reg(14, 9, 8), add_reg(14, 14, 12), sdiv(14, 14, 11),
              sub_reg(0, 13, 14), ret()]

    entry["show"] = pc()                   # w1 = new total -> points of the round it was earned in
    words += [0x7100031F,                  # cmp w24, #0
              0x1A951000 | 22 << 5 | 9,    # csel w9, w22, w21, ne
              movz(10, ROUND), udiv_w(11, 9, 10), msub_w(1, 11, 10, 1)]
    words.append(b(pc(), f["setter"]))

    entry["page"] = pc()                   # the saved total -> points of the current round
    words.append(0xA9BF7BFD)               # stp x29, x30, [sp, #-16]!
    words.append(bl(pc(), f["total"]))
    words += [movz(9, ROUND), udiv_x(10, 0, 9), msub_x(0, 10, 9, 0),
              0xA8C17BFD,                  # ldp x29, x30, [sp], #16
              ret()]
    return words, entry


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    seg = server_segment(bytes(data))
    f = find_sites(bytes(data), seg)
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words, entry = build_code(cave_va, f)
    end = cave + 4 * len(words)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")

    p = f["payout"]
    edits = [
        (p + 8, [word_at(bytes(data), seg, p + 16) & ~0x1F | 10,  # ldr x10, [sp, #0x50]
                 bl(p + 12, entry["due"]), cbz(p + 16, 0, f["skip"]), nop(), nop()]),
        (f["show"] + 12, [bl(f["show"] + 12, entry["show"])]),
        (f["page"], [bl(f["page"], entry["page"])]),
    ]
    for after in (p + 28, f["skip"]):  # reward due / not due: nothing else the new code changes may still be needed
        if bad := live_after(bytes(data), seg, after, {0}, set()):
            stop(f"registers still in use after the payout check: {', '.join(bad)}")
    listing = [line for at, ws in edits for line in check_words(ws, at)] + check_words(words, cave_va)
    if verbose:
        print("\n".join("    " + line for line in listing))
    where = ", ".join(f"{at:#x}" for at, _ in edits)
    if check_only:
        print(f"  Would patch EXVIUS Points rewards (new round every {ROUND}): sites {where}, new code at {cave_va:#x}")
        return
    for at, ws in edits:
        struct.pack_into(f"<{len(ws)}I", data, at - seg["vaddr"] + seg["offset"], *ws)
    struct.pack_into(f"<{len(words)}I", data, cave, *words)
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: EXVIUS Points rewards start over every {ROUND} points (sites {where})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patch would go")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
