#!/usr/bin/env python3
"""Clash of Wills event screen: Help sits where Ranking Details was. Patch inside libgame.so (game client).

The Help moogle covered the lower right of the boss picture. There are no other players offline, so the Ranking
Details button goes away and Help takes its place. Both buttons get their place by name from the same layout
(layout_tfa_dungeon): Help now asks for the other name, and the code that makes the ranking button is skipped.

No fixed addresses: places are found through exported symbols and the layout names, and the build stops if anything
differs. Called by scripts/build_release.py. Standalone:
  python3 scripts/patch_native_clash_layout.py path/to/libgame.so [--check]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import add_imm, adrp, b
from patch_native_multitouch import Game

HELP_MAKER = "_ZN11TfaTopScene19setLayoutBannerInfoEv"
RANKING_MAKER = "_ZN11TfaTopScene20setLayoutRankingInfoEv"
HELP, RANKING = b"tfa_boss_help_icon", b"tfa_ranking_details_btn"


def stop(why: str):
    sys.exit(f"Clash layout patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the Clash of Wills event screen.")


def signed(value: int, bits: int) -> int:
    return value - (1 << bits) if value >> (bits - 1) else value


def apply(lib: Path, check_only: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    game = Game(bytes(data))

    def words(va: int, size: int) -> tuple:
        return struct.unpack_from(f"<{size // 4}I", data, game.offset(va))

    def names(va: int, code: tuple) -> list:
        """[(index of adrp x1, address)] for every `adrp x1, page; add x1, x1, #offset`."""
        found = []
        for i, (w, n) in enumerate(zip(code, code[1:])):
            if w & 0x9F00001F == 0x90000001 and n & 0xFFC003FF == 0x91000021:
                page = signed((w >> 5 & 0x7FFFF) << 2 | w >> 29 & 3, 21) << 12
                found.append((i, ((va + 4 * i) & ~0xFFF) + page + (n >> 10 & 0xFFF)))
        return found

    def text(va: int) -> bytes:
        try:
            at = game.offset(va)
        except (SystemExit, ValueError):
            return b""
        return bytes(data[at:data.index(b"\0", at)]) if at is not None else b""

    # The banner maker is wrapped by the offline code: follow its calls to the original one
    va, size = game.symbol(HELP_MAKER)
    code = words(va, 64)
    starts = [va] + [va + 4 * i + 4 * signed(w & 0x3FFFFFF, 26) for i, w in enumerate(code) if w >> 26 == 0x25]
    spots = {start + 4 * i for start in starts for i, at in names(start, words(start, 0x640)) if text(at) == HELP}
    if len(spots) != 1:
        stop("the Help button's place was not found")
    help_at = spots.pop()

    va, size = game.symbol(RANKING_MAKER)
    code = words(va, size)
    found = [(i, at) for i, at in names(va, code) if text(at) == RANKING]
    if len(found) != 1:
        stop("the Ranking Details button's place was not found")
    i, ranking_name = found[0]
    # after the lookup: `cbz xN, past the button`, taken when the layout has no such place
    skips = [n for n in range(i, i + 16) if code[n] & 0xFF000000 == 0xB4000000]
    if len(skips) != 1:
        stop("the Ranking Details button is made differently")
    skip = va + 4 * skips[0]
    target = skip + 4 * signed(code[skips[0]] >> 5 & 0x7FFFF, 19)
    if not skip < target < va + size or any(skip < va + 4 * n < target and text(at) and not text(at).startswith(RANKING)
                                            for n, at in names(va, code)):
        stop("more than the Ranking Details button would be skipped")

    changes = {help_at: adrp(help_at, 1, ranking_name), help_at + 4: add_imm(1, 1, ranking_name & 0xFFF),
               skip: b(skip, target)}
    if check_only:
        print("  Would patch the Clash event screen:", ", ".join(f"{a:#x}" for a in changes))
        return
    for at, word in changes.items():
        struct.pack_into("<I", data, game.offset(at), word)
    lib.write_bytes(bytes(data))
    print("  Patched libgame.so: Clash event screen, Help in place of Ranking Details (3 instructions)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report whether the patch would apply")
    args = ap.parse_args()
    apply(args.lib, args.check)


if __name__ == "__main__":
    main()
