#!/usr/bin/env python3
"""Tower battles (Soul Palace Eltira) start instead of crashing: patch inside libgame.so (game client + server).

A tower battle uses three parties, each with its own espers and gear. Elvlin's server sends the three parties but
never their esper sets, and the game crashes on the first set it can't find (for anyone who owns an esper). It doesn't
send their gear either: every unit fought with "No Equipment".

1. Server: wherever it sends the tower parties (group 56TsktBX) it now also sends their esper sets (group vDh8zIR7),
   made by the server's own function for esper sets, and their gear, materia and vision cards (group UR9Ng3wk), made
   by its function for gear. Until a tower party has been edited, all of it comes from the normal parties. Saving needs no change: the game sends every party edit in the same form.
2. Client: a tower esper set that is still missing is created empty, as the game already does when it has none at all.
   Only for the tower's sets.

No fixed addresses: places are found through exported symbols, the server's group names and exact instructions, and
the build stops if anything differs. Called by scripts/build_release.py. Standalone:
  python3 scripts/patch_native_tower_espers.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

from patch_native_clash import (Asm, SP, add_imm, b, check_words, cmp_imm, ldp_off, ldr_x, mov64, mov_reg, program_headers,
                                ret, server_segment, stp_off, str_x, sub_imm)
from patch_native_multitouch import Game

LIST = "_ZN21UserBeastDeckInfoList"
GET, CREATE, SHARED = LIST + "19getObjectWithDeckNoEi", LIST + "17createDefaultDeckEi", LIST + "6sharedEi"
LIST_TYPE, TOWER = 0x38, 6                      # UserBeastDeckInfoList: party type; 6 = tower
UNITS_KEY, ESPERS_KEY, OTHER_ESPERS_KEY = "56TsktBX", "vDh8zIR7", "XHDGT97W"   # the last one: esper sets of type 4
GEAR_KEY, OTHER_GEAR_KEY = "UR9Ng3wk", "Q6vh2rk7"    # the last one: gear of type 4
PARTY = int.from_bytes(b"\x0aparty\0\0", "little")   # the server's text object for "party" (length * 2, then letters)
VALUE = 0x60                                    # room for one reply value (0x58 bytes)


def stop(why: str):
    sys.exit(f"Tower espers patch: {why}. Either this library is already patched (use a fresh decode) or upstream "
             "changed the tower parties (check whether the server now sends vDh8zIR7 itself).")


def ldr_w(rt, rn, off): return 0xB9400000 | off // 4 << 10 | rn << 5 | rt
def str_w(rt, rn, off): return 0xB9000000 | off // 4 << 10 | rn << 5 | rt
def is_bl(w): return w >> 26 == 0x25


def target(pc: int, word: int) -> int:
    imm = word & 0x3FFFFFF
    return pc + 4 * (imm - (1 << 26) if imm >> 25 else imm)


class Server:
    def __init__(self, data: bytes):
        self.seg = server_segment(data)
        self.body = data[self.seg["offset"]:self.seg["offset"] + self.seg["filesz"]]
        self.words = struct.unpack_from(f"<{len(self.body) // 4}I", self.body)
        if ESPERS_KEY.encode() in self.body or GEAR_KEY.encode() in self.body:
            stop("the server already knows the tower's esper sets or gear")

    def pc(self, i: int) -> int:
        return self.seg["vaddr"] + 4 * i

    def key_refs(self, key: str) -> list:
        """Indexes of every adrp x1 + add x1 pair that loads this group name."""
        spots, at = set(), -1
        while (at := self.body.find(key.encode() + b"\0", at + 1)) >= 0:
            spots.add(self.seg["vaddr"] + at)
        out = []
        for i in range(len(self.words) - 1):
            w, n = self.words[i], self.words[i + 1]
            if w & 0x9F00001F != 0x90000001 or n & 0xFFC003FF != 0x91000021:
                continue
            page = ((w >> 5) & 0x7FFFF) << 2 | (w >> 29) & 3
            page = (self.pc(i) & ~0xFFF) + ((page - (1 << 21) if page >> 20 else page) << 12)
            if page + ((n >> 10) & 0xFFF) in spots:
                out.append(i)
        return out


def find(data: bytes) -> dict:
    game, srv = Game(data), Server(data)
    w = srv.words

    # ldr x0, [x19] ; <56TsktBX> ; sub x2, x29, #0x60 ; sub x20, x29, #0x60 ; bl send
    hits = [i for i in srv.key_refs(UNITS_KEY) if w[i - 1] == ldr_x(0, 19, 0) and w[i + 2] == sub_imm(2, 29, 0x60)
            and w[i + 3] == sub_imm(20, 29, 0x60) and is_bl(w[i + 4])]
    if len(hits) != 1:
        stop(f"expected 1 place that sends the tower parties, found {len(hits)}")
    send = target(srv.pc(hits[0] + 4), w[hits[0] + 4])
    # Same function, earlier: x20 = saved tower parties or 0, x21 = reply
    # ldr x8, [x21] ; mov x1, x20 ; str x21, [sp, #8] ; ldr x0, [x8] ; sub x8, x29, #0xb8 ; bl units
    head = (ldr_x(8, 21, 0), mov_reg(1, 20), str_x(21, SP, 8), ldr_x(0, 8, 0), sub_imm(8, 29, 0xB8))
    starts = [i for i in range(hits[0] - 500, hits[0]) if w[i] == 0xA9BA7BFD]    # stp x29, x30, [sp, #-0x60]!
    sites = [i for i in range(starts[-1] if starts else hits[0], hits[0]) if w[i:i + 5] == head and is_bl(w[i + 5])]
    if len(sites) != 1 or 0x5286C048 not in w[starts[-1]:sites[0]]:             # mov w8, #0x3602: the text "6"
        stop("the tower parties are read from the save differently")
    call = sites[0] + 5
    # The function starts by looking up "party" in the save: x0 = save data, x1 = name; result 0 = not there
    first = next(i for i in range(starts[-1], sites[0]) if is_bl(w[i]))
    if not {0x528C2E0A, 0x72AE8E4A} <= set(w[starts[-1]:first]) or w[first - 5] != ldr_x(0, 8, 0):   # "part"
        stop("the server looks up the parties differently")
    lookup = target(srv.pc(first), w[first])

    # Type 4 shows how the server sends esper sets:
    # add x8, sp, #v ; mov x1, x26 ; ldr x0, [x19] ; bl espers ; <XHDGT97W> ; add x2, sp, #v ; mov x0, x19 ; bl send
    refs = [i for i in srv.key_refs(OTHER_ESPERS_KEY) if w[i - 3:i - 1] == (mov_reg(1, 26), ldr_x(0, 19, 0))
            and is_bl(w[i - 1]) and w[i - 4] & 0xFFC003FF == 0x910003E8 and w[i + 2] == w[i - 4] & ~0x1F | 2
            and w[i + 3] == mov_reg(0, 19) and is_bl(w[i + 4]) and target(srv.pc(i + 4), w[i + 4]) == send]
    if len(refs) != 1:
        stop(f"expected 1 place that sends other esper sets, found {len(refs)}")
    i = refs[0]
    # The same place sends the gear just before: x0 = save, x1 = parties (never 0), x8 = result
    # ldr x0, [x20] ; add x8, sp, #v ; mov x1, x26 ; bl gear ; <Q6vh2rk7> ; add x2, sp, #v ; mov x0, x20 ; bl send
    gear = [j for j in srv.key_refs(OTHER_GEAR_KEY) if i - 100 < j < i and is_bl(w[j - 1])
            and w[j - 4] == ldr_x(0, 20, 0) and w[j - 3] == w[i - 4] and w[j - 2] == mov_reg(1, 26)
            and w[j + 2] == w[i + 2] and w[j + 3] == mov_reg(0, 20) and is_bl(w[j + 4])
            and target(srv.pc(j + 4), w[j + 4]) == send]
    if len(gear) != 1:
        stop(f"expected 1 place that sends other gear, found {len(gear)}")
    # sub x0, x21, #0x58 ; bl free: how a value is thrown away again
    free = {target(srv.pc(j + 1), w[j + 1]) for j in range(i + 5, i + 40) if w[j] == sub_imm(0, 21, 0x58)
            and is_bl(w[j + 1])}
    if len(free) != 1:
        stop("values are freed differently")

    get = game.words(GET)
    if get[0] != 0xA9BD57F6:                    # stp x22, x21, [sp, #-0x30]!
        stop("the game looks up esper sets differently")
    game.expect(SHARED, str_w(20, 19, LIST_TYPE))   # w20 = party type, x19 = new list
    return {"call": srv.pc(call), "units": target(srv.pc(call), w[call]), "send": send, "free": free.pop(),
            "espers": target(srv.pc(i - 1), w[i - 1]), "lookup": lookup,
            "gear": target(srv.pc(gear[0] - 1), w[gear[0] - 1]), "get": game.symbol(GET)[0], "first": get[0],
            "create": game.symbol(CREATE)[0], "offset": game.offset}


def build_code(base: int, f: dict) -> tuple:
    a = Asm(base)
    # In place of the call that reads the tower parties: x0 = save, x1 = saved tower parties or 0, x8 = result,
    # x21 = reply. Send the esper sets and the gear first, then do the original call.
    a.label("server")
    a.emit(sub_imm(SP, SP, VALUE + 0x30), stp_off(29, 30, SP, VALUE + 0x20), add_imm(29, SP, VALUE + 0x20),
           stp_off(0, 1, SP, VALUE), str_x(8, SP, VALUE + 0x10))
    a.emit(add_imm(8, SP, 0)); a.call(f["espers"])
    a.emit(ldr_x(0, 21, 0)); a.load_str(1, ESPERS_KEY); a.emit(add_imm(2, SP, 0)); a.call(f["send"])
    a.emit(add_imm(0, SP, 0)); a.call(f["free"])
    a.emit(ldr_x(1, SP, VALUE + 8)); a.branch("cbz", "normal", 1)
    a.label("gear")
    a.emit(ldr_x(0, SP, VALUE), add_imm(8, SP, 0)); a.call(f["gear"])
    a.emit(ldr_x(0, 21, 0)); a.load_str(1, GEAR_KEY); a.emit(add_imm(2, SP, 0)); a.call(f["send"])
    a.emit(add_imm(0, SP, 0)); a.call(f["free"])
    a.label("units")
    a.emit(ldp_off(0, 1, SP, VALUE), ldr_x(8, SP, VALUE + 0x10), ldp_off(29, 30, SP, VALUE + 0x20),
           add_imm(SP, SP, VALUE + 0x30))
    a.tail(f["units"])
    a.label("normal")                           # no saved tower parties: the gear function wants the normal ones
    a.emit(*mov64(9, PARTY), str_x(9, SP, 0), str_x(31, SP, 8), str_x(31, SP, 0x10), ldr_x(0, SP, VALUE), ldr_x(0, 0, 0),
           add_imm(1, SP, 0))
    a.call(f["lookup"])
    a.emit(mov_reg(1, 0)); a.branch("cbz", "units", 1)
    a.emit(b(a.pc(), a.labels["gear"]))

    # getObjectWithDeckNo(x0 = list, w1 = number)
    a.label("client")
    a.emit(ldr_w(8, 0, LIST_TYPE), cmp_imm(8, TOWER)); a.branch("b.cond", "original", "ne")
    a.emit(sub_imm(SP, SP, 0x20), stp_off(29, 30, SP, 0x10), add_imm(29, SP, 0x10), stp_off(0, 1, SP, 0))
    a.branch("bl", "original", None)
    a.branch("cbz", "missing", 0)
    a.label("done")
    a.emit(ldp_off(29, 30, SP, 0x10), add_imm(SP, SP, 0x20), ret())
    a.label("missing")
    a.emit(ldp_off(0, 1, SP, 0)); a.call(f["create"])
    a.emit(ldp_off(29, 30, SP, 0x10), add_imm(SP, SP, 0x20), ret())
    a.label("original")
    a.emit(f["first"]); a.tail(f["get"] + 4)
    code, text = a.finish()
    return code, text, a.labels


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    f = find(bytes(data))
    seg = server_segment(bytes(data))
    cave = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave - seg["offset"] + seg["vaddr"]
    words, text, labels = build_code(cave_va, f)
    code = struct.pack(f"<{len(words)}I", *words) + text
    end = cave + len(code)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if end > min(later, default=len(data)) or any(data[cave:end]):
        stop("no free space after the server code")
    edits = [(f["call"], 0x94000000 | b(f["call"], labels["server"]) & 0x3FFFFFF),
             (f["get"], b(f["get"], labels["client"]))]
    listing = [line for at, w in edits for line in check_words([w], at)] + check_words(words, cave_va)
    if verbose:
        print({k: hex(v) for k, v in f.items() if isinstance(v, int)})
        print("\n".join("    " + line for line in listing))
    if check_only:
        print(f"  Would patch the tower's esper sets and gear: sites {edits[0][0]:#x}, {edits[1][0]:#x}, new code at "
              f"{cave_va:#x} ({len(words)} instructions)")
        return
    for at, w in edits:
        struct.pack_into("<I", data, f["offset"](at), w)
    data[cave:end] = code
    struct.pack_into("<QQ", data, seg["at"] + 0x20, end - seg["offset"], end - seg["offset"])  # p_filesz, p_memsz
    lib.write_bytes(bytes(data))
    print(f"  Patched libgame.so: tower battles get their esper sets and gear (sites {edits[0][0]:#x}, {edits[1][0]:#x})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patch would go")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
