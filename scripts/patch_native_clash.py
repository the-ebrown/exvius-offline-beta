#!/usr/bin/env python3
"""Clash of Wills patches inside libgame.so (game client + Elvlin's offline server).

Nothing here uses a fixed address, so the patches re-apply after an upstream rebase. Each spot is found by
an exported client symbol or by the save-key strings the server code uses, plus an exact instruction
pattern. If any pattern is not found exactly once, the build stops rather than shipping without it.

1. Difficulty screen (client, TfaEventInfoResponse::readParam, key lJLXlueo):
     cmp w0, #0 ; cset w8, ne ; strb w8, [x9, #0x129]   ->   cmp w0, #0 ; mov w8, #0 ; strb ...
   isFirstTfaPlay is then always false. Elvlin's server writes lJLXlueo="1" when it creates a season and
   never clears it, and while it is set TfaTopScene::changeNextScene skips TfaManageDifficultyScene (the
   gambits and the boss-level picker) and goes straight to party selection.

2. Scoring, grade and level jump (server, Clash battle-end settlement). New code goes in the zero padding
   after the server's code segment (the segment's size in the program header grows to cover it):
   - Performance points from the battle data the client sends (see SCORING / TURNS below). A category the
     fight did not report is left out of both the points and the maximum.
   - Grade = performance as a share of that maximum: S+ >= 90%, S >= 80%, A >= 65%, B >= 50%, else C.
   - Next selectable level = min(level + jump, 99), jump S+ +10, S +7, A +4, B/C +1. Replaces the server's
     min(level, 98) + 1.
   - Rewards of skipped levels are paid right away: everything below the next selectable level, or up to 99
     when 99 is cleared. The server's loop pays from the last level paid up to the one just cleared.
   - Score = (performance + tier x 10,000) x challenge bonus, the bonus capped at +300%. Replaces the
     server's tier x 10,000 + damage (max 30,000) + 10,000 for no deaths.
   - One log line per Clash win (tag ExviusClash, Android's in-memory log only) for tuning.

Called by scripts/build_release.py on the decoded APK. Standalone use (checks or patches a copy):
  python3 scripts/patch_native_clash.py path/to/libgame.so [--check] [--verbose]
"""
import argparse
import struct
import sys
from pathlib import Path

CLIENT_PATCHES = [
    {
        "name": "Clash Difficulty screen (isFirstTfaPlay always false)",
        "symbol": "_ZN20TfaEventInfoResponse9readParamEiiPKcS1_b",
        "find": bytes.fromhex("1f000071" "e8079f1a" "28a50439"),
        "replace": bytes.fromhex("1f000071" "08008052" "28a50439"),
    },
    {
        "name": "DamageEveryTurn 64-bit % Max HP (remove 2.147B int32 cap)",
        "symbol": "_ZN10BattleUnit21updateDamageEveryTurnEi",
        "find": bytes.fromhex("0800781e" "047d4093"),
        "replace": bytes.fromhex("0400789e" "1f2003d5"),
    },
]

# ---- house rules ------------------------------------------------------------------------------------------

# Achievement categories: (key, points = min(value * MUL / DIV, CAP)). Values below 0 mean "not reported".
SCORING = [
    ("MAX_DAMAGE_TURN", 60_000, 2_147_000_000, 60_000),   # 60,000 at 2.147B in one turn
    ("MAX_CHAIN_TURN", 100, 1, 10_000),                   # 100 per chain hit
    ("FINAL_MORALE_VALUE", 10_000, 195, 10_000),          # full at 195% morale
    ("TOTAL_MORALE_GAIN_CNT", 30_000, 9_000, 30_000),     # full at 9,000 morale gained
]
TURNS = ("turns", 10, 1_000, 10_000)                       # top-level key, par, minus per extra turn, max
# (% of max, client grade id, levels added). Below the last row: C (grade 5), +1 level.
GRADES = [(90, 1, 10), (80, 2, 7), (65, 3, 4), (50, 4, 1)]  # S+, S, A, B
GRADE_C, JUMP_C = 5, 1
# Result-screen rows, in display order: (value key, client category id). The ids pick the row label image
# (TfaResultScene::commonConstructor): 51 max 1-turn damage, 55 max chain, 60 final morale, 59 total morale
# gain, 54 clear turn.
DISPLAY = [("MAX_DAMAGE_TURN", 51), ("MAX_CHAIN_TURN", 55), ("FINAL_MORALE_VALUE", 60),
           ("TOTAL_MORALE_GAIN_CNT", 59), ("turns", 54)]
EVALUATION_ITEM = ",".join(f"{n}:{cat}" for n, (_, cat) in enumerate(DISPLAY, 1))  # "order:category,..."
ARCHIVE_FORMAT = ",".join(f"{cat}:%lld:%lld:0" for _, cat in DISPLAY)             # "category:grade:points:0,..."
MAX_LEVEL = 99
ECHELON_PER_TIER = 10_000                                  # the server's own value, kept as is
BONUS_CAP = 4_000                                          # challenge multiplier x1000 (+300%)

# Everything the log line shows: (source, key); "top" = the battle-end request, "ach" = its achievements.
BATTLE_VALUES = [("top", "dead_count"), ("top", "turns")] + [("ach", k) for k, *_ in SCORING] + \
    [("ach", "MAX_ELEMENT_CHAIN_TURN")]
LOG_TAG = "ExviusClash"
LOG_FORMAT = ("CLASH_SCORE level=%lld " + " ".join(f"{k}=%lld" for _, k in BATTLE_VALUES)
              + " perf=%lld max=%lld next=%lld")
ANDROID_LOG_INFO = 4


# ---- ELF helpers ------------------------------------------------------------------------------------------

