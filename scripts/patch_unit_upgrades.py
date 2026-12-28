#!/usr/bin/env python3
"""Give older units an EX Bonus and an NV+ awakening (house rules).

Follows what the game did for its own older units: the NV+ form keeps the unit's skills, gets better stats, level
130 and ten more limit burst levels. Nothing changes for a unit that isn't awakened, except the new EX Bonus tab.

  python3 scripts/patch_unit_upgrades.py --base <data folder> [<older data folder> ...] \\
    --art <folder with the game's unit archives> --out mods/custom-r22

--base lists data folders, newest first; the first one that has a file is used. Only changed files are written.
The game looks for a unit's art under its own ID, so the NV+ forms get a copy of the art. It goes in ART_HOME, a
small archive, to keep downloads small. --art needs that one and each unit's own ("art"), as Elvlin ships them
(native/common_lang/sd/unit in his data packs, or files/common_lang/sd/unit on a device).
"""
import argparse
import json
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpk  # noqa: E402
from patch_ability_awakenings import patch_mst_text_bin  # noqa: E402

# EX Bonus: (stat 1-6 = HP, MP, ATK, DEF, MAG, SPR), draws, gain per draw. The usual size in the original game.
BOX = [(1, 10, 50), (2, 2, 25), (3, 2, 25), (4, 2, 25), (5, 2, 25), (6, 2, 25)]
BOX_ID, NUMBER = 1_810_000_000, 8501  # first new EX Bonus row ID and unit list number: never reuse one
LEADER_ID = 1_819_000_000  # first new leader skill ID, used for the skill and its ability (+ slot)

ART_HOME = "Ver3_unit21_common.cpk"

PEARL = "1209002041"  # Azure Pearl, the regular kind that 21 of the game's own units use
HIT, EVOKE, SKILL = (1, 6), (124, 7), (136, 3)  # limit burst effects that get stronger: (effect, position of its power)
BUFF_ATK, BUFF_MAG = (3, 0), (3, 2)

# forms: base and shifted unit ID. main: main stat at NV+ (the other stats go up 10%, as in the game).
# lb: for each form, what gets stronger: {effect: (power at level 40, at level 50)}, damage in hundredths.
# Everything else about a limit burst (breaks, element effects, turns) stays, as in most of the game's own upgrades.
UNITS = [
    {
        "name": "True King Noctis",
        "slot": 0,  # position in the ID blocks above: never change or reuse
        "forms": ("215003107", "215003117"),
        "art": "Ver2_unit26_common.cpk",
        "main": {"ATK": 400},
        "fragment": "250025000",
        # Same as Sword Saint Orlandeau, who starts from the same 350x and 430x
        "lb": ({HIT: (35000, 72000)}, {HIT: (43000, 80000)}),
        # ATK/MAG for the party, as strong as Chosen Future King Noctis's and Lunafreya's; was 750, or 1000 in morale
        # battles. Same units and DEF/SPR as before, and only for the NV+ forms.
        "leader": {
            "old": "750&1000,200&750,750&1000,200&750,", "new": "1250&1250,200&750,1250&1250,200&750,",
            "text": "Boost ATK and MAG by 1,250% and DEF and SPR by 200% (750% in morale battles) for Royal Arms, "
                    "CW - Light, CW - Support, and light category units",
        },
    },
    {
        "name": "SeeD's Blue Mage Quistis",
        "slot": 1,
        "forms": ("208002607", "208002617"),
        "art": "Ver4_unit24_common.cpk",
        "main": {"MAG": 365},
        "fragment": "250017900",
        # Just under Dark Dragon Buffon and Hell Ice Emperor Vlad (290x and 320x)
        "lb": ({EVOKE: (4000, 24000)}, {EVOKE: (9000, 29000)}),
    },
    {
        "name": "Expert Sharpshooter Irvine",
        "slot": 2,
        "forms": ("208002707", "208002717"),
        "art": "Ver4_unit24_common.cpk",
        "main": {"ATK": 380},
        "fragment": "250018200",
        # His limit bursts power up Armor Shot, which counts double because it ignores half of DEF
        "lb": ({SKILL: (12500, 27500)}, {SKILL: (25000, 40000)}),
    },
    {
        "name": "Chosen King's Tactician Ignis",
        "slot": 3,
        "forms": ("215003307", "215003317"),
        "art": "Ver2_unit26_common.cpk",
        "main": {"ATK": 380},
        "fragment": "250025100",
        # First form: his dagger skills were already strong, so a small step. Shifted: a better boost for the party.
        "lb": ({SKILL: (80000, 90000)}, {BUFF_ATK: (300, 350), BUFF_MAG: (300, 350), SKILL: (6000, 21000)}),
    },
    {
        "name": "Chosen King's Shield Gladiolus",
        "slot": 4,
        "forms": ("215003207", "215003217"),
        "art": "Ver2_unit26_common.cpk",
        "main": {"ATK": 380},
        "fragment": "250025400",
        "lb": ({HIT: (28000, 65000)}, {HIT: (38000, 75000)}),  # the same step up as Noctis
    },
    {
        "name": "Chosen King's Friend Prompto",
        "slot": 5,
        "forms": ("215003407", "215003417"),
        "art": "Ver2_unit26_common.cpk",
        "main": {"ATK": 380},
        "fragment": "250025300",
        "lb": ({HIT: (25000, 62000)}, {HIT: (30000, 67000)}),  # the same step up as Noctis
    },
]

