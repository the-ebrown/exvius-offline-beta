#!/usr/bin/env python3
"""World of Visions events score by their own original rules: patch inside libgame.so (offline server).

The server knows one set of World of Visions points: the late one, of To Liberate God and Rosfield. Earlier events paid
other amounts. With this patch it also reads these optional numbers from an event's "world_of_visions" entry in
rules/event_archive.json (written by scripts/patch_event_scoring.py), and keeps its own number for each that is missing:

  clearAS        points for clearing stage S of area A, such as clear12
  damageA        most points for damage in one turn in area A, such as damage7. 100,000,000 or more means no limit: the
                 points keep growing, and the rank is measured against 290,000 points (24.5 billion damage), the limit
                 of the later events. The server has its own switch for this, which the JP rounds 55 and 56 use; without
                 it the rank would be measured against the 100,000,000, so always C, and the overall rank with it
  received_max   most points for damage received; the points lost for damage shrink in proportion
  ko_max, ko_step  most points for KOs, and the points lost per KO
  chain_max      most points for the longest chain, reached at 100

No fixed addresses: the place is found by its exact instructions, and the build stops if anything differs. Called by
scripts/build_release.py. Standalone:
  python3 scripts/patch_native_event_scoring.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (Asm, add_imm, b, check_words, cmp_reg, csel, ldr_x, mov64, mov_reg, mul,
                                program_headers, sdiv, server_segment, str_x, sub_imm, sub_reg)

SP, FP = 31, 29
EVENT, MISSION_STAGE, CLEAR = 28, 21, 20        # registers at the site: the event's entry, the stage, the clear points
AREA = 0x198                                    # sp offset: the area's number
DAMAGE_MAX, RECEIVED_MAX, KO_MAX, CHAIN_MAX = -0xA0, -0x98, -0x90, -0x80        # x29 offsets: most points per category
RECEIVED, KO, CHAIN = -0x40, -0x38, -0x28                                      # points before the limit
KO_COUNT = -0x60
UNCAPPED = 0x48                                 # sp offset: 1 if damage has no limit
NO_LIMIT, FULL_RANK = 100_000_000, 290_000
NATIVE = {"received_max": 150000, "ko_max": 75000, "ko_step": 12500, "chain_max": 15000}


def stop(why: str):
    sys.exit(f"Event scoring patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the World of Visions scoring.")


def ldur(rt, rn, off): return 0xF8400000 | (off & 0x1FF) << 12 | rn << 5 | rt
def stur(rt, rn, off): return 0xF8000000 | (off & 0x1FF) << 12 | rn << 5 | rt
def str_w(rt, rn, off): return 0xB9000000 | (off // 4) << 10 | rn << 5 | rt
def ldr_w(rt, rn, off): return 0xB9400000 | (off // 4) << 10 | rn << 5 | rt
def add_lsl(rd, rn, rm, shift): return 0x8B000000 | rm << 16 | shift << 10 | rn << 5 | rd


def find(data: bytes) -> dict:
    seg = server_segment(data)
    count = seg["filesz"] // 4
    words = struct.unpack_from(f"<{count}I", data, seg["offset"])
    # The clear bonus: 1000 for stage 1, 2000 for stage 2, 2500 for the final battle
    tail = struct.pack("<9I", 0xF10006BF, 0x5280FA08, 0x52807D09, 0x9A880128, 0xB9405BE9, 0x7100013F, 0x52813889,
                       0x9A881134, 0xD28ECEAC)
    raw = data[seg["offset"]:seg["offset"] + 4 * count]
    at = raw.find(tail)
    if at < 0 or at % 4 or raw.find(tail, at + 1) >= 0:
        stop("the clear bonus was not found exactly once")
    i = at // 4                                 # cmp x21, #1 ; before it: bl number ; cbz w19, other events
    if words[i - 2] >> 26 != 0x25 or words[i - 1] & 0xFF00001F != 0x34000013:
        stop("the clear bonus is computed differently")
    site = seg["vaddr"] + at + 28
    imm = words[i - 2] & 0x3FFFFFF
    number = seg["vaddr"] + at - 8 + 4 * (imm - (1 << 26) if imm >> 25 else imm)
    before, after = words[i - 560:i], words[i:i + 80]
    for block, wanted, what in (
            (before, mov_reg(EVENT, 0), "event's entry"),
            (before, stur(0, FP, DAMAGE_MAX), "damage limit"),
            (before, add_imm(1, SP, AREA), "area's number"),
            (after, sub_imm(10, FP, -DAMAGE_MAX), "list of limits"),
            (after, sub_imm(19, FP, 0x48), "list of points"),
            (before, str_w(0, SP, UNCAPPED), "switch for no damage limit"),
            (after, ldr_w(13, SP, UNCAPPED), "switch for no damage limit")):
        if wanted not in block:
            stop(f"the {what} is no longer where it was")
    return {"site": site, "resume": site + 4, "number": number, "seg": seg}


def build_code(base: int, f: dict) -> tuple:
    a = Asm(base)

    def number(name: str, default: int) -> None:
        a.load_str(1, name)
        a.emit(mov_reg(0, EVENT), *mov64(2, default))
        a.call(f["number"])

    def key(text: str) -> int:                  # up to 7 letters and the closing zero, as one number
        return int.from_bytes(text.encode("ascii").ljust(8, b"\0"), "little")

    def scale(name: str, limit: int, points: int) -> None:
        number(name, NATIVE[name])
        a.emit(stur(0, FP, limit), ldur(8, FP, points), mul(8, 8, 0), *mov64(9, NATIVE[name]), sdiv(8, 8, 9),
               stur(8, FP, points))

    a.emit(csel(CLEAR, 9, 8, "ne"))             # the instruction this replaces
    a.emit(ldr_x(10, SP, AREA), sub_imm(SP, SP, 16))
    a.emit(*mov64(9, key("damage0")), add_lsl(9, 9, 10, 48), str_x(9, SP, 0))
    a.emit(*mov64(11, key("clear00")), add_lsl(11, 11, 10, 40), add_lsl(11, 11, MISSION_STAGE, 48), str_x(11, SP, 8))
    a.emit(mov_reg(0, EVENT), add_imm(1, SP, 0), ldur(2, FP, DAMAGE_MAX))
    a.call(f["number"])
    a.emit(*mov64(8, NO_LIMIT), cmp_reg(0, 8))
    a.branch("b.cond", "limit", "lt")
    a.emit(*mov64(0, FULL_RANK), *mov64(8, 1), str_w(8, SP, UNCAPPED + 16))
    a.label("limit")
    a.emit(stur(0, FP, DAMAGE_MAX))
    a.emit(mov_reg(0, EVENT), add_imm(1, SP, 8), mov_reg(2, CLEAR))
    a.call(f["number"])
    a.emit(mov_reg(CLEAR, 0), add_imm(SP, SP, 16))
    scale("received_max", RECEIVED_MAX, RECEIVED)
    scale("chain_max", CHAIN_MAX, CHAIN)
    number("ko_max", NATIVE["ko_max"])
    a.emit(stur(0, FP, KO_MAX))
    number("ko_step", NATIVE["ko_step"])
    a.emit(ldur(8, FP, KO_COUNT), mul(8, 8, 0), ldur(9, FP, KO_MAX), sub_reg(8, 9, 8), stur(8, FP, KO))
    a.tail(f["resume"])
    return a.finish()


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    seg = f["seg"]
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words, strings = build_code(cave_va, f)
    code = struct.pack(f"<{len(words)}I", *words) + strings
    end = cave + len(code)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")
    jump = b(f["site"], cave_va)
    listing = check_words([jump], f["site"]) + check_words(words, cave_va)
    if verbose:
        print("\n".join("    " + line for line in listing))
    if check_only:
        print(f"  Would patch the event scoring: site {f['site']:#x}, new code at {cave_va:#x}")
        return
    struct.pack_into("<I", data, f["site"] - seg["vaddr"] + seg["offset"], jump)
    data[cave:end] = code
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: World of Visions events can have their own points (site {f['site']:#x})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patch would go")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
