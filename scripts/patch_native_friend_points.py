#!/usr/bin/env python3
"""Award Friend Points whenever you bring a friend/companion unit into any battle (libgame.so).

Elvlin's offline server only awards +10 Friend Points inside the special-mode helper
(used by Tower, Survival, Glory, Clash of Wills, and Ranking Match), and even there it
filters to only three mode strings ("rm", "glory", "survival"). Normal Story, Vortex,
Event, Chamber, Trial, and Raid missions go through MissionEndRequest (`x5Unqg2d`),
which receives the companion user ID in `jQsE54Iz` (`dUX7Pt5i` for friends, `w40YsHIz`
for non-friends) but never awards Friend Points at all.

This patch fixes both paths with zero hardcoded addresses:
  1. Special modes: replaces the mode-string filter with an unconditional branch to the
     existing +10 FP payout (`add_currency(ctx, 0x33, 10)`). Missions started without a
     friend still skip payout via the preceding `cbz x8, skip`.
  2. Normal missions (Story / Vortex / Events / Trials / Chambers / Raids): hooks the
     `get_obj(req, "jQsE54Iz")` call at the top of MissionEndRequest (`x5Unqg2d`). When
     `jQsE54Iz` contains a non-empty, non-"0" `dUX7Pt5i` or `w40YsHIz`, the cave calls
     `add_currency(ctx, 0x33, 10)` so the updated `friend_point` is persisted and
     immediately returned in `3oU9Ktb7` at battle end.

Standalone check:
    python3 scripts/patch_native_friend_points.py path/to/libgame.so --check --verbose
"""

from __future__ import annotations

import argparse
import re
import struct
import sys
from pathlib import Path

from patch_native_clash import (
    Asm,
    add_imm,
    b,
    bl,
    check_words,
    cmp_imm,
    csel,
    ldp_off,
    ldr_x,
    mov64,
    mov_reg,
    movz,
    program_headers,
    ret,
    server_segment,
    stp_off,
    sub_imm,
)

# Site 1 (special modes, e.g. 0x4152560..0x415258c):
#   ldrb w8, [x20, #8] ; ldr x9, [x20, #0x10] ; ubfx w10, w8, #1, #7 ; tst w8, #1 ;
#   csel x9, x10, x9, eq ; cmp x9, #2 ; b.eq +0x24c ("rm") ; cmp x9, #5 ; b.eq +0x6c ("glory") ;
#   cmp x9, #8 ; b.ne +0x25c (skip)
PATTERN_SPECIAL = bytes.fromhex(
    "88224039" "890a40f9" "0a1d0153" "1f010072"
    "4901899a" "3f0900f1" "60120054" "3f1500f1"
    "60030054" "3f2100f1" "e1120054"
)

# Site 2 (MissionEndRequest `x5Unqg2d`, right after `bl get_obj(req, "jQsE54Iz")`, e.g. 0x41336f0..0x4133718):
#   mov w8, #0x10 ; mov x9, #0x6f71 ; cmp x0, #0 ; strb w8, [sp, #0x80] ;
#   movk x9, #0x5033, lsl #16 ; csel x22, x24, x0, eq ; sturb w8, [x29, #-0xe0] ;
#   mov x8, #0x7536 ; movk x9, #0x4345, lsl #32 ; movk x8, #0x5949, lsl #16
# The stack place in strb and the register that csel writes differ per release, so they may be anything.
PATTERN_MISSION_END = re.compile(
    re.escape(bytes.fromhex("08028052" "29ee8dd2" "1f0000f1"))
    + rb"\xe8[" + b"".join(b"\\x%02x" % n for n in range(3, 256, 4)) + rb"][\x00-\x3f]\x39"   # strb w8, [sp, #n]
    + re.escape(bytes.fromhex("6906aaf2")) + rb"[\x00-\x1f]\x03\x80\x9a"                     # csel xn, x24, x0, eq
    + re.escape(bytes.fromhex("a8031238" "c8a68ed2" "a968c8f2" "2829abf2")), re.S)


def stop(why: str) -> None:
    sys.exit(
        f"Friend points patch: {why}. Either libgame.so is already patched "
        "(use a fresh decode) or upstream changed the mission handlers."
    )


def decode_bl(data: bytes, file_off: int, va: int) -> int:
    w = struct.unpack_from("<I", data, file_off)[0]
    if (w >> 26) != 0x25:
        stop(f"expected BL at {va:#x}, got {w:#010x}")
    imm = w & 0x3FFFFFF
    if imm & 0x2000000:
        imm -= 0x4000000
    return va + imm * 4


