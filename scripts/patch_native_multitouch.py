#!/usr/bin/env python3
"""Multi-touch in battle: patch inside libgame.so (game client).

The game follows one finger; InterfaceLayer drops every other finger unless a scene asks for "multi tap", and the
battle code can only follow one unit at a time. This patch gives the other fingers a meaning in battle only:

  - An extra finger that lands on a unit's panel launches that unit at once, without waiting for the lift.
  - At the same moment the first finger's unit is launched too, if it is still waiting for its lift. (A single finger
    has to wait: until it lifts, the game can't tell a tap from a swipe or a long press.) A first finger that has
    already travelled as far as a swipe is left alone.
  - Lifting, moving or cancelling an extra finger does nothing, so a cancelled touch can't lose a launch.
  - Extra fingers anywhere else on the screen are ignored, as before.

Repeat needs no change: the game already stores the frame each unit was launched in.

No fixed addresses: places are found through exported symbols and exact instructions, and every object offset used
below is checked against the game's own code. The build stops if anything differs.

Called by scripts/build_release.py. Standalone:
  python3 scripts/patch_native_multitouch.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (Asm, SP, add_imm, b, check_words, cmp_imm, cmp_reg, csel, cstring, ldp_off, ldr_x,
                                load_addr, mov_reg, movz, plt_stub, program_headers, ret, section_table, server_segment,
                                stp_off, str_x, sub_imm)

LAYER = "_ZN14InterfaceLayer14onTouches{}ERKNSt6__ndk16vectorIPN7cocos2d5TouchENS0_9allocatorIS4_EEEEPNS2_5EventE"
TOUCH_ARGS = "EPN7cocos2d5TouchEPNS0_5EventE"
HIT_TEST = "_ZN9BaseScene13isTouchObjectEiPN7cocos2d5TouchEffffb"
PANEL_TAG, PANELS = 0x64, 6                     # layout ids of the six unit panels

# InterfaceLayer
LAYER_SCENE, LAYER_MULTI, LAYER_INFOS = 0x320, 0x330, 0x390
# TouchInfo: the "finger was lifted" mark, which also stops the long-press timer
INFO_LIFTED = 0x32
# cocos2d::Touch: current position (two floats)
TOUCH_POINT = 0x34
DISTANCE = "_ZNK9TouchInfo11getDistanceEv"      # how far a finger has travelled
SWIPE = 0x42A00000                              # 80.0, the game's own limit between a tap and a swipe
# BattleScene
SCENE_MANAGER, SCENE_POINT, SCENE_FLAG = 0x5F8, 0x5D8, 0x5E0
# MissionBattleManager: press position (two copies), long-press flag, moved flag, pressed flag, pressed unit
MGR_POINT, MGR_POINT2, MGR_HELD, MGR_MOVED, MGR_PRESSED, MGR_UNIT = 0x388, 0x390, 0x398, 0x399, 0x548, 0x678


def stop(why: str):
    sys.exit(f"Multi-touch patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the touch code.")


def ldrb(rt, rn, off): assert 0 <= off < 4096; return 0x39400000 | off << 10 | rn << 5 | rt
def strb(rt, rn, off): assert 0 <= off < 4096; return 0x39000000 | off << 10 | rn << 5 | rt
def ldur_x(rt, rn, off): assert 0 <= off < 256; return 0xF8400000 | off << 12 | rn << 5 | rt
def stur_x(rt, rn, off): assert 0 <= off < 256; return 0xF8000000 | off << 12 | rn << 5 | rt
def fmov_zero(sd): return 0x1E2703E0 | sd
def fmov_w(sd, wn): return 0x1E270000 | wn << 5 | sd
def fcmp(sn, sm): return 0x1E202000 | sm << 16 | sn << 5
def movz_high(rd, imm): return 0x52A00000 | imm << 5 | rd   # mov wd, #imm << 16
def blr(rn): return 0xD63F0000 | rn << 5
def low_bit(rd, rn): return 0x12000000 | rn << 5 | rd   # and wd, wn, #1


def all_symbols(data: bytes) -> dict:
    """{name: (virtual address, size)} for everything the library exports."""
    sections = section_table(data)
    dynsym = next(s for s in sections if s[1] == 11)
    names, out = sections[dynsym[6]][4], {}
    for i in range(dynsym[5] // 24):
        name, _, _, shndx, value, size = struct.unpack_from("<IBBHQQ", data, dynsym[4] + i * 24)
        if shndx and value:
            out[cstring(data, names + name)] = (value, size)
    return out


class Game:
    def __init__(self, data: bytes):
        self.data, self.symbols = data, all_symbols(data)
        self.loads = [p for p in program_headers(data) if p["type"] == 1]

    def offset(self, va: int) -> int:
        for p in self.loads:
            if p["vaddr"] <= va < p["vaddr"] + p["filesz"]:
                return va - p["vaddr"] + p["offset"]
        stop(f"address {va:#x} is not in the file")

    def symbol(self, name: str) -> tuple:
        if name not in self.symbols:
            stop(f"{name} not found")
        return self.symbols[name]

    def words(self, name: str) -> tuple:
        va, size = self.symbol(name)
        return struct.unpack_from(f"<{size // 4}I", self.data, self.offset(va))

    def expect(self, name: str, *wanted: int) -> None:
        have = self.words(name)
        for w in wanted:
            if w not in have:
                stop(f"{name} no longer contains {check_words([w], 0)[0][3:]!r}")

    def slot(self, table: str, function: str) -> int:
        """Offset of a virtual function in a class's table (relative to the object's table pointer)."""
        va, size = self.symbol(table)
        target = self.symbol(function)[0]
        hits = []
        for s in section_table(self.data):
            if s[1] != 4:                       # SHT_RELA
                continue
            symtab = section_table(self.data)[s[6]] if s[6] else None
            for where, info, addend in struct.iter_unpack("<QQq", self.data[s[4]:s[4] + s[5]]):
                if not va + 16 <= where < va + size:
                    continue
                value = addend
                if info >> 32 and symtab:
                    value += struct.unpack_from("<Q", self.data, symtab[4] + (info >> 32) * 24 + 8)[0]
                if value == target:
                    hits.append(where - va - 16)
        if len(set(hits)) != 1:
            stop(f"{function} is in {table} {len(set(hits))} times")
        return hits[0]


def skip_branch(game: Game, event: str) -> dict:
    """The place in onTouches<event> that drops an extra finger: ldrb w10, [x21, #multi] ; mov x23, x8 ; cbz w10, next
    (onTouchesBegan uses w9 and x28)."""
    name = LAYER.format(event)
    va, _ = game.symbol(name)
    words = game.words(name)
    flag, keep = (9, 28) if event == "Began" else (10, 23)
    hits = [i for i in range(len(words) - 2) if words[i] == ldrb(flag, 21, LAYER_MULTI)
            and words[i + 1] == mov_reg(keep, 8) and words[i + 2] & 0xFF00001F == 0x34000000 | flag]
    if len(hits) != 1:
        stop(f"expected 1 place that drops extra fingers in onTouches{event}, found {len(hits)}")
    at = va + 4 * (hits[0] + 2)
    imm = (words[hits[0] + 2] >> 5) & 0x7FFFF
    return {"at": at, "resume": at + 4, "next": at + 4 * (imm - (1 << 19) if imm >> 18 else imm), "flag": flag,
            "last": keep, "touch": 24 if event == "Began" else 25}


def find(data: bytes) -> dict:
    game = Game(data)
    f = {e: skip_branch(game, e) for e in ("Began", "Moved", "Ended")}
    began, ended = f"_ZN11BattleScene10touchBegan{TOUCH_ARGS}", f"_ZN11BattleScene10touchEnded{TOUCH_ARGS}"
    child = f"_ZN20MissionBattleManager15touchBeganChild{TOUCH_ARGS}"
    # every offset used by the new code, as the game's own code uses it
    game.expect(LAYER.format("Ended"), ldr_x(0, 0, LAYER_SCENE), ldr_x(8, 21, LAYER_INFOS), ldr_x(8, 8, 0x10),
                0xB940010A, strb(9, 26, INFO_LIFTED), mov_reg(19, 2))
    game.expect(LAYER.format("Began"), stp_off(20, 19, SP, 0), mov_reg(19, 2))      # the event is kept at [sp, #8]
    game.expect(f"_ZN20MissionBattleManager15touchMovedChild{TOUCH_ARGS}", movz_high(8, SWIPE >> 16))
    game.expect("_ZN14InterfaceLayer9checkHoldEv", ldrb(8, 23, INFO_LIFTED))
    game.expect("_ZNK7cocos2d5Touch17getLocationInViewEv", ldur_x(9, 0, TOUCH_POINT))
    game.expect(began, ldr_x(0, 0, SCENE_MANAGER), str_x(8, 19, SCENE_POINT))
    game.expect(ended, strb(31, 19, SCENE_FLAG))
    game.expect(child, strb(9, 0, MGR_PRESSED), str_x(8, 19, MGR_POINT), str_x(8, 19, MGR_POINT2),
                str_x(23, 19, MGR_UNIT), add_imm(1, 21, PANEL_TAG) & ~0x80000000, 0x71001ABF)  # add w1, w21 ; cmp w21, #6
    game.expect(f"_ZN20MissionBattleManager15touchMovedChild{TOUCH_ARGS}", strb(31, 19, MGR_HELD),
                strb(8, 19, MGR_MOVED))
    game.expect("_ZN13BattleManager6onHoldEPK9TouchInfo", strb(8, 0, MGR_HELD))
    f.update(began=game.slot("_ZTV11BattleScene", began), ended=game.slot("_ZTV11BattleScene", ended),
             base=game.symbol("_ZTI9BaseScene")[0], battle=game.symbol("_ZTI11BattleScene")[0],
             cast=plt_stub(data, "__dynamic_cast"), hit=plt_stub(data, HIT_TEST), distance=plt_stub(data, DISTANCE),
             offset=game.offset)
    return f


def build_code(base: int, f: dict) -> tuple:
    a = Asm(base)

    # battle(x0 = layer) -> x0 = the scene if it is a battle, else 0
    a.label("battle")
    a.emit(ldr_x(0, 0, LAYER_SCENE)); a.branch("cbz", "no_scene", 0)
    a.emit(*load_addr(a.pc(), 1, f["base"]))
    a.emit(*load_addr(a.pc(), 2, f["battle"]))
    a.emit(movz(3, 0)); a.tail(f["cast"])
    a.label("no_scene")
    a.emit(ret())

    # on_panel(x0 = scene, x1 = touch) -> x0 = 1 if the finger is on one of the unit panels, else 0
    a.label("on_panel")
    a.emit(sub_imm(SP, SP, 0x30), stp_off(29, 30, SP, 0x20), add_imm(29, SP, 0x20), stp_off(19, 20, SP, 0),
           str_x(21, SP, 0x10), mov_reg(19, 0), mov_reg(20, 1), movz(21, PANEL_TAG))
    a.label("panel")
    a.emit(mov_reg(0, 19), mov_reg(1, 21), mov_reg(2, 20), movz(3, 1), *(fmov_zero(n) for n in range(4)))
    a.call(f["hit"])
    a.emit(low_bit(0, 0), add_imm(21, 21, 1), cmp_imm(0, 0)); a.branch("b.cond", "panel_done", "ne")
    a.emit(cmp_imm(21, PANEL_TAG + PANELS)); a.branch("b.cond", "panel", "ne")
    a.label("panel_done")
    a.emit(ldp_off(19, 20, SP, 0), ldr_x(21, SP, 0x10), ldp_off(29, 30, SP, 0x20), add_imm(SP, SP, 0x30), ret())

    # tap(x0 = layer, x1 = touch, x2 = event): an extra finger landed. x19 scene, x20 touch, x21 event, x22 manager,
    # x23 layer; [sp] keeps the finger's own position
    a.label("tap")
    a.emit(sub_imm(SP, SP, 0x80), stp_off(29, 30, SP, 0x70), add_imm(29, SP, 0x70), stp_off(19, 20, SP, 0x50),
           stp_off(21, 22, SP, 0x60), str_x(23, SP, 0x40), mov_reg(23, 0), mov_reg(20, 1), mov_reg(21, 2))
    a.branch("bl", "battle", None); a.branch("cbz", "tap_done", 0)
    a.emit(mov_reg(19, 0), ldr_x(22, 19, SCENE_MANAGER)); a.branch("cbz", "tap_done", 22)
    a.emit(mov_reg(0, 19), mov_reg(1, 20)); a.branch("bl", "on_panel", None); a.branch("cbz", "tap_done", 0)
    a.emit(ldur_x(8, 20, TOUCH_POINT), str_x(8, SP, 0))

    # the first finger: still pressed, on a unit, not held long, not a swipe -> launch its unit now
    a.emit(ldrb(8, 22, MGR_PRESSED)); a.branch("cbz", "second", 8)
    a.emit(ldr_x(8, 22, MGR_UNIT)); a.branch("cbz", "second", 8)
    a.emit(ldrb(8, 22, MGR_HELD), cmp_imm(8, 0)); a.branch("b.cond", "second", "ne")
    a.emit(ldr_x(8, 23, LAYER_INFOS)); a.branch("cbz", "second", 8)
    a.emit(ldr_x(9, 8, 0)); a.branch("cbz", "second", 9)
    a.emit(ldr_x(8, 8, 0x10), ldr_x(23, 8, 0)); a.branch("cbz", "second", 23)
    a.emit(mov_reg(0, 23)); a.call(f["distance"])
    a.emit(movz_high(8, SWIPE >> 16), fmov_w(1, 8), fcmp(0, 1)); a.branch("b.cond", "second", "ge")
    a.emit(movz(9, 1), strb(9, 23, INFO_LIFTED))        # no long press for this finger any more
    a.emit(ldr_x(8, 22, MGR_POINT), stur_x(8, 20, TOUCH_POINT))
    a.emit(ldr_x(8, 19, 0), ldr_x(8, 8, f["ended"]), mov_reg(0, 19), mov_reg(1, 20), mov_reg(2, 21), blr(8))
    a.emit(ldr_x(8, SP, 0), stur_x(8, 20, TOUCH_POINT))

    # this finger: press and lift in one go; whatever the first finger still has pending is put back after
    a.label("second")
    whole = [(19, SCENE_POINT, 0x08), (22, MGR_POINT, 0x10), (22, MGR_POINT2, 0x18), (22, MGR_UNIT, 0x20)]
    bytes_ = [(19, SCENE_FLAG, 0x28), (22, MGR_MOVED, 0x29), (22, MGR_PRESSED, 0x2A)]
    for obj, off, at in whole:
        a.emit(ldr_x(8, obj, off), str_x(8, SP, at))
    for obj, off, at in bytes_:
        a.emit(ldrb(8, obj, off), strb(8, SP, at))
    a.emit(strb(31, 22, MGR_HELD))
    for step in ("began", "ended"):
        a.emit(ldr_x(8, 19, 0), ldr_x(8, 8, f[step]), mov_reg(0, 19), mov_reg(1, 20), mov_reg(2, 21), blr(8))
    for obj, off, at in whole:
        a.emit(ldr_x(8, SP, at), str_x(8, obj, off))
    for obj, off, at in bytes_:
        a.emit(ldrb(8, SP, at), strb(8, obj, off))
    a.label("tap_done")
    a.emit(ldp_off(19, 20, SP, 0x50), ldp_off(21, 22, SP, 0x60), ldr_x(23, SP, 0x40), ldp_off(29, 30, SP, 0x70),
           add_imm(SP, SP, 0x80), ret())

    # Where the game drops a finger: x21 = layer, x22 = first finger of this event.
    # When the event's first entry is an extra finger, x22 must not keep it: the game would hand it to the battle.
    for event, routine in (("Began", "tap"), ("Moved", None), ("Ended", None)):
        s = f[event]
        a.label(event)
        a.emit(low_bit(s["flag"], s["flag"])); a.branch("cbz", f"{event}_extra", s["flag"])
        a.tail(s["resume"])
        a.label(f"{event}_extra")
        a.emit(cmp_reg(22, s["touch"]), csel(22, 31, 22, "eq"))
        if routine:
            a.emit(mov_reg(0, 21), mov_reg(1, s["touch"]), ldr_x(2, SP, 8))
            a.branch("bl", routine, None)
            a.emit(mov_reg(8, s["last"]))       # the loop expects x8 to be unchanged
        a.tail(s["next"])
    code, _ = a.finish()
    return code, {e: a.labels[e] for e in ("Began", "Moved", "Ended")}


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    seg = server_segment(bytes(data))
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words, entry = build_code(cave_va, f)
    end = cave + 4 * len(words)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")
    edits = [(f[e]["at"], b(f[e]["at"], entry[e])) for e in entry]
    listing = [line for at, w in edits for line in check_words([w], at)] + check_words(words, cave_va)
    if verbose:
        print("\n".join("    " + line for line in listing))
    where = ", ".join(f"{at:#x}" for at, _ in edits)
    if check_only:
        print(f"  Would patch multi-touch in battle: sites {where}, new code at {cave_va:#x} ({len(words)} instructions)")
        return
    for at, w in edits:
        struct.pack_into("<I", data, f["offset"](at), w)
    struct.pack_into(f"<{len(words)}I", data, cave, *words)
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: multi-touch in battle (sites {where})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patch would go")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
