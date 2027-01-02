#!/usr/bin/env python3
"""Battles pay a unit's own EXP bonus (gear and abilities such as "EXP x1.3" or "Acquired EXP +25%"). In libgame.so.

The results screen shows the bonus ("EXP Bonus! x1.25"), but that is only a label: the original server added the EXP.
Elvlin's server divides the battle's EXP by the number of units and gives each the same. Now each share is raised by
the unit's own rate just before it is added. The rate comes from the function the label uses,
UnitInfoBase::getUnitExpUpRate, so the label and the EXP always agree.

If a later release pays it himself, remove this patch, or the bonus counts twice.
Called by scripts/build_release.py. Standalone, on a fresh decode:
  python3 scripts/patch_native_unit_exp.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (Asm, add_imm, bl, check_words, cmp_imm, ldp_off, ldr_x, mov_reg, movz,
                                mul, program_headers, sdiv, server_segment, stp_off, str_x, sub_imm)
from patch_native_clash_layout import Code, jump

SHARED = "_ZN16UserUnitInfoList6sharedEv"
LOOKUP = ("_ZN16UserUnitInfoList23getObjectWithUserUnitIDERKNSt6__ndk112basic_stringIcNS0_11char_traitsIcEENS0_9"
          "allocatorIcEEEE")
RATE = "_ZN12UnitInfoBase16getUnitExpUpRateEv"
# add_exp(save = [x22], unit = x25, exp = x24), then the unit is noted as changed
BEFORE = (0xF94002C0, 0xAA1903E1, 0xAA1803E2)          # ldr x0, [x22] ; mov x1, x25 ; mov x2, x24
AFTER = (0x910082C0, 0xAA1903E1, 0xAA1903E2)           # add x0, x22, #0x20 ; mov x1, x25 ; mov x2, x25
SHARE = 0x9AC00C18                                     # sdiv x24, _, _: the battle's EXP / number of units


def stop(why: str):
    sys.exit(f"Unit EXP patch: {why}. Either this library is already patched (use a fresh decode) or upstream changed "
             "how battles pay EXP; check if a unit with an EXP bonus gets more than the others without this patch.")


def find(data: bytes) -> dict:
    seg = server_segment(data)
    words = struct.unpack_from(f"<{seg['filesz'] // 4}I", data, seg["offset"])
    sites = [i for i in range(200, len(words) - 7)
             if words[i] == BEFORE[0] and words[i:i + 3] == BEFORE and words[i + 4:i + 7] == AFTER
             and words[i - 1] & 0xFF00001F == 0xB4000018 and words[i + 3] >> 26 == 0x25
             and any(w & 0xFFE0FC1F == SHARE for w in words[i - 200:i])]
    if len(sites) != 1:
        stop(f"the place that adds the EXP was found {len(sites)} times")
    at = seg["vaddr"] + 4 * (sites[0] + 3)
    game = Code(data).game
    return {"seg": seg, "call": at, "add_exp": jump(at, words[sites[0] + 3]),
            **{k: game.symbol(n)[0] for k, n in (("shared", SHARED), ("lookup", LOOKUP), ("rate", RATE))}}


def build_code(base: int, f: dict) -> list:
    a = Asm(base)
    a.emit(sub_imm(31, 31, 0x30), stp_off(29, 30, 31, 0), stp_off(19, 20, 31, 0x10), str_x(21, 31, 0x20),
           add_imm(29, 31, 0), mov_reg(19, 0), mov_reg(20, 1), mov_reg(21, 2))
    a.call(f["shared"])
    a.branch("cbz", "pay", 0)
    a.emit(mov_reg(1, 20))
    a.call(f["lookup"])
    a.branch("cbz", "pay", 0)
    a.call(f["rate"])
    a.emit(0x93407C00, cmp_imm(0, 0))                  # sxtw x0, w0
    a.branch("b.cond", "pay", "le")
    a.emit(add_imm(0, 0, 100), mul(21, 21, 0), movz(8, 100), sdiv(21, 21, 8))
    a.label("pay")
    a.emit(mov_reg(0, 19), mov_reg(1, 20), mov_reg(2, 21), ldr_x(21, 31, 0x20), ldp_off(19, 20, 31, 0x10),
           ldp_off(29, 30, 31, 0), add_imm(31, 31, 0x30))
    a.tail(f["add_exp"])
    return a.finish()[0]


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    seg = f["seg"]
    new = (seg["offset"] + seg["filesz"] + 15) & ~15
    base = new - seg["offset"] + seg["vaddr"]
    words = build_code(base, f)
    end = new + 4 * len(words)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[new:end]):
        stop("no free space after the server's code")
    call = bl(f["call"], base)
    listing = check_words([call], f["call"]) + check_words(words, base)
    if verbose:
        print("\n".join("    " + line for line in listing))
    if check_only:
        print(f"  {lib.name}: units would get their own EXP bonus (at {f['call']:#x})")
        return
    struct.pack_into("<I", data, f["call"] - seg["vaddr"] + seg["offset"], call)
    struct.pack_into(f"<{len(words)}I", data, new, *words)
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])
    lib.write_bytes(bytes(data))
    print(f"  Patched {lib.name}: units get their own EXP bonus ({len(words) + 1} instructions)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