def program_headers(data: bytes) -> list:
    phoff, = struct.unpack_from("<Q", data, 0x20)
    phentsize, phnum = struct.unpack_from("<HH", data, 0x36)
    out = []
    for i in range(phnum):
        off = phoff + i * phentsize
        p_type, p_flags, p_offset, p_vaddr, _, p_filesz, p_memsz, _ = struct.unpack_from("<IIQQQQQQ", data, off)
        out.append({"at": off, "type": p_type, "flags": p_flags, "offset": p_offset, "vaddr": p_vaddr,
                    "filesz": p_filesz, "memsz": p_memsz})
    return out


def section_table(data: bytes) -> list:
    shoff, = struct.unpack_from("<Q", data, 0x28)
    shentsize, shnum = struct.unpack_from("<HH", data, 0x3A)
    return [struct.unpack_from("<IIQQQQIIQQ", data, shoff + i * shentsize) for i in range(shnum)]


def cstring(data: bytes, off: int) -> str:
    return data[off:data.index(b"\0", off)].decode("latin-1")


def dynamic_symbols(data: bytes) -> dict:
    """{name: (file offset, size)} for defined function symbols in .dynsym (ELF64 little-endian)."""
    if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
        sys.exit("libgame.so is not a 64-bit little-endian ELF")
    sections = section_table(data)
    dynsym = next(s for s in sections if s[1] == 11)  # SHT_DYNSYM
    strtab = sections[dynsym[6]]
    loads = [p for p in program_headers(data) if p["type"] == 1]
    out = {}
    for i in range(dynsym[5] // 24):
        name_off, info, _, shndx, value, size = struct.unpack_from("<IBBHQQ", data, dynsym[4] + i * 24)
        if shndx == 0 or (info & 0xF) != 2 or not value:  # defined STT_FUNC only
            continue
        for p in loads:
            if p["vaddr"] <= value < p["vaddr"] + p["filesz"]:
                out[cstring(data, strtab[4] + name_off)] = (value - p["vaddr"] + p["offset"], size)
                break
    return out


def plt_stub(data: bytes, symbol: str) -> int:
    """Address of the PLT stub that calls imported `symbol` (checked against the stub's own GOT load)."""
    sections = section_table(data)
    shstrndx, = struct.unpack_from("<H", data, 0x3E)
    names = sections[shstrndx]
    by_name = {cstring(data, names[4] + s[0]): s for s in sections}
    relaplt, plt = by_name[".rela.plt"], by_name[".plt"]
    dynsym = sections[relaplt[6]]
    strtab = sections[dynsym[6]]
    for i in range(relaplt[5] // 24):
        r_offset, r_info, _ = struct.unpack_from("<QQq", data, relaplt[4] + i * 24)
        name_off, = struct.unpack_from("<I", data, dynsym[4] + (r_info >> 32) * 24)
        if cstring(data, strtab[4] + name_off) != symbol:
            continue
        stub = plt[3] + 0x20 + 16 * i           # lld: 32-byte header, 16-byte stubs in .rela.plt order
        w = struct.unpack_from("<4I", data, plt[4] + (stub - plt[3]))
        immlo, immhi = (w[0] >> 29) & 3, (w[0] >> 5) & 0x7FFFF
        page = (stub & ~0xFFF) + ((((immhi << 2 | immlo) ^ 0x100000) - 0x100000) << 12)
        got = page + ((w[1] >> 10) & 0xFFF) * 8
        if (w[0] & 0x9F00001F) != 0x90000010 or got != r_offset:
            sys.exit(f"Native Clash patch: unexpected PLT layout for {symbol}")
        return stub
    sys.exit(f"Native Clash patch: {symbol} is not imported")


def server_segment(data: bytes) -> dict:
    """The executable LOAD segment with no section headers: Elvlin's offline server code. libgame_horizontal.so has
    one more after it, with his landscape layouts."""
    shoff, = struct.unpack_from("<Q", data, 0x28)
    segs = [p for p in program_headers(data) if p["type"] == 1 and p["flags"] & 1 and p["offset"] > shoff]
    if not 1 <= len(segs) <= 2:
        sys.exit(f"Native Clash patch: expected 1 or 2 server code segments, found {len(segs)}.")
    return min(segs, key=lambda p: p["vaddr"])


# ---- tiny AArch64 encoder (every generated word is re-checked by capstone) ---------------------------------

SP = ZR = 31
COND = {"eq": 0, "ne": 1, "ge": 10, "lt": 11, "gt": 12, "le": 13}


def add_imm(rd, rn, imm): assert 0 <= imm < 4096; return 0x91000000 | imm << 10 | rn << 5 | rd
def add_reg(rd, rn, rm): return 0x8B000000 | rm << 16 | rn << 5 | rd
def sub_reg(rd, rn, rm): return 0xCB000000 | rm << 16 | rn << 5 | rd
def sub_imm(rd, rn, imm): assert 0 <= imm < 4096; return 0xD1000000 | imm << 10 | rn << 5 | rd
def mul(rd, rn, rm): return 0x9B007C00 | rm << 16 | rn << 5 | rd
def sdiv(rd, rn, rm): return 0x9AC00C00 | rm << 16 | rn << 5 | rd
def cmp_imm(rn, imm): assert 0 <= imm < 4096; return 0xF100001F | imm << 10 | rn << 5
def cmp_reg(rn, rm): return 0xEB00001F | rm << 16 | rn << 5
def movz(rd, imm, hw=0): assert 0 <= imm < 65536; return 0xD2800000 | hw << 21 | imm << 5 | rd
def movk(rd, imm, hw): return 0xF2800000 | hw << 21 | imm << 5 | rd
def movn(rd, imm): return 0x92800000 | imm << 5 | rd
def mov_reg(rd, rm): return 0xAA0003E0 | rm << 16 | rd
def csel(rd, rn, rm, cond): return 0x9A800000 | rm << 16 | COND[cond] << 12 | rn << 5 | rd
def str_x(rt, rn, off): assert off % 8 == 0 and off < 32768; return 0xF9000000 | (off // 8) << 10 | rn << 5 | rt
def ldr_x(rt, rn, off): assert off % 8 == 0 and off < 32768; return 0xF9400000 | (off // 8) << 10 | rn << 5 | rt
def stp_off(rt, rt2, rn, off): return 0xA9000000 | ((off // 8) & 0x7F) << 15 | rt2 << 10 | rn << 5 | rt
def ldp_off(rt, rt2, rn, off): return 0xA9400000 | ((off // 8) & 0x7F) << 15 | rt2 << 10 | rn << 5 | rt
def ret(): return 0xD65F03C0
def nop(): return 0xD503201F
def bl(pc, target): return 0x94000000 | ((target - pc) >> 2) & 0x3FFFFFF
def b(pc, target): return 0x14000000 | ((target - pc) >> 2) & 0x3FFFFFF
def cbz(pc, rt, target): return 0xB4000000 | (((target - pc) >> 2) & 0x7FFFF) << 5 | rt
def bcond(pc, cond, target): return 0x54000000 | (((target - pc) >> 2) & 0x7FFFF) << 5 | COND[cond]


def mov64(rd, value):
    """movz/movk sequence for a non-negative constant."""
    words = [movz(rd, value & 0xFFFF)]
    for hw in (1, 2, 3):
        part = (value >> (16 * hw)) & 0xFFFF
        if part:
            words.append(movk(rd, part, hw))
    return words


def adrp(pc, rd, target):
    imm = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
    return 0x90000000 | (imm & 3) << 29 | ((imm >> 2) & 0x7FFFF) << 5 | rd


def load_addr(pc, rd, target):
    return [adrp(pc, rd, target), add_imm(rd, rd, target & 0xFFF)]


class Asm:
    """Straight-line code with labels and string fix-ups."""

    def __init__(self, base: int):
        self.base, self.code, self.labels, self.branches, self.strings = base, [], {}, [], []

    def pc(self):
        return self.base + 4 * len(self.code)

    def emit(self, *words):
        self.code.extend(words)

    def label(self, name):
        self.labels[name] = self.pc()

    def call(self, target):
        self.emit(bl(self.pc(), target))

    def tail(self, target):
        self.emit(b(self.pc(), target))

    def branch(self, kind, name, reg_or_cond):
        self.branches.append((len(self.code), kind, name, reg_or_cond))
        self.emit(0)

    def load_str(self, rd, text):
        self.strings.append((len(self.code), rd, text))
        self.emit(0, 0)

    def finish(self):
        for at, kind, name, arg in self.branches:
            pc, target = self.base + 4 * at, self.labels[name]
            self.code[at] = cbz(pc, arg, target) if kind == "cbz" else \
                bcond(pc, arg, target) if kind == "b.cond" else bl(pc, target)
        data, where = b"", {}
        start = self.pc()
        for _, _, text in self.strings:
            if text not in where:
                where[text] = start + len(data)
                data += text.encode("ascii") + b"\0"
        for at, rd, text in self.strings:
            self.code[at:at + 2] = load_addr(self.base + 4 * at, rd, where[text])
        return self.code, data


# ---- locating the server's Clash settlement ---------------------------------------------------------------

def disasm(data: bytes, seg: dict, start_va: int, end_va: int):
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    md.detail = True
    off = start_va - seg["vaddr"] + seg["offset"]
    return list(md.disasm(data[off:off + (end_va - start_va)], start_va))


def string_refs(insns) -> dict:
    """{instruction address: target address} for every adrp + add pair."""
    from capstone import arm64_const as A
    pages, refs = {}, {}
    for i in insns:
        if i.mnemonic == "adrp":
            pages[i.operands[0].reg] = i.operands[1].imm
        elif (i.mnemonic == "add" and len(i.operands) == 3 and i.operands[2].type == A.ARM64_OP_IMM
              and i.operands[1].reg in pages):
            refs[i.address] = pages[i.operands[1].reg] + i.operands[2].imm
    return refs


def cstr_at(data: bytes, seg: dict, va: int) -> str:
    off = va - seg["vaddr"] + seg["offset"]
    if not 0 <= off < len(data):
        return ""
    end = data.find(b"\0", off, off + 64)
    return data[off:end].decode("latin-1") if end > off else ""


def word_at(data: bytes, seg: dict, va: int) -> int:
    return struct.unpack_from("<I", data, va - seg["vaddr"] + seg["offset"])[0]


def find_sites(data: bytes, seg: dict) -> dict:
    """The level update (`next = min(level, 98) + 1`) and the score multiply that follows it."""
    body = data[seg["offset"]:seg["offset"] + seg["filesz"]]
    hits = []
    for pos in range(0, len(body) - 20, 4):
        w = struct.unpack_from("<5I", body, pos)
        # cmp xL, #0x62 ; mov w8, #0x62 ; csel x9, xL, x8, lt ; add x8, sp, #imm ; add x0, x9, #1
        if (w[0] & 0xFFFFFC1F) == cmp_imm(0, 0x62) and w[1] == 0x52800C48 \
                and (w[2] & 0xFFE0FC1F) == 0x9A80B009 and ((w[2] >> 5) & 31) == ((w[0] >> 5) & 31) \
                and (w[2] >> 16) & 31 == 8 and (w[3] & 0xFFC003FF) == 0x910003E8 and w[4] == 0x91000520:
            hits.append(seg["vaddr"] + pos)
    if len(hits) != 1:
        return {"error": f"expected 1 `min(level, 98) + 1` site in the server, found {len(hits)}"}
    site = hits[0]
    level_reg = (word_at(data, seg, site) >> 5) & 31

    insns = disasm(data, seg, site, site + 0x1000)
    refs = string_refs(insns)
    named = {a: cstr_at(data, seg, t) for a, t in refs.items()}
    index = {i.address: k for k, i in enumerate(insns)}

    def after(name: str) -> int:
        spots = sorted(a for a, s in named.items() if s == name)
        if not spots:
            raise LookupError(f"no reference to {name!r} after the level update")
        return index[spots[0]]

    try:
        k = after("achievements")
        # add x0, sp, #T ; bl STRCTOR ; add x0, sp, #OBJ ; add x1, sp, #T ; bl LOOKUP
        seq = insns[k + 1:k + 6]
        if [i.mnemonic for i in seq] != ["add", "bl", "add", "add", "bl"]:
            raise LookupError("unexpected code after 'achievements'")
        obj, strctor, lookup = seq[2].operands[2].imm, seq[1].operands[0].imm, seq[4].operands[0].imm
        k = after("MAX_DAMAGE_TURN")
        if [i.mnemonic for i in insns[k + 1:k + 3]] != ["mov", "bl"] or insns[k + 1].op_str != "x2, xzr":
            raise LookupError("unexpected code after 'MAX_DAMAGE_TURN'")
        getint = insns[k + 2].operands[0].imm
        # echelon: mov w9, #10000 ; mul xE, xT, x9   (the register then holds tier x 10,000)
        k2 = next(n for n in range(k, len(insns) - 1)
                  if insns[n].mnemonic == "mov" and insns[n].op_str == "w9, #0x2710")
        ech = next(i for i in insns[k2 + 1:k2 + 6] if i.mnemonic == "mul" and i.op_str.endswith(", x9"))
        ech_reg = word_at(data, seg, ech.address) & 31
        # score multiply: ldr x0, [sp, #A] ; ldr x1, [sp, #B] ; add x2, sp, #A ; mov x8, x19 ; bl MULTIPLY
        score_site = bonus_off = None
        for n in range(index[ech.address], len(insns) - 5):
            a, b, c, d = insns[n:n + 4]
            if (a.mnemonic, b.mnemonic, c.mnemonic, d.mnemonic) == ("ldr", "ldr", "add", "mov") \
                    and a.op_str.startswith("x0, [sp") and b.op_str.startswith("x1, [sp") \
                    and c.op_str.startswith("x2, sp") and insns[n + 4].mnemonic == "bl":
                score_site, bonus_off = a.address, b.operands[1].mem.disp
                break
        if score_site is None:
            raise LookupError("score multiply not found")
        # the echelon register must survive from the mul to the score site
        for i in insns[index[ech.address] + 1:index[score_site]]:
            if i.mnemonic != "bl" and i.op_str.split(",")[0].strip() == f"x{ech_reg}":
                raise LookupError("echelon register is overwritten before the score site")
        # battle record: GradeId gets `mov x0, <tier>` right before its key ...
        k = after("cH15BhQ0")
        grade_site = next(i.address for i in reversed(insns[k - 8:k])
                          if i.mnemonic == "mov" and i.op_str.startswith("x0, x"))
        # ... and ArchiveInfo / EvaluationItem are built from std::string("") right before theirs.
        empty_sites = {}
        for key in ("wF5Ac6ey", "5EWcu4M8"):
            k = after(key)
            call = next(n for n in range(k - 1, k - 9, -1)
                        if insns[n].mnemonic == "bl" and insns[n].operands[0].imm == strctor)
            if named.get(insns[call - 2].address) != "" or insns[call - 1].op_str != "x0, sp, #0x30" \
                    and not insns[call - 1].op_str.startswith("x0, sp"):
                raise LookupError(f"{key} is no longer built from an empty string")
            empty_sites[key] = insns[call].address
    except (LookupError, StopIteration) as exc:
        return {"error": f"score code changed: {exc}"}
    # the reward loop before it: cmp xPaid, xLevel ; str xLevel, [sp, #LIMIT] ; b.ge <after the loop>
    before = disasm(data, seg, site - 0x1000, site)
    paid = [a for a, t in string_refs(before).items() if cstr_at(data, seg, t) == "rewarded_level"]
    loops = [k for k in range(len(before) - 2) if paid and before[k].address > min(paid)
             and before[k].mnemonic == "cmp" and before[k + 1].mnemonic == "str" and before[k + 2].mnemonic == "b.ge"
             and before[k].op_str.split(", ")[1] == before[k + 1].op_str.split(", ")[0]
             and before[k + 1].op_str.split(", ")[1] == "[sp"]
    # boss_level is read as: madd x8, xTier, 20, -20 ; ... csinc x2, x8, xzr, ne ; bl GETINT
    tier = [i for i in before if i.mnemonic == "madd" and i.op_str.startswith("x8, ")]
    # ... from the open battle's record: the `add x0, sp, #REC` between them (the results are in another one)
    record = [i.operands[2].imm for i in before if tier and tier[-1].address < i.address < tier[-1].address + 24
              and i.mnemonic == "add" and i.op_str.startswith("x0, sp, #")]
    if len(paid) != 2 or len(loops) != 1 or len(record) != 1:
        return {"error": f"level reward loop changed ({len(paid)}, {len(loops)}, {len(tier)})"}
    k = loops[0]
    w_cmp, w_str = (word_at(data, seg, before[k + n].address) for n in (0, 1))
    pay_end = before[k + 2].operands[0].imm
    w_end = word_at(data, seg, pay_end)
    tier_reg = (word_at(data, seg, tier[-1].address) >> 5) & 31
    if not paid[0] < before[k].address < paid[1] < pay_end or w_end & 0x9F00001F != 0x90000001 \
            or not 19 <= (w_cmp >> 16) & 31 <= 28 or not 19 <= tier_reg <= 28:
        return {"error": "level reward loop changed"}
    pay = {"pay_site": before[k].address, "pay_end": pay_end, "paid_reg": (w_cmp >> 5) & 31,
           "limit_reg": (w_cmp >> 16) & 31, "limit_off": before[k + 1].operands[1].mem.disp, "tier_reg": tier_reg, "record": record[0],
           "end_page": next(i for i in disasm(data, seg, pay_end, pay_end + 4)).operands[1].imm}
    return {**pay, "site": site, "level_reg": level_reg, "obj": obj, "strctor": strctor, "lookup": lookup,
            "getint": getint, "ech_reg": ech_reg, "score_site": score_site, "bonus_off": bonus_off,
            "grade_site": grade_site, "archive_site": empty_sites["wF5Ac6ey"],
            "eval_site": empty_sites["5EWcu4M8"]}


# ---- the new code -----------------------------------------------------------------------------------------

def build_cave(cave: int, f: dict) -> tuple:
    """The new routines; returns (instruction words, string data placed after them, entry points)."""
    a = Asm(cave)
    nvals = len(BATTLE_VALUES)
    slot = {k: 8 * i for i, (_, k) in enumerate(BATTLE_VALUES)}
    out_perf, out_max = 8 * nvals, 8 * nvals + 8
    cat_keys = [k for k, *_ in SCORING] + [TURNS[0]]
    cat_cap = {k: cap for k, _, _, cap in SCORING} | {TURNS[0]: TURNS[3]}
    pts = {k: out_max + 8 + 8 * i for i, k in enumerate(cat_keys)}   # per-category points, -1 if not reported
    out_size = (out_max + 8 + 8 * len(cat_keys) + 15) & ~15

    # grade(x0 = points, x1 = maximum) -> x0 = client grade id (1 S+ .. 5 C), -1 if not reported (leaf)
    a.label("grade")
    a.emit(movz(9, GRADE_C)); a.branch("cbz", "grade_c", 1)
    a.emit(cmp_imm(0, 0)); a.branch("b.cond", "grade_none", "lt")
    a.emit(movz(10, 100), mul(10, 0, 10))
    for pct, gid, _ in sorted(GRADES):
        a.emit(movz(11, pct), mul(11, 1, 11), cmp_reg(10, 11), movz(12, gid), csel(9, 12, 9, "ge"))
    a.label("grade_c")
    a.emit(mov_reg(0, 9), ret())
    a.label("grade_none")
    a.emit(movn(0, 0), ret())

    # collect(x0 = request object, x1 = out array) -> x0 = performance, x1 = maximum; out[] = values, perf, max
    a.label("collect")
    frame = 0x60
    a.emit(sub_imm(SP, SP, frame), stp_off(29, 30, SP, 0x50), add_imm(29, SP, 0x50))
    a.emit(stp_off(19, 20, SP, 0x20), stp_off(21, 22, SP, 0x30), stp_off(23, 24, SP, 0x40))
    a.emit(mov_reg(19, 0), mov_reg(20, 1))
    a.emit(add_imm(0, SP, 0)); a.load_str(1, "achievements"); a.call(f["strctor"])  # 24-byte std::string at sp
    a.emit(mov_reg(0, 19), add_imm(1, SP, 0)); a.call(f["lookup"]); a.emit(mov_reg(21, 0))
    for n, (src, key) in enumerate(BATTLE_VALUES):
        a.emit(movn(0, 0), str_x(0, 20, slot[key]))
        if src == "ach":
            a.branch("cbz", f"v{n}", 21)
            a.emit(mov_reg(0, 21))
        else:
            a.emit(mov_reg(0, 19))
        a.load_str(1, key); a.emit(movn(2, 0)); a.call(f["getint"]); a.emit(str_x(0, 20, slot[key]))
        a.label(f"v{n}")
    a.emit(movz(22, 0), movz(23, 0))                         # x22 = points, x23 = maximum
    for n, (key, mul_, div_, cap) in enumerate(SCORING):
        a.emit(movn(9, 0), str_x(9, 20, pts[key]))
        a.emit(ldr_x(9, 20, slot[key]), cmp_imm(9, 0)); a.branch("b.cond", f"s{n}", "lt")
        a.emit(*mov64(10, mul_), mul(9, 9, 10), *mov64(10, div_), sdiv(9, 9, 10))
        a.emit(*mov64(10, cap), cmp_reg(9, 10), csel(9, 9, 10, "lt"))
        a.emit(add_reg(22, 22, 9), add_reg(23, 23, 10), str_x(9, 20, pts[key]))
        a.label(f"s{n}")
    key, par, step, cap = TURNS
    a.emit(movn(9, 0), str_x(9, 20, pts[key]))
    a.emit(ldr_x(9, 20, slot[key]), cmp_imm(9, 0)); a.branch("b.cond", "turns", "lt")
    a.emit(sub_imm(9, 9, par), cmp_imm(9, 0), csel(9, 9, ZR, "gt"))        # extra turns
    a.emit(*mov64(10, step), mul(9, 9, 10), *mov64(10, cap), sub_reg(9, 10, 9))
    a.emit(cmp_imm(9, 0), csel(9, 9, ZR, "gt"), add_reg(22, 22, 9), add_reg(23, 23, 10))
    a.emit(str_x(9, 20, pts[key]))
    a.label("turns")
    a.emit(str_x(22, 20, out_perf), str_x(23, 20, out_max), mov_reg(0, 22), mov_reg(1, 23))
    a.emit(ldp_off(19, 20, SP, 0x20), ldp_off(21, 22, SP, 0x30), ldp_off(23, 24, SP, 0x40))
    a.emit(ldp_off(29, 30, SP, 0x50), add_imm(SP, SP, frame), ret())

    # level(): called from the level site; returns x0 = next level and logs the fight.
    a.label("level")
    outgoing = 8 * ((nvals + 4) - 5)               # log values beyond x3-x7 go on the stack
    outgoing = (outgoing + 15) & ~15
    vals = outgoing
    frame = (vals + out_size + 0x20 + 15) & ~15
    save = vals + out_size
    obj = f["obj"] + frame
    if obj >= 4096 or frame >= 512:
        raise ValueError("stack offsets out of range")
    a.emit(sub_imm(SP, SP, frame), stp_off(29, 30, SP, save + 0x10), add_imm(29, SP, save + 0x10))
    a.emit(stp_off(19, 20, SP, save), mov_reg(19, f["level_reg"]))
    a.emit(add_imm(0, SP, obj), add_imm(1, SP, vals)); a.branch("bl", "collect", None)
    # x20 = jump for the overall grade
    a.branch("bl", "grade", None)
    a.emit(movz(20, JUMP_C))
    for _, gid, jump in GRADES:
        a.emit(cmp_imm(0, gid), movz(11, jump), csel(20, 11, 20, "eq"))
    a.emit(add_reg(20, 19, 20), movz(9, MAX_LEVEL), cmp_reg(20, 9), csel(20, 20, 9, "lt"))
    # log: level, values..., perf, max, next
    loads = [("reg", 19)] + [("slot", vals + slot[k]) for _, k in BATTLE_VALUES] + \
        [("slot", vals + out_perf), ("slot", vals + out_max), ("reg", 20)]
    for i, (kind, v) in enumerate(loads):
        if i < 5:
            a.emit(mov_reg(3 + i, v) if kind == "reg" else ldr_x(3 + i, SP, v))
        else:
            a.emit(mov_reg(9, v) if kind == "reg" else ldr_x(9, SP, v), str_x(9, SP, 8 * (i - 5)))
    a.emit(movz(0, ANDROID_LOG_INFO)); a.load_str(1, LOG_TAG); a.load_str(2, LOG_FORMAT)
    a.call(f["log_print"])
    a.emit(mov_reg(0, 20), ldp_off(19, 20, SP, save), ldp_off(29, 30, SP, save + 0x10))
    a.emit(add_imm(SP, SP, frame), ret())

    # pay_to(): replaces `cmp xPaid, xLevel` before the reward loop. Raises xLevel (the loop's limit, not read again
    # after the loop) to the last level below the next selectable one, and leaves the flags of the same compare.
    a.label("pay_to")
    frame = (out_size + 0x20 + 15) & ~15
    save = out_size
    obj = f["obj"] + frame
    lim = f["limit_reg"]
    if obj >= 4096 or frame >= 512:
        raise ValueError("stack offsets out of range")
    a.emit(sub_imm(SP, SP, frame), stp_off(29, 30, SP, save + 0x10), add_imm(29, SP, save + 0x10))
    a.emit(add_imm(0, SP, obj), add_imm(1, SP, 0)); a.branch("bl", "collect", None)
    a.branch("bl", "grade", None)
    a.emit(movz(9, JUMP_C))
    for _, gid, jump in GRADES:
        a.emit(cmp_imm(0, gid), movz(11, jump), csel(9, 11, 9, "eq"))
    a.emit(add_reg(9, lim, 9), sub_imm(9, 9, 1), movz(10, MAX_LEVEL - 1), cmp_reg(9, 10), csel(9, 9, 10, "lt"))
    a.emit(cmp_reg(9, lim), csel(lim, 9, lim, "gt"))         # clearing 99 pays 99
    a.emit(ldp_off(29, 30, SP, save + 0x10), add_imm(SP, SP, frame))
    a.emit(cmp_reg(f["paid_reg"], lim), ret())

    # pay_end(): first instruction after the reward loop. The server goes on to use the loop's limit as the level just
    # cleared, so read that from the request again (same default as the server's own read), then do the replaced adrp.
    a.label("pay_end")
    frame = 0x20
    a.emit(sub_imm(SP, SP, frame), stp_off(29, 30, SP, 0x10), add_imm(29, SP, 0x10), str_x(8, SP, 0))
    a.emit(movz(9, 20), mul(9, f["tier_reg"], 9), sub_imm(2, 9, 20))
    a.emit(cmp_imm(f["tier_reg"], 1), csel(2, 2, ZR, "ne") | 0x400)   # csinc x2, x2, xzr, ne
    a.emit(add_imm(0, SP, f["record"] + frame)); a.load_str(1, "boss_level"); a.call(f["getint"])
    a.emit(str_x(0, SP, f["limit_off"] + frame)); a.emit(adrp(a.pc(), 1, f["end_page"]))
    a.emit(ldr_x(8, SP, 0), ldp_off(29, 30, SP, 0x10), add_imm(SP, SP, frame), ret())

    # score(): called from the score site; returns x0 = performance + echelon, x1 = min(bonus, cap).
    a.label("score")
    frame = (out_size + 0x20 + 15) & ~15
    save = out_size
    obj = f["obj"] + frame
    bonus = f["bonus_off"] + frame
    if obj >= 4096 or bonus >= 32768 or frame >= 512:
        raise ValueError("stack offsets out of range")
    a.emit(sub_imm(SP, SP, frame), stp_off(29, 30, SP, save + 0x10), add_imm(29, SP, save + 0x10))
    a.emit(stp_off(19, 20, SP, save))
    a.emit(add_imm(0, SP, obj), add_imm(1, SP, 0)); a.branch("bl", "collect", None)
    a.emit(add_reg(0, 0, f["ech_reg"]))
    a.emit(ldr_x(1, SP, bonus), *mov64(9, BONUS_CAP), cmp_reg(1, 9), csel(1, 1, 9, "lt"))
    a.emit(ldp_off(19, 20, SP, save), ldp_off(29, 30, SP, save + 0x10), add_imm(SP, SP, frame), ret())

    # overall_grade(): replaces `mov x0, <tier>` before the archive's GradeId; returns x0 = grade id.
    a.label("overall_grade")
    frame = (out_size + 0x20 + 15) & ~15
    save = out_size
    obj = f["obj"] + frame
    if obj >= 4096 or frame >= 512:
        raise ValueError("stack offsets out of range")
    # The server sets x8 (the result address for its int-to-string call) *before* this site, so keep it.
    a.emit(sub_imm(SP, SP, frame), stp_off(29, 30, SP, save + 0x10), add_imm(29, SP, save + 0x10))
    a.emit(str_x(8, SP, save))
    a.emit(add_imm(0, SP, obj), add_imm(1, SP, 0)); a.branch("bl", "collect", None)
    a.branch("bl", "grade", None)
    a.emit(ldr_x(8, SP, save), ldp_off(29, 30, SP, save + 0x10), add_imm(SP, SP, frame), ret())

    # archive_info(x0 = std::string to construct): replaces std::string("") for the archive's ArchiveInfo with
    # "category:grade:points:0,..." for each DISPLAY row.
    a.label("archive_info")
    outgoing = 8 * (2 * len(DISPLAY) - 5)
    outgoing = (outgoing + 15) & ~15
    save = outgoing                        # x19, x20, x29/x30 (0x20 bytes)
    arr = save + 0x20
    rows = arr + out_size                  # grade, points per row
    buf = rows + 16 * len(DISPLAY)
    frame = (buf + 256 + 15) & ~15
    obj = f["obj"] + frame
    if obj >= 4096 or buf >= 4096:
        raise ValueError("stack offsets out of range")
    a.emit(sub_imm(SP, SP, frame), stp_off(29, 30, SP, save + 0x10), add_imm(29, SP, save + 0x10))
    a.emit(stp_off(19, 20, SP, save), mov_reg(19, 0))
    a.emit(add_imm(0, SP, obj), add_imm(1, SP, arr)); a.branch("bl", "collect", None)
    for n, (key, _) in enumerate(DISPLAY):
        a.emit(ldr_x(20, SP, arr + pts[key]), mov_reg(0, 20), *mov64(1, cat_cap[key]))
        a.branch("bl", "grade", None)
        a.emit(str_x(0, SP, rows + 16 * n))
        a.emit(cmp_imm(20, 0), csel(20, 20, ZR, "gt"), str_x(20, SP, rows + 16 * n + 8))
    for i in range(2 * len(DISPLAY)):
        if i < 5:
            a.emit(ldr_x(3 + i, SP, rows + 8 * i))
        else:
            a.emit(ldr_x(9, SP, rows + 8 * i), str_x(9, SP, 8 * (i - 5)))
    a.emit(add_imm(0, SP, buf), movz(1, 256)); a.load_str(2, ARCHIVE_FORMAT); a.call(f["snprintf"])
    a.emit(mov_reg(0, 19), add_imm(1, SP, buf)); a.call(f["strctor"])
    a.emit(ldp_off(19, 20, SP, save), ldp_off(29, 30, SP, save + 0x10), add_imm(SP, SP, frame), ret())

    # evaluation_item(x0 = std::string to construct): replaces std::string("") for EvaluationItem.
    a.label("evaluation_item")
    a.load_str(1, EVALUATION_ITEM); a.tail(f["strctor"])

    code, blob = a.finish()
    return code, blob, {k: a.labels[k] for k in ("level", "pay_to", "pay_end", "score", "overall_grade", "archive_info",
                                                  "evaluation_item")}


def live_after(data: bytes, seg: dict, resume: int, returns: set, keep: set) -> list:
    """Caller-saved registers the server reads after our call returns (at `resume`) before writing them,
    other than `returns` (what our routine hands back) and `keep` (what it saves and restores).
    Our routines call other functions, so any such register would arrive clobbered."""
    from capstone import arm64_const as A
    caller_saved = {getattr(A, f"ARM64_REG_X{n}") for n in range(19)} | \
        {getattr(A, f"ARM64_REG_W{n}") for n in range(19)}
    name = {getattr(A, f"ARM64_REG_X{n}"): n for n in range(19)} | {getattr(A, f"ARM64_REG_W{n}"): n for n in range(19)}
    written, bad = set(), []
    for i in disasm(data, seg, resume, resume + 4 * 12):
        reads, writes = i.regs_access()
        for r in reads:
            if r in caller_saved and name[r] not in written and name[r] not in returns | keep:
                bad.append(f"x{name[r]} at {i.address:#x} ({i.mnemonic} {i.op_str})")
        if i.mnemonic in ("bl", "blr", "b", "br", "ret"):
            # x8 is the hidden result-address argument; the compiler often sets it well before the call
            if i.mnemonic in ("bl", "blr") and 8 not in written and 8 not in returns | keep:
                bad.append(f"x8 (result address) at {i.address:#x} ({i.mnemonic} {i.op_str})")
            break
        written |= {name[r] for r in writes if r in name}
    return bad


def check_words(words: list, base: int) -> list:
    """Disassemble generated code; fails if capstone can't decode every word."""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_ARM64, capstone.CS_MODE_ARM)
    blob = b"".join(struct.pack("<I", w) for w in words)
    out = list(md.disasm(blob, base))
    if len(out) != len(words):
        sys.exit("Native Clash patch: generated code did not disassemble cleanly")
    return [f"{i.address:x}: {i.mnemonic} {i.op_str}" for i in out]


def patch_scoring(data: bytearray, check_only: bool, verbose: bool) -> None:
    name = "Clash scoring, grade and level jump"
    seg = server_segment(bytes(data))
    found = find_sites(bytes(data), seg)
    if "error" in found:
        sys.exit(f"Native Clash patch: {found['error']} ({name}). Either this library is already patched "
                 "(run it on a fresh decode) or upstream changed the server; re-derive the pattern.")
    found["log_print"] = plt_stub(bytes(data), "__android_log_print")
    found["snprintf"] = plt_stub(bytes(data), "snprintf")
    cave_off = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave_off - seg["offset"] + seg["vaddr"]
    words, blob, entry = build_cave(cave_va, found)
    code_end = cave_off + 4 * len(words)
    cave_end = code_end + len(blob)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if cave_end > (min(later) if later else len(data)) or any(data[cave_off:cave_end]):
        sys.exit(f"Native Clash patch: no free space after the server segment ({name}).")

    site, score = found["site"], found["score_site"]
    patches = [
        (site, [bl(site, entry["level"]), nop(), nop(), word_at(bytes(data), seg, site + 12), nop()]),
        (found["pay_site"], [bl(found["pay_site"], entry["pay_to"])]),
        (found["pay_end"], [bl(found["pay_end"], entry["pay_end"])]),
        (score, [bl(score, entry["score"]), nop()]),      # replaces the two loads before the multiply
        (found["grade_site"], [bl(found["grade_site"], entry["overall_grade"])]),
        (found["archive_site"], [bl(found["archive_site"], entry["archive_info"])]),
        (found["eval_site"], [bl(found["eval_site"], entry["evaluation_item"])]),
    ]
    # what each routine returns (x0 / x1) and saves itself; every other caller-saved register must be dead
    contract = {found["pay_site"]: (set(), set()), found["pay_end"]: ({1}, {8}), site: ({0}, set()), score: ({0, 1}, set()), found["grade_site"]: ({0}, {8}),
                found["archive_site"]: ({0}, set()), found["eval_site"]: ({0}, set())}
    for at, ws in patches:
        returns, keep = contract[at]
        bad = live_after(bytes(data), seg, at + 4, returns, keep)
        if bad:
            sys.exit(f"Native Clash patch: registers still in use after the call at {at:#x}: " + ", ".join(bad))
    listing = [line for at, ws in patches for line in check_words(ws, at)] + check_words(words, cave_va)
    if verbose:
        print("\n".join("    " + line for line in listing))
    if check_only:
        print(f"  Would patch {name}: sites " + ", ".join(f"{at:#x}" for at, _ in patches)
              + f", new code at {cave_va:#x} ({len(words)} instructions)")
        return
    for at, ws in patches:
        for i, w in enumerate(ws):
            struct.pack_into("<I", data, at - seg["vaddr"] + seg["offset"] + 4 * i, w)
    for i, w in enumerate(words):
        struct.pack_into("<I", data, cave_off + 4 * i, w)
    data[code_end:cave_end] = blob
    size = cave_end - seg["offset"]
    struct.pack_into("<QQ", data, seg["at"] + 0x20, size, size)  # p_filesz, p_memsz
    print(f"  Patched libgame.so: {name} ({len(patches)} sites, new code at {cave_va:#x})")


def patch_friends_ex3(data: bytearray, symbols: dict, check_only: bool, verbose: bool) -> None:
    """Default every ReinforcementInfo (friends/companions) to EX+3 (nvExLv=3) and Lv.130 cap (limitExLvNum=10)."""
    name = "Friends always EX+3 (ReinforcementInfo nvExLv=3, limitExLvNum=10)"
    sym = "_ZN17ReinforcementInfoC1Ev"
    if sym not in symbols:
        sys.exit(f"Native Clash patch: symbol {sym} not found ({name}).")
    start, size = symbols[sym]
    body = bytes(data[start:start + size])
    # str wzr, [x19, #0x4d8] ; str wzr, [x19, #0x2ac] ; ldr x8, [x23, #0x28]
    pattern = bytes.fromhex("7fda04b9" "7fae02b9" "e81640f9")
    hits = [i for i in range(0, size - len(pattern) + 1, 4) if body[i:i + len(pattern)] == pattern]
    if len(hits) != 1:
        sys.exit(f"Native Clash patch: expected 1 match in {sym}, found {len(hits)} ({name}).")
    patch_site = start + hits[0] + 4  # str wzr, [x19, #0x2ac]

    seg = server_segment(bytes(data))
    cave_off = (seg["offset"] + seg["filesz"] + 15) & ~15
    cave_va = cave_off - seg["offset"] + seg["vaddr"]
    words = [
        0x52800068,  # mov w8, #3
        0xB9027A68,  # str w8, [x19, #0x278]  (nvExLv = 3)
        0x52800148,  # mov w8, #10
        0xB902AE68,  # str w8, [x19, #0x2ac]  (limitExLvNum = 10)
        b(cave_va + 16, patch_site + 4),
    ]
    cave_end = cave_off + 4 * len(words)
    later = [p["offset"] for p in program_headers(bytes(data)) if p["offset"] > seg["offset"]]
    if cave_end > (min(later) if later else len(data)) or any(data[cave_off:cave_end]):
        sys.exit(f"Native Clash patch: no free space after the server segment ({name}).")

    jump_word = b(patch_site, cave_va)
    listing = check_words([jump_word], patch_site) + check_words(words, cave_va)
    if verbose:
        print("\n".join("    " + line for line in listing))
    if check_only:
        print(f"  Would patch {name}: site {patch_site:#x} -> cave {cave_va:#x}")
        return
    struct.pack_into("<I", data, patch_site, jump_word)
    for i, w in enumerate(words):
        struct.pack_into("<I", data, cave_off + 4 * i, w)
    new_size = cave_end - seg["offset"]
    struct.pack_into("<QQ", data, seg["at"] + 0x20, new_size, new_size)
    print(f"  Patched libgame.so: {name} (site {patch_site:#x}, cave {cave_va:#x})")


def apply(lib: Path, check_only: bool = False, verbose: bool = False) -> None:
    data = bytearray(lib.read_bytes())
    symbols = dynamic_symbols(bytes(data))
    for p in CLIENT_PATCHES:
        if p["symbol"] not in symbols:
            sys.exit(f"Native Clash patch: symbol {p['symbol']} not found ({p['name']}).")
        start, size = symbols[p["symbol"]]
        body = bytes(data[start:start + size])
        hits = [i for i in range(0, size - len(p["find"]) + 1, 4) if body[i:i + len(p["find"])] == p["find"]]
        if len(hits) != 1:
            sys.exit(f"Native Clash patch: expected 1 match in {p['symbol']}, found {len(hits)} ({p['name']}). "
                     "Either it is already patched (use a fresh decode) or upstream changed this function.")
        at = start + hits[0]
        if check_only:
            print(f"  Would patch {p['name']} at file offset {at:#x}")
            continue
        data[at:at + len(p["replace"])] = p["replace"]
        print(f"  Patched libgame.so: {p['name']} (file offset {at:#x})")
    patch_scoring(data, check_only, verbose)
    patch_friends_ex3(data, symbols, check_only, verbose)
    if not check_only:
        lib.write_bytes(bytes(data))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path, help="path to libgame.so")
    ap.add_argument("--check", action="store_true", help="only report where the patches would go")
    ap.add_argument("--verbose", action="store_true", help="print the generated instructions")
    args = ap.parse_args()
    apply(args.lib, args.check, args.verbose)


if __name__ == "__main__":
    main()
