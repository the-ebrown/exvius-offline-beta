#!/usr/bin/env python3
"""World of Visions screens show the event you opened last: patch inside libgame.so (game client).

The app keeps a list of the events it was told about, one per area, and its screens ask that list for "the event of
type 1". Online there was only ever one. Offline every World of Visions event is type 1 and the first match wins, so
until a restart every later event showed the ranking rewards, logo and points of the first one opened. With this patch
a new event replaces the earlier one of the same type, so the list only holds the event you are in.

No fixed addresses: places are found through exported symbols and exact instructions, and the build stops if anything
differs. Called by scripts/build_release.py. Standalone:
  python3 scripts/patch_native_event_switch.py path/to/libgame.so [--check]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import nop, plt_stub
from patch_native_multitouch import Game

LIST = "_ZN19ParadeEventInfoList"
UPDATE = LIST + "12updateObjectEP15ParadeEventInfo"
BY_AREA = LIST + "19getObjectWithAreaIdEi"
BY_TYPE = LIST + "25getObjectWithEventSubTypeEi"
READ = "_ZN23ParadeEventInfoResponse9readParamEiiPKcS1_b"
AREA, TYPE = 0xF4, 0xF8                         # ParadeEventInfo: area number, event type


def stop(why: str):
    sys.exit(f"Event switch patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the event list.")


def ldr_w(rt, rn, off): return 0xB9400000 | (off // 4) << 10 | rn << 5 | rt


def apply(lib: Path, check_only: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    game = Game(bytes(data))

    def body(name: str) -> tuple:
        va, size = game.symbol(name)
        at = game.offset(va)
        return va, at, struct.unpack_from(f"<{size // 4}I", data, at)

    # Both lookups read the number of each entry (x0) into w10: that is where the offsets come from
    for name, field in ((BY_AREA, AREA), (BY_TYPE, TYPE)):
        if body(name)[2].count(ldr_w(10, 0, field)) != 1:
            stop(f"{name} reads another field")
    _, at, words = body(UPDATE)
    changes = {}
    for old, new in ((ldr_w(9, 2, AREA), ldr_w(9, 2, TYPE)), (ldr_w(12, 12, AREA), ldr_w(12, 12, TYPE))):
        if words.count(old) != 1:
            stop("the list is updated differently")
        changes[at + 4 * words.index(old)] = new
    # A new area was only appended, never compared: "cbz x20, append" right before the update call goes away
    va, at, words = body(READ)
    stub = plt_stub(bytes(data), UPDATE)
    calls = [i for i, w in enumerate(words) if w >> 26 == 0x25 and va + 4 * i + 4 * ((w & 0x3FFFFFF) - (
        (w & 0x2000000) << 1)) == stub]
    if len(calls) != 1 or words[calls[0] - 2] & 0xFF00001F != 0xB4000014:
        stop("new events are added differently")
    changes[at + 4 * (calls[0] - 2)] = nop()
    if check_only:
        print(f"  Would patch the event list: {len(changes)} instructions")
        return
    for offset, word in changes.items():
        struct.pack_into("<I", data, offset, word)
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: World of Visions screens show the event opened last ({len(changes)} instructions)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report whether the patch would apply")
    args = ap.parse_args()
    apply(args.lib, args.check)


if __name__ == "__main__":
    main()
