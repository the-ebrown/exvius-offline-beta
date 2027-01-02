#!/usr/bin/env python3
"""Dark Visions Abyss lets every unit, item and vision card in. A change in libgame.so.

Its rule says "Val and Careena cannot join", but the game bans by guide number: every unit from Val on, the Trust and
Super Trust rewards of those units, and every vision card from The Battle of Runeferia on. All Global-only units have
numbers from 8000, so they were banned however old they are.

The rule (type 14, conditions 14001 and 14002) is read in two places, and both have to let the party pass:
  - Six functions of ParadeUtil: three checks (the "Forbidden" badges, the unit picker), and three lists that the
    rules screen and the unit page show. Each begins with a way out for quests without a rule; now they always take it.
  - MissionRuleChecker::checkCondition, when Depart is tapped. It handles every kind of rule; now a condition of a
    type 14 rule always counts as met, and the other types are checked as before.
The server doesn't look at the rule.
The text on the rules screen is data: scripts/patch_release_cutoff_text.py.

Called by scripts/build_release.py. Standalone, on a fresh decode:
  python3 scripts/patch_native_release_cutoff.py path/to/libgame.so [--check]
"""
import argparse
import re
import struct
import sys
from pathlib import Path

from patch_native_clash import b, check_words
from patch_native_clash_layout import signed
from patch_native_multitouch import Game

NAMES = ["checkRoyalParadeRuleMstByUnit", "checkRoyalParadeRuleMstByEquip", "checkRoyalParadeRuleMstByVisionCard",
         "getRoyalParadeRuleMstByEquipList", "getRoyalParadeRuleMstByMateriaList", "getRoyalParadeRuleMstByVisionCardList"]
ALLOWED = 0x52800020                                   # mov w0, #1
CHECKER = "_ZN18MissionRuleChecker14checkConditionERiS0_S0_"
TYPE_14 = (0xB9402B88, 0x7100391F)                     # ldr w8, [x28, #0x28] (rule type) ; cmp w8, #14 ; b.ne "test it"
TEST = (0xF9400268, 0xF9400D08, 0xAA1303E0, 0xD63F0100)  # condition->check()
MET = 0x2A1F03F3                                       # mov w19, wzr: met, go on with the next condition


def stop(why: str):
    sys.exit(f"Release cutoff patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the check; see if Dark Visions Abyss still bans newer units.")


def find(data: bytes) -> list:
    """(address, where to jump, place in the file) of every change."""
    game, found = Game(data), []
    for name in NAMES:
        full = [n for n in game.symbols if re.match(rf"_ZN10ParadeUtil{len(name)}{name}E", n)]
        if len(full) != 1:
            stop(f"{name} found {len(full)} times")
        start, words = game.symbol(full[0])[0], game.words(full[0])
        at = next((i for i, w in enumerate(words[:24]) if w >> 24 in (0xB4, 0xB5, 0x54, 0x14, 0x94, 0x97)), None)
        if at is None or words[at] & 0xFF00001F != 0xB4000000:
            stop(f"{name} begins differently")
        to = at + signed(words[at] >> 5 & 0x7FFFF, 19)
        if not at < to < len(words):
            stop(f"{name} has no way out")
        if name.startswith("check") and words[to] != ALLOWED:
            stop(f"{name}'s way out does not allow the party")
        found.append((start + 4 * at, start + 4 * to, game.offset(start + 4 * at)))
    start, words = game.symbol(CHECKER)[0], game.words(CHECKER)
    spots = [i for i in range(len(words) - 3) if words[i:i + 2] == TYPE_14 and words[i + 2] & 0xFF00001F == 0x54000001]
    if len(spots) != 1:
        stop(f"Depart's check of rule type 14 found {len(spots)} times")
    test = spots[0] + 2 + signed(words[spots[0] + 2] >> 5 & 0x7FFFF, 19)
    if words[test:test + 4] != TEST or words[test + 4] & 0xFFF8001F != 0x36000000 or words[test + 5] != MET:
        stop("Depart's check goes on differently")
    at = spots[0] + 3                                  # the first step for type 14 only
    return [*found, (start + 4 * at, start + 4 * (test + 5), game.offset(start + 4 * at))]


def apply(lib: Path, check_only: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    for at, to, offset in find(bytes(data)):
        word = b(at, to)
        check_words([word], at)
        struct.pack_into("<I", data, offset, word)
    if not check_only:
        lib.write_bytes(bytes(data))
    print(f"  {'Would patch' if check_only else 'Patched'} {lib.name}: no release cutoff in Dark Visions Abyss")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    apply(args.lib, args.check)
