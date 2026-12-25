#!/usr/bin/env python3
"""Runs the game's own chain code, original and patched, in a CPU emulator and compares the results.

  pip install unicorn
  python3 scripts/test_chain_rules.py path/to/unpatched/libgame.so

Only the chain block runs. The functions it calls (passives, sounds, damage text...) are replaced by simple
stand-ins, so this checks the chain rules, not the rest of a battle. The library itself is not changed.
"""
import random
import struct
import sys
import tempfile
from pathlib import Path

from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_MODE_ARM, UC_PROT_ALL, Uc
from unicorn import arm64_const as A

import patch_chain_rules as patch

HEAP, STACK, STUB = 0x10000000, 0x20000000, 0x30000000
TARGET, HIT, PASSIVE, VTABLE, BUFFS, LISTS, MAP, STRINGS = (HEAP + i * 0x4000 for i in range(8))
UNITS = HEAP + 0x40000
MASK = (1 << 64) - 1
X = [getattr(A, f"UC_ARM64_REG_X{i}") for i in range(31)]


class Game:
    """One unit being hit. hit() plays one hit and returns (chain count, bonus % the hit got, spark, elements)."""

    def __init__(self, lib: Path, player_side=False, self_chain=False):
        data = lib.read_bytes()
        self.uc = uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        segments = patch.load_segments(data)
        uc.mem_map(0, (max(s["vaddr"] + s["memsz"] for s in segments) + 0xFFFF) & ~0xFFFF, UC_PROT_ALL)
        for s in segments:
            uc.mem_write(s["vaddr"], data[s["offset"]:s["offset"] + s["filesz"]])
        for base in (HEAP, STACK, STUB):
            uc.mem_map(base, 0x100000, UC_PROT_ALL)
        self.block = patch.find_block(data, segments)
        seg = max((s for s in segments if s["exec"]), key=lambda s: s["offset"])
        self.server = (seg["vaddr"], seg["vaddr"] + seg["filesz"])
        self.player_side, self.self_chain = player_side, self_chain
        for i in range(0, 0x1800, 8):                         # every virtual function is its own stub address
            self.w64(VTABLE + i, STUB + i)
        for obj in (TARGET, HIT, *(UNITS + i * 0x2000 for i in range(8))):
            self.w64(obj, VTABLE)
            self.w64(obj + 0x5F0, PASSIVE) if obj != HIT else None
        self.w64(BUFFS + 0x30, LISTS)                         # list of self-chain buffs
        self.w32(LISTS, 1 if self_chain else 0)
        self.w64(LISTS + 0x10, LISTS + 0x100)
        self.w64(LISTS + 0x100, BUFFS)
        self.last_elements = ()
        uc.hook_add(UC_HOOK_CODE, self.step)

    def w32(self, at, v): self.uc.mem_write(at, struct.pack("<I", v & 0xFFFFFFFF))
    def w64(self, at, v): self.uc.mem_write(at, struct.pack("<Q", v & MASK))
    def r32(self, at): return struct.unpack("<i", self.uc.mem_read(at, 4))[0]
    def x(self, i): return self.uc.reg_read(X[i])
    def sp(self): return self.uc.reg_read(A.UC_ARM64_REG_SP)

    def step(self, uc, pc, size, _):
        """Skips every call and gives back what the stand-in returns."""
        w = struct.unpack("<I", uc.mem_read(pc, 4))[0]
        if w & 0xFC000000 == 0x94000000:
            off = pc - self.block
            result = self.direct(off)
        elif w & 0xFFFFFC1F == 0xD63F0000:
            result = self.virtual(self.x((w >> 5) & 31) - STUB)
        else:
            return
        for i in range(1, 18):                                # a real call may leave anything in these
            uc.reg_write(X[i], 0xDEAD0000 + i)
        uc.reg_write(X[0], result & MASK)
        uc.reg_write(A.UC_ARM64_REG_PC, pc + 4)

    def virtual(self, slot):
        if slot == patch.GET_TYPE:
            assert self.x(0) == TARGET, "getType() called on something else"
            return 1 if self.player_side else 2
        if slot == 0xF20:
            return BUFFS
        return 0

    def direct(self, off):
        d = self.uc.reg_read
        if off in ACTION_UNIT:
            return UNITS + self.attacker * 0x2000
        if off == 0x54:                                       # getObjectListWithBuffID
            return BUFFS
        if off == 0xCC:                                       # checkChainCntAddSkill
            return 1
        if off == 0xF0:                                       # the self-chain buff's extra count
            return 1
        if off in (0x278, 0x394, 0x5E4):                      # getAppliedSpecialResistValue: no resistance
            return self.x(2)
        if off == 0x228:                                      # last hit's elements = ""
            self.last_elements = ()
        if off == 0x28C:                                      # setSparkChainEffect
            self.spark = True
        if off == 0x2B4:                                      # parseList(last hit's elements) -> 8 flags
            for e in range(8):
                self.w64(STRINGS + 24 * e, e + 1 in self.last_elements)
            at, n = self.x(8), 8 if self.last_elements else 0
            for i, v in enumerate((STRINGS, STRINGS + 24 * n, STRINGS + 24 * n) if n else (0, 0, 0)):
                self.w64(at + 8 * i, v)
        if off == 0x368:                                      # StrToInt
            return self.r32(self.x(0))
        if off == 0x380:                                      # isElement
            return self.x(1) in self.elements
        if off == 0x3B8:                                      # push_back: only the count matters here
            self.shared += 1
        if off == 0x640:                                      # damage * bonus %
            self.bonus = int(d(A.UC_ARM64_REG_S1) and struct.unpack("<f", struct.pack("<I", d(A.UC_ARM64_REG_S1)))[0])
        if off == 0x684:                                      # setChainEffect(count, shared elements)
            self.shown = self.x(1) & 0xFFFFFFFF
            fp = d(A.UC_ARM64_REG_FP)
            begin, end = struct.unpack("<QQ", self.uc.mem_read(fp - 0x88, 16))
            assert begin == end or self.shared, "shared-element list is not empty"
        return 0

    def hit(self, attacker, frame, elements=()):
        self.attacker, self.elements = attacker, elements
        self.bonus = self.shown = self.shared = 0
        self.spark = False
        uc = self.uc
        self.w32(TARGET + patch.FRAME, frame)
        sp = STACK + 0x80000
        uc.mem_write(sp, b"\xCC" * 0x1A0)
        uc.reg_write(A.UC_ARM64_REG_SP, sp)
        uc.reg_write(A.UC_ARM64_REG_FP, sp + 0x1A0)
        keep = {19: HIT, 28: TARGET, 21: 0x1234, 27: TARGET + patch.CHAIN_COUNT, 22: 1, 23: 1000, 24: 7, 25: 9, 26: 11}
        for r, v in keep.items():
            uc.reg_write(X[r], v)
        for at, v in ((0x30, TARGET + patch.CHAIN_COUNT), (0x48, 1000), (0x50, TARGET), (0x58, HIT)):
            self.w64(sp + at, v)
        uc.emu_start(self.block, self.block + patch.BLOCK_SIZE, count=20000)
        assert uc.reg_read(A.UC_ARM64_REG_PC) == self.block + patch.BLOCK_SIZE, "did not reach the end"
        assert (self.x(19), self.x(28), self.sp()) == (HIT, TARGET, sp), "registers were not kept"
        assert self.r32(TARGET + patch.LAST_FRAME) == frame
        self.last_elements = elements
        return self.r32(TARGET + patch.CHAIN_COUNT), self.bonus, self.spark, self.shared


