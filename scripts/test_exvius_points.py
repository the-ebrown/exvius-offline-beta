#!/usr/bin/env python3
"""Runs the patched EXVIUS Points code in a CPU emulator and checks when rewards are paid and what is shown.

  pip install unicorn
  python3 scripts/test_exvius_points.py path/to/unpatched/libgame.so

Only the three changed spots run, not the mail or the screens. The library itself is not changed.
"""
import random
import shutil
import struct
import sys
import tempfile
from pathlib import Path

from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_MODE_ARM, UC_PROT_ALL, Uc
from unicorn import arm64_const as A

import patch_native_exvius_points as patch

STACK, FRAME = 0x20000000, 0x20008000
REWARDS = [1, 5, 10, 25, 50, 75, 100, 125, 150, 175, 200, 225, 250, 275, 300]
R = {f"x{i}": getattr(A, f"UC_ARM64_REG_X{i}") for i in range(31)}


class Points:
    def __init__(self, lib: Path, f: dict):
        data = lib.read_bytes()
        self.f, self.uc = f, Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        loads = [p for p in patch.program_headers(data) if p["type"] == 1]
        self.uc.mem_map(0, (max(p["vaddr"] + p["memsz"] for p in loads) + 0xFFFF) & ~0xFFFF, UC_PROT_ALL)
        for p in loads:
            self.uc.mem_write(p["vaddr"], data[p["offset"]:p["offset"] + p["filesz"]])
        self.uc.mem_map(STACK, 0x10000, UC_PROT_ALL)
        self.stops, self.at, self.total = set(), 0, 0
        self.uc.hook_add(UC_HOOK_CODE, self.step)

    def step(self, uc, pc, size, _):
        if pc in self.stops:
            self.at = pc
            uc.emu_stop()
        elif pc == self.f["total"]:            # stand-in for the function that reads the save
            uc.reg_write(R["x0"], self.total)
            uc.reg_write(A.UC_ARM64_REG_PC, uc.reg_read(R["x30"]))

    def run(self, start, stops, **regs):
        self.uc.reg_write(A.UC_ARM64_REG_SP, STACK + 0x4000)
        for name, value in regs.items():
            self.uc.reg_write(R[name], value)
        self.stops = set(stops)
        self.uc.emu_start(start, 0, count=200)
        assert self.at in stops
        return self.at

    def due(self, reward, old, new) -> bool:
        w = lambda at, v: self.uc.mem_write(at, struct.pack("<q", v))
        w(FRAME - 0x30, reward), w(STACK + 0x4060, old), w(STACK + 0x4050, new)
        pay = self.f["payout"] + 28
        return self.run(self.f["payout"], (pay, self.f["skip"]), x29=FRAME) == pay

    def shown(self, new, old=None) -> int:
        self.run(self.f["show"] + 8, (self.f["setter"],), x21=new, x22=old or 0, x24=int(old is not None))
        return self.uc.reg_read(R["x1"]) & 0xFFFFFFFF

    def page(self, total) -> int:
        self.total = total
        self.run(self.f["page"], (self.f["page"] + 4,))
        return self.uc.reg_read(R["x0"])


def main() -> None:
    source = Path(sys.argv[1])
    data = source.read_bytes()
    f = patch.find_sites(data, patch.server_segment(data))
    with tempfile.TemporaryDirectory() as tmp:
        lib = Path(tmp) / "libgame.so"
        shutil.copyfile(source, lib)
        patch.apply(lib)
        before, after = Points(source, f), Points(lib, f)

    rng, checks = random.Random(1), 0
    cases = [(o, o + g) for o in (0, 294, 295, 298, 299, 300, 301, 599, 600, 1783) for g in (0, 1, 5, 17, 100, 299)]
    cases += [(o, o + rng.randint(0, 299)) for o in (rng.randint(0, 50_000) for _ in range(150))]
    for old, new in cases:
        for reward in REWARDS:
            earned = any(old < reward + 300 * k <= new for k in range(new // 300 + 1))
            assert after.due(reward, old, new) == earned, (reward, old, new)
            assert before.due(reward, old, new) == (old < reward <= new)
            checks += 1
        assert after.page(new) == new % 300 and before.page(new) == new
        assert after.shown(new) == new % 300 and before.shown(new) == new
        assert after.shown(new, old) == old % 300 + new - old
        checks += 3
    total = 0
    paid = {r: 0 for r in REWARDS}
    while total < 3000:                          # ten rounds of 5,000 Lapis purchases
        for r in REWARDS:
            paid[r] += after.due(r, total, total + 5)
        total += 5
    assert set(paid.values()) == {10}, paid
    print(f"OK: {checks} checks; ten rounds of purchases paid every reward ten times. "
          "Before the patch nothing was paid after 300.")


if __name__ == "__main__":
    main()
