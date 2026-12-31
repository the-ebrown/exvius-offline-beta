#!/usr/bin/env python3
"""Give 39 events back the unit bonuses they had on Global (data only).

The server's tables have none for them. Amounts and units are from the Exvius Wiki, in mods/event_bonuses/bonuses.json.
World of Visions events also need the app patch scripts/patch_native_event_bonus.py. A bonus is a group (the event's battles), rows that give a unit an ability, the ability (a percentage) and its type (which coin).
Raid coins count in tenths (3 = +30%), other coins in percent. EX bonuses: in series events only for the event's own
units, in World of Visions for every Neo Vision unit, as in the events that still have theirs.

  python3 scripts/patch_event_bonuses.py --base DIR [DIR ...] --out PACK_DIR
Each DIR is laid out like a pack; the first that has a file wins. scripts/new_release.py runs this.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_ability_awakenings import patch_mst_text_bin  # noqa: E402

DATA = Path(__file__).resolve().parent.parent / "mods/event_bonuses/bonuses.json"
# area: coin, item and type of the coin bonus; "tenths" for raids; EX+1 to EX+3 bonuses on points and coins, for "all"
# Neo Vision units or the event's "own"; "skip" for story scenes; units as [percent, lowest rarity, names]. If a unit
# fits several rarities, the highest counts.
NV = "NV"
POINTS = {10: "14000001", 15: "9005501", 20: "14000002", 30: "14000003"}  # the game's own event point bonuses
LIMIT = 1800  # the most a party can get, for new types; the wiki has no number, the original exchange events use this
NOT_UNITS = ("7000", "8000")  # stars and story guests have the same names

MST, TEXT, EN = "static/mst_decoded/", "static/text_decoded/", "native/localized_texts/en/"
TEXTS = {  # key: (stem, number in mst_text.bin, decoded copy)
    "ABILITY_NAME": ("9ligF2RJ", 102, "F_TEXT_SEASON_EVENT_ABILITY_NAME"),
    "ABILITY_TYPE_DESCRIPTION": ("q81b55dv", 103, "F_TEXT_SEASON_EVENT_ABILITY_TYPE_DESCRIPTION"),
    "ABILITY_TYPE_NAME": ("xT67VZAS", 104, "F_TEXT_SEASON_EVENT_ABILITY_TYPE_NAME"),
}


class Files:
    def __init__(self, bases: list, out: Path):
        self.bases, self.out = bases, out

    def find(self, pattern: str) -> Path:
        for base in self.bases:
            if hits := sorted(base.glob(pattern)):
                if len(hits) > 1:
                    sys.exit(f"More than one {pattern} in {base}")
                return hits[0]
        sys.exit(f"No base folder has {pattern}")

    def rows(self, pattern: str) -> list:
        return [json.loads(x) for x in self.find(pattern).read_bytes().splitlines() if x.strip()]

    def append(self, pattern: str, lines: list) -> bytes:
        path = self.find(pattern)
        raw = path.read_bytes()
        raw += (b"" if raw.endswith(b"\n") else b"\n") + "".join(x + "\n" for x in lines).encode()
        self.write(path, raw)
        return raw

    def write(self, path: Path, raw: bytes) -> None:
        base = next(b for b in self.bases if path.is_relative_to(b))
        to = self.out / path.relative_to(base)
        to.parent.mkdir(parents=True, exist_ok=True)
        to.write_bytes(raw)


def dump(row: dict) -> str:
    return json.dumps(row, ensure_ascii=False, separators=(",", ":"))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    f = Files(args.base, args.out)

    names = {r["key"].split("_")[-1]: r["v"][0].strip() for r in f.rows(TEXT + "F_TEXT_UNITS_NAME.ndjson")}
    forms = {}  # name: [(unit, is Neo Vision)]
    for r in f.rows(MST + "F_UNIT_MST.ndjson"):
        unit = r["3HriTp6B"]
        if unit in names and not unit.startswith(NOT_UNITS):
            forms.setdefault(names[unit], []).append((unit, r.get("JPW8Vs40", "0") not in ("", "0")))
    missions = {}
    for r in f.rows(MST + "F_MISSION_MST.ndjson"):
        missions.setdefault(r["uv60hgDW"], []).append(r["qo3PECw6"])
    grouped = f.rows(MST + "F_SEASON_EVENT_GROUP_MST.ndjson")
    used, busy = {r["42B7MGIU"] for r in grouped}, {r["6uIYE15X"] for r in grouped}
    abilities = {r["3rXE9wdp"]: r for r in f.rows(MST + "F_SEASON_EVENT_ABILITY_MST.ndjson")}
    types = {r["7WYvz1Ep"]: r for r in f.rows(MST + "F_SEASON_EVENT_ABILITY_TYPE_MST.ndjson")}
    items = {r["key"].split("_")[-1] for r in f.rows(TEXT + "F_TEXT_ITEM_NAME.ndjson")}

    groups, gives, new_abilities, new_types = [], [], [], []
    texts = {k: {} for k in TEXTS}
    have = {k: f.find(f"{EN}Ver*_{stem}.dat").read_bytes() for k, (stem, _, _) in TEXTS.items()}

    def text(kind: str, key: str, value: str) -> None:
        if f"MST_SEASON_EVENT_{kind}_{key}^".encode() not in have[kind]:
            texts[kind][key] = value

    for area, e in json.loads(DATA.read_text()).items():
        group = str(990000000 + int(area))
        battles = [m for m in sorted(missions.get(area, [])) if m not in e.get("skip", [])]
        if not battles or group in used or busy & set(battles):
            sys.exit(f"{e['name']}: no battles, or a new release already gives it bonuses")
        if e["item"] not in items:
            sys.exit(f"{e['name']}: no item {e['item']}")
        groups += [{"42B7MGIU": group, "pvS5A4kE": group, "89EvGKHx": "2", "6uIYE15X": m} for m in battles]
        per, kind = (10, f"20:{e['item']}:") if e.get("tenths") else (1, f"{e['item']}:")
        if own := types.get(e["type"]):
            if not own["YM5b90qZ"].startswith(kind) or own["uHG25vSN"] != ("7" if per == 10 else "2"):
                sys.exit(f"{e['name']}: type {e['type']} is for another coin")
        else:
            new_types.append({"7WYvz1Ep": e["type"], "G4L0YIB2": f"{e['coin']} Bonus",
                              "6uvHX2JG": "Increase the coins from battles.", "uHG25vSN": "2", "89EvGKHx": "1",
                              "YM5b90qZ": f"{e['item']}:{LIMIT}"})
        text("ABILITY_TYPE_NAME", e["type"], f"{e['coin']} Bonus")
        text("ABILITY_TYPE_DESCRIPTION", e["type"], f"Get more of this from battles: {e['coin']}.")
        ready = {int(r["25oxcKwN"]) * per: k for k, r in abilities.items() if r["7WYvz1Ep"] == e["type"]}

        def ability(percent: int) -> str:
            if percent not in ready:
                key = ready[percent] = str(int(e["type"]) * 1000 + percent)
                if key in abilities or percent % per:
                    sys.exit(f"{e['name']}: ability {key} is taken")
                new_abilities.append({"3rXE9wdp": key, "G4L0YIB2": f"{e['coin']} +{percent}%",
                                      "7WYvz1Ep": e["type"], "25oxcKwN": str(percent // per)})
            text("ABILITY_NAME", ready[percent], f"{e['coin']} +{percent}%")
            return ready[percent]

        best = {}  # unit: (rank of the rarity, percent, is Neo Vision)
        for percent, lowest, units in e["units"]:
            for name in units:
                fits = [(u, nv) for u, nv in forms.get(name, []) if (nv if lowest == NV else int(u[-1]) >= lowest)]
                if not fits:
                    sys.exit(f"{e['name']}: no unit is named {name}")
                rank = 99 if lowest == NV else lowest
                for u, nv in fits:
                    best[u] = max(best.get(u, (0, 0, nv)), (rank, percent, nv))

        def give(kind: str, target: str, key: str, ex: str = "0") -> None:
            gives.append({"42B7MGIU": group, "6W7n8ryb": kind, "86JmXL41": target, "b79qc2Uu": "5" if ex != "0" else "0",
                          "4z5vDrRK": ex, "peF96w8R": "1" if ex != "0" else "0", "0H8s6SnP": "1", "1G6xjYvf": key})

        for u, (_, percent, _) in sorted(best.items()):
            give("3", u, ability(percent))
        for i, level in enumerate("123"):
            keys = [POINTS[e["ex_points"][i]]] if "ex_points" in e else []
            keys += [ability(e["ex_coins"][i])] if "ex_coins" in e else []
            targets = [("9", "1"), ("9", "2")] if e.get("ex_for") == "all" else [("3", u) for u in sorted(best) if best[u][2]]
            for key in keys:
                for kind, target in targets:
                    give(kind, target, key, level)
        print(f"  {e['name']}: {len(battles)} battles, {len(best)} unit forms")

    f.append(MST + "F_SEASON_EVENT_GROUP_MST.ndjson", list(map(dump, groups)))
    f.append(MST + "F_SEASON_EVENT_GROUP_ABILITY_MST.ndjson", list(map(dump, gives)))
    for name, stem, rows in (("ABILITY", "VMIe9c6U", new_abilities), ("ABILITY_TYPE", "I0SUr3WY", new_types)):
        f.append(MST + f"F_SEASON_EVENT_{name}_MST.ndjson", list(map(dump, rows)))
        f.append(f"native/mst/Ver*_{stem}.dat", list(map(dump, rows)))
    if missing := set(POINTS.values()) - set(abilities):
        sys.exit(f"No event point abilities {missing}")
    entries, sizes = [], {}
    for kind, (stem, number, decoded) in TEXTS.items():
        new = [(f"MST_SEASON_EVENT_{kind}_{k}", v) for k, v in texts[kind].items()]
        sizes[number] = len(f.append(f"{EN}Ver*_{stem}.dat", [f"{k}^{v}^{v}" for k, v in new]))
        f.append(f"{TEXT}{decoded}.ndjson", [dump({"key": k, "v": [v, v]}) for k, v in new])
        entries += [(number, k, v) for k, v in new]
    path = f.find(EN + "mst_text.bin")
    f.write(path, patch_mst_text_bin(path.read_bytes(), entries, sizes))


if __name__ == "__main__":
    main()
