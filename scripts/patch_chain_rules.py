#!/usr/bin/env python3
"""Two optional chain rules for hits on enemies, patched into a decoded APK's libgame.so (arm64).

  --same-unit   Two hits in a row from the same unit no longer break a running chain. The second hit gets the
                chain's current bonus without raising it. One unit alone still can't start a chain.
  --spark       Two units spark when their hits land on the same frame or one frame apart (was: same frame only).

With neither option, both are applied. Hits on the player's own units keep the original rules, so bosses gain
nothing. docs/chain-rules.md explains the original rules and the change.

  python3 scripts/patch_chain_rules.py path/to/lib/arm64-v8a/libgame.so [--same-unit] [--spark] [--check]

Standard library only. No fixed addresses: the chain code is found by its instructions, and the whole block is
compared with the version this was written for. If anything differs, nothing is written.
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

# The chain block, as byte offsets from BLOCK_START (ldr w8, [x28, #0xf0c]: the frame of the last hit).
SAME_UNIT = 0x208    # b.ne <chain goes on>: last attacker compared with this one; falls through to the reset
RESET = 0x20C        # chain count and bonus back to 0
GOES_ON = 0x488      # normal path: raise the count, then spark and elements
SPARK = 0x24C        # cmp w8, #1 ; b.lt: always false once a chain is running, so the spot is free to use
NO_SPARK, IS_SPARK = 0x260, 0x26C
APPLY_BONUS = 0x3CC  # the hit's damage gets the current bonus
BLOCK_SIZE = 0x774
BLOCK_SHA256 = "d1c7950d20eae5338ac73e7a99e58172a1dbb3d91bb9196f40d9200ac1aae287"

# BattleUnit fields and virtual functions
CHAIN_COUNT, LAST_FRAME, FRAME = 0x94C, 0xF0C, 0xF30
GET_TYPE = 0x8B0     # vtable offset of getType(): 1 = the player's side, 2 = enemies and arena rivals

EQ, NE, LT, LE = 0, 1, 11, 13


def stop(why: str):
    sys.exit(f"Chain rules patch: {why} Nothing was written.")


# ---- ELF and code matching ----------------------------------------------------------------------------------

def load_segments(data: bytes) -> list:
    if data[:4] != b"\x7fELF" or data[4] != 2 or struct.unpack_from("<H", data, 18)[0] != 183:
        stop("this is not a 64-bit ARM library.")
    phoff, = struct.unpack_from("<Q", data, 0x20)
    size, count = struct.unpack_from("<HH", data, 0x36)
    out = []
    for at in range(phoff, phoff + size * count, size):
        kind, flags, offset, vaddr, _, filesz, memsz, _ = struct.unpack_from("<IIQQQQQQ", data, at)
        if kind == 1:
            out.append({"at": at, "exec": flags & 1, "offset": offset, "vaddr": vaddr, "filesz": filesz, "memsz": memsz})
    return out


def fingerprint(words: tuple) -> str:
    """SHA-256 of the block with addresses that move between builds blanked out (calls, and adrp + add pairs)."""
    out, pages = [], set()
    for w in words:
        if w & 0xFC000000 == 0x94000000:                             # bl
            w &= 0xFC000000
        elif w & 0x9F000000 == 0x90000000:                           # adrp
            pages.add(w & 31)
            w &= 0x9F00001F
        elif w & 0xFFC00000 == 0x91000000 and (w >> 5) & 31 in pages and w & 31 == (w >> 5) & 31:
            pages.discard(w & 31)                                    # add xN, xN, #low bits
            w &= 0xFFC003FF
        out.append(w)
    return hashlib.sha256(struct.pack(f"<{len(out)}I", *out)).hexdigest()


def find_block(data: bytes, segments: list) -> int:
    """Virtual address of the chain block."""
    # ldr w8, [x28, #0xf0c] ; str x21, [sp, #0x40] ; mov x21, x28 ; cmp w8, #1
    start = struct.pack("<4I", 0xB94F0F88, 0xF90023F5, 0xAA1C03F5, 0x7100051F)
    hits = []
    for s in (s for s in segments if s["exec"]):
        at = data.find(start, s["offset"], s["offset"] + s["filesz"])
        while at >= 0:
            hits.append(at - s["offset"] + s["vaddr"])
            at = data.find(start, at + 4, s["offset"] + s["filesz"])
    if len(hits) != 1:
        stop(f"expected the chain code once, found it {len(hits)} times.")
    return hits[0]


# ---- AArch64 encoding ---------------------------------------------------------------------------------------

def branch(pc, target): return 0x14000000 | ((target - pc) >> 2) & 0x3FFFFFF
def branch_if(pc, cond, target): return 0x54000000 | (((target - pc) >> 2) & 0x7FFFF) << 5 | cond
def ldr_w(rt, rn, off): return 0xB9400000 | (off // 4) << 10 | rn << 5 | rt
def ldr_x(rt, rn, off): return 0xF9400000 | (off // 8) << 10 | rn << 5 | rt
def str_x(rt, rn, off): return 0xF9000000 | (off // 8) << 10 | rn << 5 | rt
def str_w(rt, rn, off): return 0xB9000000 | (off // 4) << 10 | rn << 5 | rt
def stur_x(rt, rn, off): return 0xF8000000 | (off & 0x1FF) << 12 | rn << 5 | rt
def cmp_w(rn, imm): return 0x7100001F | imm << 10 | rn << 5
def cmp_ww(rn, rm): return 0x6B00001F | rm << 16 | rn << 5
def add_w(rd, rn, imm): return 0x11000000 | imm << 10 | rn << 5 | rd
def mov_x(rd, rm): return 0xAA0003E0 | rm << 16 | rd
def mov_w(rd, rm): return 0x2A0003E0 | rm << 16 | rd
def blr(rn): return 0xD63F0000 | rn << 5


FP, SP, ZR = 29, 31, 31


def is_player_side(target: int) -> list:
    """w0 == 1 (flags set) if the unit being hit is on the player's side."""
    return [mov_x(0, target), ldr_x(8, 0, 0), ldr_x(8, 8, GET_TYPE), blr(8), cmp_w(0, 1)]