def decode_bcond(data: bytes, file_off: int, va: int) -> int:
    w = struct.unpack_from("<I", data, file_off)[0]
    if (w & 0xFF000010) != 0x54000000:
        stop(f"expected B.cond at {va:#x}, got {w:#010x}")
    imm = (w >> 5) & 0x7FFFF
    if imm & 0x40000:
        imm -= 0x80000
    return va + imm * 4


def find_unique(data: bytes, pattern: bytes | re.Pattern, label: str) -> int:
    regex = pattern if isinstance(pattern, re.Pattern) else re.compile(re.escape(pattern), re.S)
    hits = [m.start() for m in regex.finditer(data) if m.start() % 4 == 0]
    if len(hits) != 1:
        stop(f"expected 1 match for {label}, found {len(hits)}")
    return hits[0]


# Small ARM64 encoders for cave instructions not already in patch_native_clash
def ldrb_u(rt: int, rn: int, off: int = 0) -> int:
    return 0x39400000 | (off << 10) | (rn << 5) | rt


def strb_u(rt: int, rn: int, off: int = 0) -> int:
    return 0x39000000 | (off << 10) | (rn << 5) | rt


def strh_u(rt: int, rn: int, off: int = 0) -> int:
    return 0x79000000 | ((off // 2) << 10) | (rn << 5) | rt


def stur_x(rt: int, rn: int, imm9: int) -> int:
    return 0xF8000000 | ((imm9 & 0x1FF) << 12) | (rn << 5) | rt


def ubfx_w(rd: int, rn: int, lsb: int, width: int) -> int:
    return 0x53000000 | (lsb << 16) | ((lsb + width - 1) << 10) | (rn << 5) | rd


def tst_w_bit0(rn: int) -> int:
    # tst wn, #1  (ands wzr, wn, #1)
    return 0x7200001F | (rn << 5)


def and_x_not1(rd: int, rn: int) -> int:
    # and xd, xn, #0xfffffffffffffffe
    return 0x927FF800 | (rn << 5) | rd


def build_cave(base: int, f: dict) -> list[int]:
    a = Asm(base)
    # Prologue: 0x90-byte frame
    a.emit(
        sub_imm(31, 31, 0x90),
        stp_off(29, 30, 31, 0x70),
        stp_off(19, 21, 31, 0x80),
        add_imm(29, 31, 0x70),
    )
    # 1. Call original get_obj(req, "jQsE54Iz")
    a.call(f["get_obj"])
    a.emit(mov_reg(19, 0))
    a.branch("cbz", "done", 19)

    # Empty SSO default string at [sp + 0x18]
    a.emit(strh_u(31, 31, 0x18))

    # First key: "dUX7Pt5i" (0x6935745037585564), x21 = 0
    a.emit(movz(21, 0), *mov64(9, 0x6935745037585564))
    a.branch("cbz", "check_key", 31)

    # Second key: "w40YsHIz" (0x7a49487359303477), x21 = 1
    a.label("try_second")
    a.emit(movz(21, 1), *mov64(9, 0x7A49487359303477))

    a.label("check_key")
    # SSO key at [sp + 0x00]: byte0 = 0x10 (len 8 << 1), bytes 1..8 = x9, byte9 = 0
    a.emit(
        movz(8, 0x10),
        strb_u(8, 31, 0),
        stur_x(9, 31, 1),
        strb_u(31, 31, 9),
        mov_reg(0, 19),
        add_imm(1, 31, 0),
        add_imm(2, 31, 0x18),
        add_imm(8, 31, 0x30),
    )
    a.call(f["json_get_str"])

    # Decode SSO string at [sp + 0x30] -> x9 = len, x11 = ptr
    a.emit(
        ldrb_u(8, 31, 0x30),
        ldr_x(9, 31, 0x38),
        ubfx_w(10, 8, 1, 7),
        tst_w_bit0(8),
        csel(9, 10, 9, "eq"),       # eq -> short len (x10), ne -> long len (x9)
        ldr_x(11, 31, 0x40),
        add_imm(12, 31, 0x31),
        csel(11, 12, 11, "eq"),     # eq -> inline ptr (x12), ne -> heap ptr (x11)
        movz(12, 0),
    )
    a.branch("cbz", "free_out", 9)
    a.emit(cmp_imm(9, 1))
    a.branch("b.cond", "is_match", "ne")
    a.emit(ldrb_u(13, 11, 0), cmp_imm(13, 0x30))  # '0'
    a.branch("b.cond", "free_out", "eq")

    a.label("is_match")
    a.emit(movz(12, 1))

    a.label("free_out")
    a.branch("cbz", "do_free", 12)
    a.emit(movz(21, 2))            # matched!

    a.label("do_free")
    a.emit(tst_w_bit0(8))
    a.branch("b.cond", "after_free", "eq")
    a.emit(
        ldr_x(8, 31, 0x30),
        ldr_x(0, 31, 0x40),
        and_x_not1(1, 8),
    )
    a.call(f["op_delete"])

    a.label("after_free")
    a.emit(cmp_imm(21, 2))
    a.branch("b.cond", "award_fp", "eq")
    a.branch("cbz", "try_second", 21)
    a.branch("cbz", "done", 31)

    a.label("award_fp")
    # add_currency(ctx=x20, type=0x33, amount=10, sret=[sp+0x30])
    a.emit(
        mov_reg(0, 20),
        movz(1, 0x33),
        movz(2, 10),
        add_imm(8, 31, 0x30),
    )
    a.call(f["add_currency"])
    a.emit(add_imm(0, 31, 0x30))
    a.call(f["result_dtor"])

    a.label("done")
    a.emit(
        mov_reg(0, 19),
        ldp_off(19, 21, 31, 0x80),
        ldp_off(29, 30, 31, 0x70),
        add_imm(31, 31, 0x90),
        ret(),
    )
    return a.finish()[0]


def find(data: bytes) -> dict:
    seg = server_segment(data)
    delta = seg["vaddr"] - seg["offset"]

    # Site 1: special-mode FP check
    sp_off = find_unique(data, PATTERN_SPECIAL, "special-mode FP filter")
    sp_va = sp_off + delta

    # Extract "rm" payout target from `b.eq #0x4153994` at sp_off + 0x280
    rm_va = decode_bcond(data, sp_off + 0x280, sp_va + 0x280)
    rm_off = rm_va - delta
    # Verify rm payout block: mov x8, x19; mov x0, x21; mov w1, #0x33; mov w2, #0xa; bl add_currency
    w_type, w_amt = struct.unpack_from("<II", data, rm_off + 8)
    if w_type != 0x52800661 or w_amt != 0x52800142:
        stop(f"unexpected rm FP payout block at {rm_va:#x} ({w_type:#010x}, {w_amt:#010x})")
    add_currency_va = decode_bl(data, rm_off + 16, rm_va + 16)
    result_dtor_va = decode_bl(data, rm_off + 32, rm_va + 32)
    op_delete_va = decode_bl(data, sp_off - 0x20, sp_va - 0x20)

    # Site 2: MissionEndRequest (`x5Unqg2d`) `bl get_obj(req, "jQsE54Iz")`
    me_after_off = find_unique(data, PATTERN_MISSION_END, "MissionEndRequest jQsE54Iz lookup")
    me_hook_off = me_after_off - 4
    me_hook_va = me_hook_off + delta
    get_obj_va = decode_bl(data, me_hook_off, me_hook_va)
    json_get_str_va = decode_bl(data, me_after_off + 0x58, me_after_off + delta + 0x58)

    return {
        "seg": seg,
        "sp_off": sp_off,
        "sp_va": sp_va,
        "rm_va": rm_va,
        "me_hook_off": me_hook_off,
        "me_hook_va": me_hook_va,
        "get_obj": get_obj_va,
        "json_get_str": json_get_str_va,
        "add_currency": add_currency_va,
        "result_dtor": result_dtor_va,
        "op_delete": op_delete_va,
    }


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    seg = f["seg"]

    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words = build_cave(cave_va, f)
    end = cave + 4 * len(words)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server segment")

    sp_branch = b(f["sp_va"], f["rm_va"])
    me_call = bl(f["me_hook_va"], cave_va)

    listing = (
        check_words([sp_branch], f["sp_va"])
        + check_words([me_call], f["me_hook_va"])
        + check_words(words, cave_va)
    )
    if verbose:
        print("\n".join("    " + line for line in listing))

    if check_only:
        print(
            f"  Would patch Friend Points (+10 FP with friend unit in all modes: "
            f"special {f['sp_va']:#x} -> {f['rm_va']:#x}, "
            f"normal {f['me_hook_va']:#x} -> cave {cave_va:#x} [{len(words)} insns])"
        )
        return

    struct.pack_into("<I", data, f["sp_off"], sp_branch)
    struct.pack_into("<I", data, f["me_hook_off"], me_call)
    struct.pack_into(f"<{len(words)}I", data, cave, *words)
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])
    lib.write_bytes(bytes(data))
    print(
        f"  Patched libgame.so: Friend Points (+10 FP with friend unit in all modes, "
        f"sites {f['sp_va']:#x} & {f['me_hook_va']:#x}, cave {cave_va:#x})"
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patch would apply")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, check_only=args.check, verbose=args.verbose)


if __name__ == "__main__":
    main()