STATS = {"HP": "em5hx4FX", "MP": "L0MX7edB", "ATK": "o7Ynu1XP", "DEF": "6tyb58Kc", "MAG": "Y9H6TWnv", "SPR": "sa8Ewx3H"}
UNIT, SERIES, PLUS = "3HriTp6B", "woghJa61", "5Mgpv8hJ"
TABLES = {  # stem: name of the decoded copy
    "SsidX62G": "F_UNIT_MST", "60FtuAhp": "F_UNIT_CLASS_UP_MST", "0vf1STU2": "F_NV_EX_CLASS_UP_MST",
    "w5JFGPh3": "F_SACRIFICE_MST", "Da62x85q": "F_UNIT_EXPLAIN_MST", "0EvyjKh8": "F_LIMITBURST_LV_MST",
    "3qXSNfD9": "F_UNIT_EX_BONUS_MST", "pm3gDMG0": "F_UNIT_SERIES_NV_PIECE_MST",
    "hJRV5oB0": "F_LEADER_SKILL_MST", "TK61DudV": "F_ABILITY_MST", "7FGj2bCh": "F_ABILITY_EXPLAIN_MST",
}
LB_TABLE = "c5T4PIyL"  # F_LIMITBURST_MST, only read
INDEXES = {"0EvyjKh8": ("PR2HIc71", "7wV3QZ80"), "Da62x85q": (UNIT,), "w5JFGPh3": (SERIES,)}
TEXTS = {  # key prefix: (file, number in mst_text.bin, decoded copy)
    "MST_UNIT_NAME_": ("Ver229_sZE3Lhgj.dat", 123, "F_TEXT_UNITS_NAME"),
    "MST_UNIT_EXPLAIN_DESCRIPTION_": ("Ver230_w6U2ntyZ.dat", 125, "F_TEXT_UNIT_DESCRIPTION"),
}
SKILL_TEXTS = {
    "MST_ABILITY_NAME_": ("Ver252_eSB5Ry3E.dat", 1, "F_TEXT_ABILITY_NAME"),
    "MST_ABILITY_SHORTDESCRIPTION_": ("Ver269_8GJBzdQV.dat", 0, "F_TEXT_ABILITY_EXPLAIN_SHORT"),
}


def plus_id(unit: str) -> str:
    return unit[:-2] + str(int(unit[-2]) + 2) + unit[-1]


class Tables:
    def __init__(self, bases: list[Path], out: Path):
        self.bases, self.out, self.raw, self.files, self.added = bases, out, {}, {}, {}

    def find(self, pattern: str) -> Path:
        for base in self.bases:
            if hits := sorted(base.glob(pattern)):
                if len(hits) > 1:
                    sys.exit(f"More than one {pattern} in {base}")
                return hits[0]
        sys.exit(f"No base folder has {pattern}")

    def rows(self, stem: str) -> list[dict]:
        if stem not in self.raw:
            path = self.find(f"native/mst/Ver*_{stem}.dat")
            self.files[stem], self.raw[stem] = path, path.read_bytes()
        return [json.loads(line) for line in self.raw[stem].splitlines() if line.strip()]

    def add(self, stem: str, rows: list[dict]) -> None:
        raw = self.raw[stem]
        text = "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rows) + "\n"
        self.raw[stem] = raw + (b"" if raw.endswith(b"\n") else b"\n") + text.encode()
        self.added[stem] = self.added.get(stem, b"") + text.encode()

    def write_decoded(self, name: str, added: bytes) -> None:
        """The server's own copy of a table: Elvlin's, which has notes and rows of its own, plus our rows."""
        raw = self.find(name).read_bytes()
        self.write(name, raw + (b"" if raw.endswith(b"\n") else b"\n") + added)

    def write(self, name: str, raw: bytes) -> None:
        (self.out / name).parent.mkdir(parents=True, exist_ok=True)
        (self.out / name).write_bytes(raw)


