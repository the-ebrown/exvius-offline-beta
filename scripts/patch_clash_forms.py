#!/usr/bin/env python3
"""Let Clash of Wills bosses fight in their evolved form on tier 5 (levels 80-99), as the preview shows.

Elvlin's rebuilt fights use the base form on every tier (and Kyros the evolved one). The original game's own preview
list (F_CAPTURE_MST) has the base form on tiers 1-4 and the evolved one on tier 5. Only the monster's looks and its
bestiary entry change: stats, skills, AI and scoring stay as they are.

  python3 scripts/patch_clash_forms.py --overlay mods/custom-r26/static/client/custom-rules.apk

  --overlay      our custom-rules.apk, changed in place

Run it after patch_event_drops.py, which puts the battle list in the overlay. Kag-Drekas has no evolved form: his fight
gets more parts on higher tiers. Aldhibah's preview shows a joke version of the dragon; the fight keeps the real one.
"""
import argparse
import json
import zipfile
from pathlib import Path

ENCOUNTERS = "assets/rules/event_encounters.json"
NAMES, FORM = "wbet57nF", "V9j8wJcC"    # a battle's monsters; the bestiary entry, which also picks the pictures
ROOT = Path(__file__).resolve().parent.parent
# boss number -> base form; the evolved form is always the next entry
BASE = {n: 900000000 + i for n, i in {
    1: 17, 2: 25, 3: 31, 4: 35, 5: 38, 6: 46, 7: 56, 8: 54, 9: 58, 10: 62, 11: 64, 12: 70, 13: 72, 14: 74, 15: 77,
    16: 79, 17: 86, 18: 90, 19: 94, 20: 96, 21: 101, 22: 103, 23: 107, 24: 109, 25: 111, 26: 115, 27: 117, 28: 119,
    29: 121, 30: 123, 31: 125, 32: 127, 33: 129, 34: 131}.items()}


def change(missions: dict) -> int:
    bosses = {b["num"]: b for b in json.loads((ROOT / "mods/clash/bosses.json").read_text(encoding="utf-8"))}
    changed = 0
    for num, base in BASE.items():
        for tier in range(1, 6):
            mission = f"{bosses[num]['dungeon']}{tier:02d}"
            fight = missions.get(mission, {})
            rows, foes = fight.get("bundle", {}).get(NAMES, []), fight.get("enemies", [])
            known = (str(base), str(base + 1))
            if len(rows) != 1 or len(foes) != 1 or rows[0]["G4L0YIB2"] != bosses[num]["boss"] \
                    or rows[0][FORM] not in known or foes[0]["dictionary"] != rows[0][FORM]:
                raise SystemExit(f"{mission}: not the {bosses[num]['boss']} fight this script knows")
            form = known[tier == 5]
            if rows[0][FORM] != form:
                rows[0][FORM] = foes[0]["dictionary"] = form
                changed += 1
    return changed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--overlay", type=Path, required=True)
    args = ap.parse_args()
    with zipfile.ZipFile(args.overlay) as z:
        files = [(i, z.read(i)) for i in z.infolist()]
    found = [k for k, (i, _) in enumerate(files) if i.filename == ENCOUNTERS]
    if len(found) != 1:
        raise SystemExit("No battle list in the overlay: run patch_event_drops.py first")
    info, raw = files[found[0]]
    data = json.loads(raw)
    changed = change(data["missions"])
    files[found[0]] = (info, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
    with zipfile.ZipFile(args.overlay, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for info, content in files:
            z.writestr(info, content)
    print(f"Wrote {args.overlay}: {changed} Clash fights with a new form")


if __name__ == "__main__":
    main()
