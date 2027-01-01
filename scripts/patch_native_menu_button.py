#!/usr/bin/env python3
"""Menu page: a House Rules button under Bug Report. Patch inside libgame.so.

The game has a Mail Magazine button there that a flag keeps hidden. This always shows it, moves it down to the height of
Terms of Use (its own place is 20 too high; needs patch_native_layout_lookup.py to stay there), gives it our label and
makes a tap open the House Rules list: the app is told which list to show (LocalGameBridge.openHouseRules, java/src HouseRules), then the window of Manage saves opens.
Its gear picture is data, patch_menu_icon.py; without it the button shows the Mail Magazine picture.

No fixed addresses: places are found through exported symbols and texts, and the build stops if anything differs.
Called by scripts/build_release.py. Standalone, on a fresh decode:
  python3 scripts/patch_native_menu_button.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (SP, Asm, add_imm, b, bl, check_words, ldp_off, ldr_x, load_addr, mov_reg, movz, plt_stub,
                                program_headers, ret, server_segment, stp_off, str_x, sub_imm)
from patch_native_clash_layout import Code, java_call, jump

LABEL = "House Rules"
LAYOUT = "_ZN12MenuTopScene9setLayoutEv"
STRING = "NSt6__ndk112basic_stringIcNS0_11char_traitsIcEENS0_9allocatorIcEEEE"
GET_TEXT = "_ZN9GameScene7getTextERK" + STRING
GET_PLACE = "_ZN15LayoutCacheList9getObjectERK" + STRING + "b"
GET_Y = "_ZN11LayoutCache4getYEv"
OLD_TAP = "_ZN12MenuTopScene27getMailMagazineUrlParamListEv"
FLAG, TEXT, OPEN = b"MAIL_MAGAZINE_DISP_FLG", b"MENUTOP_SYSTEM_MAILMAGAZINE", b"open"
PARTS = ("", "_icon", "_label")
OURS, SAME_ROW = "menu_top_mailmagazine", "menu_top_termsofuse"


def stop(why: str):
    sys.exit(f"Menu button patch: {why}. Either this library is already patched (use a fresh decode) or upstream changed "
             "the menu page.")


def calls(code: Code, va: int, words: tuple) -> list:
    return [(va + 4 * i, jump(va + 4 * i, w)) for i, w in enumerate(words) if w >> 26 == 0x25]


def find(data: bytes) -> dict:
    code, f = Code(data), {}
    va, size = code.game.symbol(LAYOUT)
    layout = code.words(va, size)
    names = {code.text(at): va + 4 * i for i, at in code.names(va, layout)}
    if FLAG not in names or TEXT not in names:
        stop("the Mail Magazine button is gone")
    made = calls(code, va, layout)
    f["flag"] = next(at for at, _ in made if at > names[FLAG])
    f["text"] = next(at for at, to in made if at > names[TEXT] and to == plt_stub(data, GET_TEXT))
    f["place"] = plt_stub(data, GET_PLACE)
    if code.words(f["flag"] + 4, 4)[0] & 0xFFF8001F != 0x36000000 or f["text"] - names[TEXT] > 0x20:
        stop("the Mail Magazine button is made differently")                    # tbz w0, #0: hide it
    lists = {w >> 10 & 0xFFF for i, w in enumerate(layout) if w & 0xFFC003FF == 0xF9400260            # ldr x0, [x19, #n]
             and any(x >> 26 == 0x25 and jump(va + 4 * (i + n), x) == f["place"] for n, x in enumerate(layout[i:i + 5]))}
    if len(lists) != 1:
        stop("the page's layout is kept somewhere else")
    f["list"] = lists.pop() * 8
    va, size = code.game.symbol(GET_Y)
    get_y = code.words(va, size)[1]
    if get_y & 0xFFC003FF != 0xBD400000:                                        # ldr s0, [x0, #n]
        stop("a layout's height is kept differently")
    f["y"] = (get_y >> 10 & 0xFFF) * 4

    old, hits = plt_stub(data, OLD_TAP), []
    seg = next(p for p in program_headers(data) if p["type"] == 1 and p["flags"] & 1)
    whole = code.words(seg["vaddr"], seg["filesz"] & ~3)
    for i, w in enumerate(whole):
        if w >> 26 == 0x25 and jump(seg["vaddr"] + 4 * i, w) == old:
            hits.append(i)
    if len(hits) != 1 or whole[hits[0] - 1] & 0xFFC003FF != 0x910003E8:         # add x8, sp, #n
        stop("the tap on Mail Magazine was not found")
    f["tap"] = seg["vaddr"] + 4 * (hits[0] - 1)
    ends = [jump(f["tap"] + 4 * n, w) for n, w in enumerate(whole[hits[0] - 1:hits[0] + 16]) if w >> 26 == 5]
    # mov w20, #1 ; b "leave": the tap is dealt with
    if not ends or code.words(ends[0], 4)[0] != 0x52800034 or code.words(ends[0] + 4, 4)[0] >> 26 != 5:
        stop("the tap on Mail Magazine ends differently")
    f["done"] = ends[0]

    seg = server_segment(data)
    server, starts = code.words(seg["vaddr"], seg["filesz"] & ~3), set()
    for i, w in enumerate(server):
        if w & 0x9F00001F == 0x90000000:
            near = code.names(seg["vaddr"] + 4 * i, server[i:i + 4], 0)
            if near and near[0][0] == 0 and code.text(near[0][1]) == OPEN:
                back = next((n for n in range(i, i - 100, -1) if server[n] & 0xFF0003FF == 0xD10003FF), None)
                starts.add(back)
    if len(starts) != 1 or None in starts:
        stop("the window of Manage saves was not found")
    start = starts.pop()
    if server[start - 1] != ret() or not any(w & 0xFFC0001F == 0xF9000000 for w in server[start:start + 8]):
        stop("the window of Manage saves opens differently")                    # str x0: it keeps the scene
    f["window"] = seg["vaddr"] + 4 * start
    f["java"] = java_call(code)
    return f


def build_code(base: int, f: dict) -> tuple:
    a = Asm(base)
    a.label("show")                                     # instead of reading the flag; x19 = the scene
    a.emit(sub_imm(SP, SP, 0x40), stp_off(29, 30, SP, 0x30), add_imm(29, SP, 0x30))
    for n, part in enumerate(PARTS):
        for name, keep in ((SAME_ROW + part, True), (OURS + part, False)):
            # A std::string on the stack: long form, capacity | 1, length, text
            a.load_str(8, name)
            a.emit(str_x(8, SP, 0x10), movz(8, 0x31), movz(9, len(name)), stp_off(8, 9, SP, 0),
                   ldr_x(0, 19, f["list"]), add_imm(1, SP, 0), movz(2, 1))
            a.call(f["place"])
            a.branch("cbz", f"next{n}", 0)
            if keep:
                a.emit(0xB9400008 | f["y"] // 4 << 10, str_x(8, SP, 0x20))      # ldr w8, [x0, #y]
            else:
                a.emit(ldr_x(8, SP, 0x20), 0xB9000008 | f["y"] // 4 << 10)      # str w8, [x0, #y]
        a.label(f"next{n}")
    a.emit(movz(0, 1), ldp_off(29, 30, SP, 0x30), add_imm(SP, SP, 0x40), ret())

    a.label("text")
    label = len(a.code)
    a.emit(0, 0, ret())

    a.label("tap")
    a.emit(sub_imm(SP, SP, 0x20), stp_off(29, 30, SP, 0x10), add_imm(29, SP, 0x10), stp_off(31, 31, SP, 0))
    a.load_str(0, "openHouseRules"); a.load_str(1, "()Z")
    a.emit(movz(2, 0), movz(3, 0), add_imm(4, SP, 0)); a.call(f["java"])
    a.emit(0x394003E8); a.branch("cbz", "failed", 8)                            # ldrb w8, [sp]
    a.emit(mov_reg(0, 19)); a.call(f["window"])
    a.label("failed")
    a.emit(ldp_off(29, 30, SP, 0x10), add_imm(SP, SP, 0x20), ret())

    words, text = a.finish()
    text += bytes(-(4 * len(words) + len(text) + base) % 8)
    at = base + 4 * len(words) + len(text)
    words[label:label + 2] = load_addr(base + 4 * label, 0, at)
    if len(LABEL) > 22:
        sys.exit("The button's label is too long")
    text += bytes([2 * len(LABEL)]) + LABEL.encode("ascii").ljust(23, b"\0")    # a std::string, short form
    return words, text, a.labels


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    game, seg = Code(bytes(data)).game, server_segment(bytes(data))
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words, text, labels = build_code(cave_va, f)
    code = struct.pack(f"<{len(words)}I", *words) + text
    end = cave + len(code)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")
    edits = {f["flag"]: bl(f["flag"], labels["show"]), f["text"]: bl(f["text"], labels["text"]),
             f["tap"]: bl(f["tap"], labels["tap"]), f["tap"] + 4: b(f["tap"] + 4, f["done"])}
    listing = [line for at, w in edits.items() for line in check_words([w], at)] + check_words(words, cave_va)
    if verbose:
        print({k: hex(v) for k, v in f.items()})
        print("\n".join("    " + line for line in listing))
    if check_only:
        print("  Would patch the menu page:", ", ".join(f"{a:#x}" for a in edits), f"new code at {cave_va:#x}")
        return
    for at, word in edits.items():
        struct.pack_into("<I", data, game.offset(at), word)
    data[cave:end] = code
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: House Rules button on the menu page ({len(edits)} instructions)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report whether the patch would apply")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