def index(raw: bytes, version: int, stem: str) -> bytes:
    keys, found, pos = INDEXES[stem], [], 0
    for line in raw.splitlines(keepends=True):
        body = line.rstrip(b"\r\n")
        if body:
            row = json.loads(body)
            found.append((*(int(row[k]) for k in keys), pos, len(body)))
        pos += len(line)
    found.sort()  # the game's indexes are sorted by ID
    out = b"".join(struct.pack(f"<{len(keys) + 2}I", *row) for row in found)
    return struct.pack("<IIH", 0xFFBE0000, version, len(found) & 0xFFFF) + out + struct.pack("<I", 0xFFBE)


def entries_of(index_file: bytes, stem: str) -> tuple:
    """An index's header, end mark and entries without their order."""
    size = 4 * (len(INDEXES[stem]) + 2)
    body = index_file[10:-4]
    return index_file[:10], index_file[-4:], sorted(body[i:i + size] for i in range(0, len(body), size))


def lb_effects(kinds: str, effects: str, steps: dict, n: int) -> str:
    """The limit burst's effects at level 40 + n: only the ones in steps change."""
    kinds, parts = kinds.split("@"), effects.split("@")
    if len(kinds) != len(parts):
        sys.exit(f"Limit burst effects don't line up: {kinds} {parts}")
    for (kind, at), (start, top) in steps.items():
        if kinds.count(str(kind)) != 1:
            sys.exit(f"Limit burst effect {kind} not found once in {kinds}")
        i = kinds.index(str(kind))
        values = parts[i].split(",")
        if values[at] != str(start):
            sys.exit(f"Limit burst effect {kind} is {values[at]} at level 40, expected {start}")
        values[at] = str(start + (top - start) * n // 10)
        parts[i] = ",".join(values)
    return "@".join(parts)


def add_text(t: Tables, texts: dict, name: str, key: str, value: bytes) -> None:
    if name not in texts:
        texts[name] = t.find(f"native/localized_texts/en/{name}").read_bytes()
    texts[name] = texts[name].rstrip(b"\n") + b"\n" + key.encode() + b"^" + value + b"\n"


def leader(t: Tables, cfg: dict, old_id: str, texts: dict) -> str:
    """A stronger copy of the unit's leader skill. Returns its ID."""
    new_id, change = str(LEADER_ID + cfg["slot"]), cfg["leader"]
    skills = {r["Uv6Rj1b0"]: r for r in t.rows("hJRV5oB0")}
    abilities = {r["Ga5V42LZ"]: r for r in t.rows("TK61DudV")}
    explain = {r["Ga5V42LZ"]: r for r in t.rows("7FGj2bCh")}
    if new_id in skills or new_id in abilities or new_id in explain:
        sys.exit(f"Leader skill ID {new_id} already used")
    old = skills[old_id]["Ga5V42LZ"]
    effects = abilities[old]["Ha9G5sCS"]
    if not effects.startswith(change["old"]):
        sys.exit(f"{cfg['name']}: leader skill is {effects}, expected {change['old']}")
    t.add("hJRV5oB0", [{**skills[old_id], "Uv6Rj1b0": new_id, "Ga5V42LZ": new_id}])
    t.add("TK61DudV", [{**abilities[old], "Ga5V42LZ": new_id, "Z0EN6jSh": new_id,
                        "Ha9G5sCS": change["new"] + effects.removeprefix(change["old"])}])
    t.add("7FGj2bCh", [{**explain[old], "Ga5V42LZ": new_id}])  # without this row the unit screen crashes
    names, descriptions = (SKILL_TEXTS[k][0] for k in SKILL_TEXTS)
    prefix = f"MST_ABILITY_NAME_{old}^".encode()
    lines = t.find(f"native/localized_texts/en/{names}").read_bytes().splitlines()
    name = next(line for line in lines if line.startswith(prefix)).removeprefix(prefix)
    add_text(t, texts, names, "MST_ABILITY_NAME_" + new_id, name)
    value = change["text"].encode()
    add_text(t, texts, descriptions, "MST_ABILITY_SHORTDESCRIPTION_" + new_id, value + b"^" + value)
    return new_id


def upgrade(t: Tables, cfg: dict, texts: dict) -> None:
    base = cfg["forms"][0]
    units = {r[UNIT]: r for r in t.rows("SsidX62G")}
    number = NUMBER + cfg["slot"] * 4
    new_leader = leader(t, cfg, units[base]["Uv6Rj1b0"], texts) if "leader" in cfg else None
    new_units = []
    for i, uid in enumerate(cfg["forms"]):
        old = units[uid]
        if old[PLUS] != "1" or plus_id(uid) in units:
            sys.exit(f"{cfg['name']} {uid}: not a plain NV, or it already has an NV+ form")
        row = dict(old)
        row.update({UNIT: plus_id(uid), PLUS: "2", "G4L0YIB2": cfg["name"], "cnLF6Cz1": cfg["name"],
                    "JPW8Vs40": plus_id(base), "Z0EN6jSh": str(number), "QLfe23bu": str(number + 1 + i),
                    # level 130, and the cost, growth and limit burst levels of the game's NV+ forms
                    "aU3o2D4t": "130", "0W7g6YXS": "40", "uk6Wh8mw": "7", "19ykfMgL": "5", "ENwn42DV": "50"})
        for stat, col in STATS.items():
            low, high, pot, door = old[col].split(",")
            top = cfg["main"].get(stat) or int(high) * 11 // 10
            row[col] = f"{round(int(low) * top / int(high))},{top},{pot},{door}"
        if new_leader:
            row["Uv6Rj1b0"] = new_leader
        new_units.append(row)
    numbers = {r[k] for r in units.values() for k in ("Z0EN6jSh", "QLfe23bu")}
    if numbers & {r[k] for r in new_units for k in ("Z0EN6jSh", "QLfe23bu")}:
        sys.exit("Unit list number already used")
    t.add("SsidX62G", new_units)

    if any(r[UNIT] == base for r in t.rows("60FtuAhp")):
        sys.exit(f"{cfg['name']} can already be awakened")
    t.add("60FtuAhp", [{UNIT: base, "t74crqAL": plus_id(base), "7UR4J2SE": "3000000",
                        "KCk8u0am": f"20:{PEARL}:300", "9kzo8vjW": "null"}])

    # EX levels of the NV+ form: same costs and stats. Only the unit's own gear is a reward again, as in the game.
    ex = [r for r in t.rows("0vf1STU2") if r["JPW8Vs40"] == base]
    if len(ex) != 3:
        sys.exit(f"{cfg['name']}: expected 3 EX levels, found {len(ex)}")
    keep = lambda rewards: ",".join(r for r in rewards.split(",") if r.startswith(("10:", "27:")) and "27:900020101" not in r)
    t.add("0vf1STU2", [{**r, "JPW8Vs40": plus_id(base), "dX6cor8j": keep(r["dX6cor8j"])} for r in ex])

    for stem, key in (("w5JFGPh3", SERIES), ("Da62x85q", UNIT)):
        have = {r[key]: r for r in t.rows(stem)}
        t.add(stem, [{**have[uid], key: plus_id(uid)} for uid in cfg["forms"]])

    levels = {(r["PR2HIc71"], int(r["7wV3QZ80"])): r for r in t.rows("0EvyjKh8")}
    kinds = {r["PR2HIc71"]: r["2kq0BpnD"] for r in t.rows(LB_TABLE)}
    for uid, steps in zip(cfg["forms"], cfg["lb"]):
        lb = units[uid]["PR2HIc71"]
        last = levels[lb, 40]
        if (lb, 41) in levels:
            sys.exit(f"{cfg['name']}: limit burst {lb} already goes past level 40")
        t.add("0EvyjKh8", [{**last, "7wV3QZ80": str(40 + n), "T3Zcf40Q": str(int(last["T3Zcf40Q"]) + 500 * n),
                            "Ha9G5sCS": lb_effects(kinds[lb], last["Ha9G5sCS"], steps, n)}
                           for n in range(1, 11)])

    boxes = t.rows("3qXSNfD9")
    if any(r[SERIES] == base for r in boxes) or any(r[SERIES] == base for r in t.rows("pm3gDMG0")):
        sys.exit(f"{cfg['name']} already has an EX Bonus")
    box = [{"L3Nx1Jpb": str(BOX_ID + cfg["slot"] * 10 + stat), SERIES: base, "upv38FtD": "1", "xm7c08IS": str(stat),
            "xHZj7Va5": str(draws), "es0Yun3Z": str(gain)} for stat, draws, gain in BOX]
    if {r["L3Nx1Jpb"] for r in boxes} & {r["L3Nx1Jpb"] for r in box}:
        sys.exit("EX Bonus row ID already used")
    t.add("3qXSNfD9", box)
    t.add("pm3gDMG0", [{SERIES: base, "tL6G9egd": cfg["fragment"]}])

    for prefix, (name, _, _) in TEXTS.items():
        if name not in texts:
            texts[name] = t.find(f"native/localized_texts/en/{name}").read_bytes()
        have = dict(line.split(b"^", 1) for line in texts[name].splitlines() if b"^" in line)
        for uid in cfg["forms"]:
            value = have.get((prefix + uid).encode()) or have[(prefix + base).encode()]
            texts[name] = texts[name].rstrip(b"\n") + b"\n" + (prefix + plus_id(uid)).encode() + b"^" + value + b"\n"
    print(f"  {cfg['name']}: " + ", ".join(f"{s} {new_units[0][c].split(',')[1]}" for s, c in STATS.items())
          + "; limit burst " + " / ".join(str([top for _, top in steps.values()]) for steps in cfg["lb"]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, nargs="+", required=True, help="data folders, newest first")
    ap.add_argument("--art", type=Path, required=True, help="folder with the game's unit archives")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    t, texts = Tables(args.base, args.out), {}
    for stem in INDEXES:  # our index writer must reproduce the game's own index first
        t.rows(stem)
        version = int(t.files[stem].name[3:].split("_")[0])
        ours, theirs = index(t.raw[stem], version, stem), t.find(f"native/mst/{stem}.i").read_bytes()
        if entries_of(ours, stem) != entries_of(theirs, stem):
            sys.exit(f"{stem}.i doesn't match its table in the base folders")
        if ours != theirs:  # an early Geralt test pack wrote one in table order
            print(f"  Note: {stem}.i in the base folders isn't sorted by ID; the new one is")
    for cfg in UNITS:
        upgrade(t, cfg, texts)

    art = {}
    for cfg in UNITS:
        archive = (args.art / cfg["art"]).read_bytes()
        files = cpk.listing(archive)
        for uid in cfg["forms"]:
            mine = [name for name in files if uid in name]
            if not {f"unit_anime_{uid}.png", f"unit_cgg_{uid}.csv", f"unit_ills_{uid}.png"} <= set(mine):
                sys.exit(f"{cfg['name']}: {cfg['art']} doesn't have the art of {uid}")
            art.update({name.replace(uid, plus_id(uid)): cpk.read(archive, files[name]) for name in mine})
    t.write(f"native/common_lang/sd/unit/{ART_HOME}", cpk.add_files((args.art / ART_HOME).read_bytes(), art))

    for stem, name in TABLES.items():
        t.write(f"native/mst/{t.files[stem].name}", t.raw[stem])
        t.write_decoded(f"static/mst_decoded/{name}.ndjson", t.added[stem])
        if stem in INDEXES:
            version = int(t.files[stem].name[3:].split("_")[0])
            t.write(f"native/mst/{stem}.i", index(t.raw[stem], version, stem))
    entries, sizes = [], {}
    new_ids = {plus_id(u) for cfg in UNITS for u in cfg["forms"]}
    new_ids |= {str(LEADER_ID + cfg["slot"]) for cfg in UNITS if "leader" in cfg}
    for prefix, (name, number, decoded) in (TEXTS | SKILL_TEXTS).items():
        raw, sizes[number] = texts[name], len(texts[name])
        t.write(f"native/localized_texts/en/{name}", raw)
        lines = [line.split("^") for line in raw.decode("utf-8", "replace").splitlines() if "^" in line]
        new = [p for p in lines if p[0].removeprefix(prefix) in new_ids]
        t.write_decoded(f"static/text_decoded/{decoded}.ndjson", "".join(
            json.dumps({"key": p[0], "v": p[1:3]}, ensure_ascii=False, separators=(",", ":")) + "\n" for p in new).encode())
        entries += [(number, p[0], p[1]) for p in new]
    text_bin = t.find("native/localized_texts/en/mst_text.bin").read_bytes()
    t.write("native/localized_texts/en/mst_text.bin", patch_mst_text_bin(text_bin, entries, sizes))


if __name__ == "__main__":
    main()
