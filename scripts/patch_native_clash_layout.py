#!/usr/bin/env python3
"""Clash of Wills event screen: the End Season button, and Help in the top row. Patch inside libgame.so.

There are no other players offline, so the Ranking Details button becomes End Season: same place, new picture (data,
patch_clash_season_button.py), and a tap calls LocalGameBridge.clashSeason() in the app (java/com/exvius/local,
ClashSeason) instead of opening the rankings.
Help moves up next to Rewards and Home. The three are made smaller so they fit right of the title; the game derives the
area you can tap from a button's scale. The title bar on this screen moves left, so its tip ends before Help: the bar is
drawn in front of the buttons. Its text and the Back button stay, and other screens keep their bar.

No fixed addresses: places are found through exported symbols, layout names and button numbers, and the build stops if
anything differs. Called by scripts/build_release.py. Standalone, on a fresh decode:
  python3 scripts/patch_native_clash_layout.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (Asm, SP, add_imm, adrp, b, bl, check_words, ldp_off, ldr_x, mov_reg, movk, movz, plt_stub,
                                program_headers, ret, server_segment, stp_off, sub_imm)
from patch_native_multitouch import Game, blr, fmov_w

TITLE = "_ZN11TfaTopScene13initSubHeaderEv"
SET_TITLE = "_ZN9GameScene12setSubHeaderENSt6__ndk112basic_stringIcNS0_11char_traitsIcEENS0_9allocatorIcEEEEffiibb"
DRAW_TITLE = SET_TITLE.replace("12setSubHeaderE", "17setSubHeaderUiNewE") + "iS6_"
BAR = b"common_sub_header.png"
COMMON = "_ZN11TfaTopScene15setLayoutCommonEv"                # makes Rewards and Home
BANNER = "_ZN11TfaTopScene19setLayoutBannerInfoEv"            # makes Help
TAP = "_ZN11TfaTopScene10touchEndedEPN7cocos2d5TouchEPNS0_5EventE"
MAKE = "_ZN9GameScene30createSpriteButtonForBatchNodeEiffiP10GameSpriteS1_S1_S1_t"
IS_TAPPED = "_ZN9GameScene13isTouchButtonEiPN7cocos2d5TouchE"
OPEN_SCENE = "_ZN9GameScene22changeSceneWithSceneIDEi"
REWARDS_NO, HOME_NO, HELP_NO, RANKING_NO = 4, 5, 6, 7         # the game's own button numbers
HELP_PLACE, HOME_PLACE = b"tfa_boss_help_icon", b"home_icon"
JAVA_EXAMPLE = b"raidRefresh"                                 # a call to Java without arguments, as a pattern

# Three pictures at 82% with even gaps of 15, on the game's 640-wide screen.
SCALE = 0.82
# x now and x wanted. Help starts from Home's place. Measured on screen: the art begins 8 to 10 right of x.
MOVES = {"help": (530, 366.5), "rewards": (421, 459), "home": (530, 547.5)}
DOWN = 9.5                                                    # half of the height they lose, so they stay in line
BAR_LEFT = 60                                                 # the bar's tip goes from x 417 to 357; the title ends at 259


def stop(why: str):
    sys.exit(f"Clash layout patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the Clash of Wills event screen.")


def fadd(sd, sn, sm): return 0x1E202800 | sm << 16 | sn << 5 | sd
def stp_s(st, st2, rn, off): return 0x2D000000 | off // 4 << 15 | st2 << 10 | rn << 5 | st
def ldp_s(st, st2, rn, off): return 0x2D400000 | off // 4 << 15 | st2 << 10 | rn << 5 | st


def number(value: float) -> tuple:
    """x9 = the value as a 32-bit float"""
    bits = struct.unpack("<I", struct.pack("<f", value))[0]
    return movz(9, bits & 0xFFFF), movk(9, bits >> 16, 1)


def signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value >> (bits - 1) else value


def jump(pc: int, word: int) -> int:
    return pc + 4 * signed(word & 0x3FFFFFF, 26)


class Code:
    def __init__(self, data: bytes):
        self.data, self.game = data, Game(data)

    def words(self, va: int, size: int) -> tuple:
        return struct.unpack_from(f"<{size // 4}I", self.data, self.game.offset(va))

    def text(self, va: int) -> bytes:
        try:
            at = self.game.offset(va)
        except (SystemExit, ValueError):
            return b""
        return bytes(self.data[at:self.data.index(b"\0", at)]) if at is not None else b""

    def names(self, va: int, code: tuple, reg: int = 1) -> list:
        """[(index of adrp, address)] for every `adrp xN, page` with `add xN, xN, #offset` at most 3 places on."""
        found = []
        for i, w in enumerate(code):
            if w & 0x9F00001F != 0x90000000 | reg:
                continue
            for n in code[i + 1:i + 4]:
                if n & 0xFFC003FF == 0x91000000 | reg << 5 | reg:
                    page = signed((w >> 5 & 0x7FFFF) << 2 | w >> 29 & 3, 21) << 12
                    found.append((i, ((va + 4 * i) & ~0xFFF) + page + (n >> 10 & 0xFFF)))
                    break
        return found

    def makes(self, va: int, code: tuple, make: int, number: int) -> int:
        """Address of the call that makes button `number` (mov w2, #number a few instructions earlier)."""
        hits = [va + 4 * i for i, w in enumerate(code) if w >> 26 == 0x25 and jump(va + 4 * i, w) == make
                and 0x52800000 | number << 5 | 2 in code[max(0, i - 12):i]]
        if len(hits) != 1:
            stop(f"button {number} is made in {len(hits)} places")
        return hits[0]


def java_call(code: Code) -> int:
    """Address of the offline code's function that calls a method of LocalGameBridge."""
    seg = server_segment(code.data)
    server = code.words(seg["vaddr"], seg["filesz"] & ~3)
    calls = set()
    for i, w in enumerate(server):                      # adrp x0; add x0 (name); adrp x1; add x1 ("()Z") ... bl
        if w & 0x9F00001F != 0x90000000:
            continue
        near = server[i:i + 9]
        name = code.names(seg["vaddr"] + 4 * i, near, 0)
        kind = code.names(seg["vaddr"] + 4 * i, near, 1)
        if name and kind and name[0][0] == 0 and code.text(name[0][1]) == JAVA_EXAMPLE and code.text(kind[0][1]) == b"()Z":
            calls |= {jump(seg["vaddr"] + 4 * (i + n), w) for n, w in enumerate(near) if w >> 26 == 0x25}
    if len(calls) != 1:
        stop("the offline code's way to call Java was not found")
    return calls.pop()


def find(data: bytes) -> dict:
    code, f = Code(data), {}
    make = f["make"] = plt_stub(data, MAKE)
    f["scale_slot"] = code.game.slot("_ZTV10GameSprite", "_ZN7cocos2d6Sprite8setScaleEf")

    # The scene keeps the title bar's picture: str x0, [x19, #bar] right after it is made
    va, size = code.game.symbol(DRAW_TITLE)
    draw, spots = code.words(va, size), set()
    for i, at in code.names(va, draw):
        if code.text(at) == BAR:
            spots |= {(w >> 10 & 0xFFF) * 8 for w in draw[i:i + 20] if w & 0xFFC003FF == 0xF9000260}
    if len(spots) != 1:
        stop("the title bar's picture was not found")
    f["bar"] = spots.pop()
    f["get_x"], f["set_x"] = (code.game.slot("_ZTVN7cocos2d4NodeE", n) for n in
                              ("_ZNK7cocos2d4Node12getPositionXEv", "_ZN7cocos2d4Node12setPositionXEf"))
    f["set_title"] = plt_stub(data, SET_TITLE)
    va, size = code.game.symbol(TITLE)                  # wrapped by the offline code, like the banner maker below
    hits = set()
    own = code.words(va, size)
    own = own[:own.index(ret())]                        # wrappers of other screens follow
    for start in [va] + [jump(va + 4 * i, w) for i, w in enumerate(own) if w >> 26 == 0x25]:
        words = code.words(start, 0x80)
        hits |= {start + 4 * i for i, w in enumerate(words) if w >> 26 == 0x25 and jump(start + 4 * i, w) == f["set_title"]
                 and mov_reg(19, 0) in words[:i] and words[i - 2] == mov_reg(0, 19)}
    if len(hits) != 1:
        stop("the screen sets its title differently")
    f["title"] = hits.pop()

    va, size = code.game.symbol(COMMON)
    common = code.words(va, size)
    f["rewards"], f["home"] = (code.makes(va, common, make, n) for n in (REWARDS_NO, HOME_NO))
    places = {at for _, at in code.names(va, common) if code.text(at) == HOME_PLACE}
    if len(places) != 1:
        stop("the Home button's place was not found")
    f["home_name"] = places.pop()

    # The banner maker is wrapped by the offline code: follow its calls to the original one
    va, _ = code.game.symbol(BANNER)
    starts = [va] + [jump(va + 4 * i, w) for i, w in enumerate(code.words(va, 256)) if w >> 26 == 0x25]
    spots = {(start, start + 4 * i) for start in starts for i, at in code.names(start, code.words(start, 0x640))
             if code.text(at) == HELP_PLACE}
    if len(spots) != 1:
        stop("the Help button's place was not found")
    start, f["help_name"] = spots.pop()
    if code.words(f["help_name"] + 4, 4)[0] & 0xFFC003FF != 0x91000021:
        stop("the Help button's place is looked up differently")
    f["help"] = code.makes(start, code.words(start, 0x640), make, HELP_NO)

    va, size = code.game.symbol(TAP)
    tap, tapped, scene = code.words(va, size), plt_stub(data, IS_TAPPED), plt_stub(data, OPEN_SCENE)
    checks = [i for i, w in enumerate(tap) if w >> 26 == 0x25 and jump(va + 4 * i, w) == tapped
              and 0x52800000 | RANKING_NO << 5 | 1 in tap[i - 3:i]]
    if len(checks) != 1:
        stop("the tap on Ranking Details was not found")
    # tbz w0, next button; sound; mov w1, #scene; strb w20, [scene]; movk w1; b "open that scene"
    i = checks[0] + 6
    if tap[i] & 0xFFE0001F != 0x52800001 or tap[i + 1] & 0xFFC003FF != 0x39000274 \
            or tap[i + 2] & 0xFFE0001F != 0x72A00001 or tap[i + 3] >> 26 != 5:
        stop("a tap on Ranking Details does something else")
    f["tap"] = va + 4 * i
    opens = jump(f["tap"] + 12, tap[i + 3])
    w = code.words(opens, 8)
    if w[0] != mov_reg(0, 19) or w[1] >> 26 != 0x25 or jump(opens + 4, w[1]) != scene:
        stop("the tap on Ranking Details ends differently")
    f["tap_done"] = opens + 8

    f["java"] = java_call(code)
    return f


def build_code(base: int, f: dict) -> tuple:
    a, jumps = Asm(base), []
    # In place of the call that makes a button: s0, s1 = place, x3 and x5 = its two pictures.
    for name, (own, wanted) in MOVES.items():
        a.label(name)
        a.emit(*number(wanted - own))
        jumps.append(len(a.code))
        a.emit(0)
    a.label("place")
    for at in jumps:
        a.code[at] = b(base + 4 * at, a.labels["place"])
    a.emit(fmov_w(2, 9), fadd(0, 0, 2), *number(DOWN), fmov_w(2, 9), fadd(1, 1, 2))
    a.emit(sub_imm(SP, SP, 0x60), stp_off(29, 30, SP, 0x50), add_imm(29, SP, 0x50), stp_off(0, 1, SP, 0),
           stp_off(2, 3, SP, 0x10), stp_off(4, 5, SP, 0x20), stp_off(6, 7, SP, 0x30), stp_s(0, 1, SP, 0x40))
    for n, slot in enumerate((0x18, 0x28)):
        a.emit(ldr_x(0, SP, slot)); a.branch("cbz", f"next{n}", 0)
        a.emit(*number(SCALE), fmov_w(0, 9), ldr_x(8, 0, 0), ldr_x(8, 8, f["scale_slot"]), blr(8))
        a.label(f"next{n}")
    a.emit(ldp_s(0, 1, SP, 0x40), ldp_off(0, 1, SP, 0), ldp_off(2, 3, SP, 0x10), ldp_off(4, 5, SP, 0x20),
           ldp_off(6, 7, SP, 0x30), ldp_off(29, 30, SP, 0x50), add_imm(SP, SP, 0x60))
    a.tail(f["make"])

    a.label("title")                                    # x19 = the scene
    a.emit(sub_imm(SP, SP, 0x10), stp_off(29, 30, SP, 0), add_imm(29, SP, 0)); a.call(f["set_title"])
    a.emit(ldr_x(0, 19, f["bar"])); a.branch("cbz", "no_bar", 0)
    a.emit(ldr_x(8, 0, 0), ldr_x(8, 8, f["get_x"]), blr(8), *number(-BAR_LEFT), fmov_w(1, 9), fadd(0, 0, 1),
           ldr_x(0, 19, f["bar"]), ldr_x(8, 0, 0), ldr_x(8, 8, f["set_x"]), blr(8))
    a.label("no_bar")
    a.emit(ldp_off(29, 30, SP, 0), add_imm(SP, SP, 0x10), ret())

    a.label("season")                                   # LocalGameBridge.clashSeason()
    a.emit(sub_imm(SP, SP, 0x20), stp_off(29, 30, SP, 0x10), add_imm(29, SP, 0x10), stp_off(31, 31, SP, 0))
    a.load_str(0, "clashSeason"); a.load_str(1, "()Z")
    a.emit(movz(2, 0), movz(3, 0), add_imm(4, SP, 0)); a.call(f["java"])
    a.emit(ldp_off(29, 30, SP, 0x10), add_imm(SP, SP, 0x20), ret())
    code, text = a.finish()
    return code, text, a.labels


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    game, seg = Game(bytes(data)), server_segment(bytes(data))
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words, text, labels = build_code(cave_va, f)
    code = struct.pack(f"<{len(words)}I", *words) + text
    end = cave + len(code)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")
    edits = {f[n]: bl(f[n], labels[n]) for n in (*MOVES, "title")}
    edits |= {f["help_name"]: adrp(f["help_name"], 1, f["home_name"]),
              f["help_name"] + 4: add_imm(1, 1, f["home_name"] & 0xFFF),
              f["tap"]: bl(f["tap"], labels["season"]), f["tap"] + 4: b(f["tap"] + 4, f["tap_done"])}
    listing = [line for at, w in edits.items() for line in check_words([w], at)] + check_words(words, cave_va)
    if verbose:
        print({k: hex(v) for k, v in f.items()})
        print("\n".join("    " + line for line in listing))
    if check_only:
        print("  Would patch the Clash event screen:", ", ".join(f"{a:#x}" for a in edits), f"new code at {cave_va:#x}")
        return
    for at, word in edits.items():
        struct.pack_into("<I", data, game.offset(at), word)
    data[cave:end] = code
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: Clash End Season button, Help in the top row ({len(edits)} places)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report whether the patch would apply")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