def same_unit_code(pc: int, block: int) -> list:
    """Entered with the flags of "last attacker == this attacker"; x21 = the unit being hit."""
    code = []

    def emit(*words): code.extend(words)
    def go(target): emit(branch(pc + 4 * len(code), block + target))
    def go_if(cond, target):  # b.cond only reaches 1 MB: skip over a plain branch instead
        emit(branch_if(0, cond ^ 1, 8))
        go(target)

    go_if(NE, GOES_ON)                                        # another unit: unchanged
    emit(ldr_w(8, 21, CHAIN_COUNT), cmp_w(8, 1))
    go_if(LT, RESET)                                          # no chain running: unchanged
    emit(*is_player_side(21))
    go_if(EQ, RESET)                                          # the player's unit is being hit: unchanged
    emit(mov_x(28, 21),                                       # the registers APPLY_BONUS expects
         ldr_x(19, SP, 0x58), ldr_x(27, SP, 0x30), ldr_x(21, SP, 0x40),
         stur_x(ZR, FP, -0x88), stur_x(ZR, FP, -0x80), stur_x(ZR, FP, -0x78),  # no shared elements
         str_w(ZR, SP, 0x38), mov_w(25, ZR), mov_w(26, ZR))   # no spark, no element bonus, normal hit sound
    go(APPLY_BONUS)
    return code


def spark_code(pc: int, block: int) -> list:
    """x28 = the unit being hit. Spark if frame <= last hit's frame (+ 1 for enemies)."""
    code = is_player_side(28) + [
        ldr_w(8, 28, LAST_FRAME),
        branch_if(0, EQ, 8),
        add_w(8, 8, 1),
        ldr_w(9, 28, FRAME),
        cmp_ww(9, 8),
        branch_if(0, LE, 8)]
    for target in (NO_SPARK, IS_SPARK):
        code.append(branch(pc + 4 * len(code), block + target))
    return code


# ---- patch --------------------------------------------------------------------------------------------------

def apply(lib: Path, same_unit: bool = True, spark: bool = True, check_only: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    segments = load_segments(data)
    block = find_block(bytes(data), segments)
    home = next(s for s in segments if s["vaddr"] <= block < s["vaddr"] + s["filesz"])
    at = block - home["vaddr"] + home["offset"]
    found = fingerprint(struct.unpack_from(f"<{BLOCK_SIZE // 4}I", data, at))
    if found != BLOCK_SHA256:
        stop("the chain code is not the version this was written for (already patched, or changed by an update).")

    # New code goes in the zero padding after the last executable segment, which grows to cover it.
    seg = max((s for s in segments if s["exec"]), key=lambda s: s["offset"])
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    to_va = seg["vaddr"] - seg["offset"]
    edits, code = [], []
    if same_unit:
        edits.append((SAME_UNIT, cave + to_va + 4 * len(code), "same unit keeps the chain"))
        code += same_unit_code(edits[-1][1], block)
    if spark:
        edits.append((SPARK, cave + to_va + 4 * len(code), "spark within one frame"))
        code += spark_code(edits[-1][1], block)
    end = cave + 4 * len(code)
    limits = [s["offset"] for s in segments if s["offset"] > seg["offset"]] + [len(data)]
    limits += [s["vaddr"] - to_va for s in segments if s["vaddr"] > seg["vaddr"]]
    if seg["filesz"] != seg["memsz"] or end > min(limits) or any(data[cave:end]):
        stop("there is no free space after the last code segment.")

    for where, target, name in edits:
        print(f"  {'Would patch' if check_only else 'Patched'} libgame.so: {name} "
              f"(at {block + where:#x}, new code at {target:#x})")
        struct.pack_into("<I", data, at + where, branch(block + where, target))
    if check_only:
        return
    struct.pack_into(f"<{len(code)}I", data, cave, *code)
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])
    lib.write_bytes(data)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so (changed in place)")
    ap.add_argument("--same-unit", action="store_true", help="only this rule, unless --spark is also given")
    ap.add_argument("--spark", action="store_true", help="only this rule, unless --same-unit is also given")
    ap.add_argument("--check", action="store_true", help="report where the patches would go; write nothing")
    a = ap.parse_args()
    both = not (a.same_unit or a.spark)
    apply(a.lib, a.same_unit or both, a.spark or both, a.check)


if __name__ == "__main__":
    main()