# offsets of the calls to DamageData::getActionUnit
ACTION_UNIT = {0x40, 0x130, 0x15C, 0x1FC, 0x3D8, 0x404, 0x418, 0x490, 0x4FC, 0x560, 0x578, 0x5A0, 0x76C}


def play(lib, hits, **options):
    game = Game(lib, **options)
    return [game.hit(*h) for h in hits]


def main():
    original = Path(sys.argv[1])
    with tempfile.TemporaryDirectory() as tmp:
        libs = {"original": original}
        for name, rules in (("both", (True, True)), ("same", (True, False)), ("spark", (False, True))):
            libs[name] = Path(tmp) / f"{name}.so"
            libs[name].write_bytes(original.read_bytes())
            patch.apply(libs[name], *rules)
        failed = 0

        def check(title, hits, expect, options=None):
            nonlocal failed
            for names, want in expect.items():
                for name in names.split():
                    got = play(libs[name], hits, **(options or {}))
                    got = [(c, b, "spark" if s else "", e) for c, b, s, e in got]
                    ok = got == want
                    failed += not ok
                    print(f"  {'ok  ' if ok else 'FAIL'} {title} [{name}]" + ("" if ok else f"\n       got  {got}\n       want {want}"))

        # each result: chain count, bonus % the hit got, spark, shared elements
        AB = [(0, 100), (1, 105)]
        start = [(0, 0, "", 0), (1, 10, "", 0)]
        check("two units, normal chain", AB + [(0, 110), (1, 115)],
              {"original both same spark": start + [(2, 20, "", 0), (3, 30, "", 0)]})
        check("same unit twice, then the other", AB + [(1, 110), (0, 115)],
              {"original spark": start + [(0, 0, "", 0), (1, 10, "", 0)],
               "both same": start + [(1, 10, "", 0), (2, 20, "", 0)]})
        check("same unit twice with the same element", [(0, 100, (1,)), (1, 105, (1,)), (1, 110, (1,)), (0, 115, (1,))],
              {"original": [(0, 0, "", 0), (1, 30, "", 1), (0, 0, "", 0), (1, 30, "", 1)],
               "both": [(0, 0, "", 0), (1, 30, "", 1), (1, 30, "", 0), (2, 60, "", 1)]})
        check("one unit alone never chains", [(0, 100), (0, 105), (0, 110)],
              {"original both same spark": [(0, 0, "", 0)] * 3})
        check("spark on the same frame", [(0, 100), (1, 100)],
              {"original both same spark": [(0, 0, "", 0), (1, 40, "spark", 0)]})
        check("spark one frame apart", [(0, 100), (1, 101)],
              {"original same": start, "both spark": [(0, 0, "", 0), (1, 40, "spark", 0)]})
        check("no spark two frames apart", [(0, 100), (1, 102)], {"original both same spark": start})
        check("20 frames apart still chains", [(0, 100), (1, 120)], {"original both same spark": start})
        check("21 frames apart does not", AB + [(0, 126), (0, 147)],
              {"original both same spark": start + [(0, 0, "", 0), (0, 0, "", 0)]})
        check("the 300% cap still holds", [(i % 2, 100 + i) for i in range(12)],
              {"both spark": [(i, min(300, 40 * i), "spark" if i else "", 0) for i in range(12)]})
        check("self-chain buff still raises it", [(0, 100), (0, 105), (0, 110)],
              {"original both same spark": [(0, 0, "", 0), (1, 10, "", 0), (2, 20, "", 0)]}, {"self_chain": True})
        check("hits on the player's unit: unchanged", AB + [(1, 110), (0, 111)],
              {"original both same spark": start + [(0, 0, "", 0), (1, 10, "", 0)]}, {"player_side": True})

        # long random fights: on the player's side nothing may change; on enemies the rules must match the model
        rnd, before = random.Random(7), failed
        for n in range(20):
            t, hits = 100, []
            for _ in range(60):
                t += rnd.choice((0, 0, 1, 1, 2, 5, 9, 20, 21, 30))
                hits.append((rnd.randrange(3), t, tuple(e for e in (1, 5, 8) if rnd.random() < .3)))
            a, b = (play(libs[k], hits, player_side=True) for k in ("original", "both"))
            failed += a != b
            for name in libs:
                failed += play(libs[name], hits) != model(hits, name in ("both", "same"), name in ("both", "spark"))
        print(f"  {'ok  ' if failed == before else 'FAIL'} 20 random fights of 60 hits, on each side")
    sys.exit(f"{failed} checks failed" if failed else 0)


def model(hits, same_unit, spark):
    """The chain rules in plain Python."""
    count = bonus = last_frame = 0
    last_unit, last_elements, out = None, (), []
    for unit, frame, elements in hits:
        in_time = last_frame >= 1 and frame - last_frame <= 20
        keeps = same_unit and in_time and unit == last_unit and count >= 1
        sparked, shared = False, 0
        if in_time and unit != last_unit:
            sparked = frame - last_frame <= (1 if spark else 0)
            shared = len(set(elements) & set(last_elements))
            count += 1
            bonus += 10 + 30 * sparked + 20 * shared
        elif not keeps:
            count = bonus = 0
        out.append((count, min(300, bonus), sparked, shared))
        last_unit, last_frame, last_elements = unit, frame, elements
    return out


if __name__ == "__main__":
    main()
