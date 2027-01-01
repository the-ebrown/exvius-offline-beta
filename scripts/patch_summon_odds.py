#!/usr/bin/env python3
"""Raise the odds of the featured units on summons, taken from the other units of the same rarity.

Covers every summon paid with Lapis that marks its featured units: Featured, Step-Up, and their half-price and once-only
versions. Ticket, coin, box, raid, friend and free summons stay as they are. A summon's total odds per rarity never
change: the featured units' part is multiplied, up to the whole rarity. The same goes for the guaranteed slots and each
step of a Step-Up. The changed summons (rules/summon/full/<id>.json of Elvlin's game-assets.apk) are added to our
custom-rules.apk overlay, next to the friends and notices already in it.

  python3 scripts/patch_summon_odds.py --game-assets game-assets.apk --overlay mods/custom-r21/static/client/custom-rules.apk

  --game-assets  Elvlin's newest game-assets.apk, or his data packs, oldest first (the newest copy is used)
  --overlay      our custom-rules.apk; changed in place unless --out is given

The same summons with the original odds and with 3x go next to the overlay, as summon-odds-1x.apk and -3x.apk. The app
lays one of them over ours when the player picks other odds (House Rules on the menu page, java/src HouseRules).

Run it after build_notices.py, which writes the overlay from scratch.
"""
import argparse
import io
import json
import re
import zipfile
from pathlib import Path

FULL = "assets/rules/summon/full/"
OTHER_ODDS = (1, 3)             # the other choices in House Rules (HouseRules.ODDS_CHOICES)
ASSETS = "static/client/game-assets.apk"
# Summons whose featured units are clear from the name and odds, but which don't list them
EXTRA = {
    "9300047": ["401000205", "401000305"],  # Halloween (2017) Featured Summon
    "9400643": ["810003207"],  # Noble Princess Garnet Licensed 11 Summon
    "9400646": ["810003307"],  # Ashen King Mont Licensed 11 Summon
    "9400647": ["810003407"],  # Richt Licensed 11 Summon
    "9400649": ["810003507"],  # Determined Crimson Blade Rain Licensed 11 Summon
    "9400650": ["810003607"],  # Faithful Scarlet Bow Fina Licensed 11 Summon
    "9400658": ["810000707", "810000607"],  # Visions of Mana Collaboration Special 3-Step Summon
    "9400659": ["810002807", "810002707"],  # Xenogears Collaboration Special 5-Step Summon
}


def shares(pool, featured: set) -> list:
    """Each row or tier of a pool as (rarity, odds of its featured units, odds of its other units)."""
    out = []
    for row in pool["tiers"] if isinstance(pool, dict) else pool:
        if "unit_id" in row:
            part = 1.0 if str(row["unit_id"]) in featured else 0.0
        elif row.get("featured") and len(row["featured"]) < len(row["units"]):
            part = row["featured_share"]
        else:
            part = sum(str(u) in featured for u in row["units"]) / len(row["units"])
        out.append((row["rarity"], row["rate"] * part, row["rate"] * (1 - part)))
    return out


def boost(pool, featured: set, factor: float):
    """(new pool, whether a rarity had too little room for the whole factor)"""
    parts, scale, capped = shares(pool, featured), {}, False
    for rarity in {p[0] for p in parts}:
        mine = sum(f for r, f, _ in parts if r == rarity)
        rest = sum(o for r, _, o in parts if r == rarity)
        if mine <= 1e-12 or rest <= 1e-12:
            continue
        new = min(mine + rest, mine * factor)
        capped |= mine * factor > mine + rest + 1e-9
        scale[rarity] = (new / mine, (mine + rest - new) / rest)
    rows = []
    for row, (rarity, mine, rest) in zip(pool["tiers"] if isinstance(pool, dict) else pool, parts):
        if rarity in scale:
            mine, rest = mine * scale[rarity][0], rest * scale[rarity][1]
            if mine + rest <= 1e-12:
                continue  # the featured units took the whole rarity
            row = {**row, "rate": mine + rest}
            if "units" in row and mine:
                names = row.get("featured") or [u for u in row["units"] if str(u) in featured]
                row.pop("featured", None), row.pop("featured_share", None)
                if rest <= 1e-12:
                    row["units"] = names
                elif len(names) < len(row["units"]):
                    row.update(featured=names, featured_share=mine / (mine + rest))
        rows.append(row)
    return ({**pool, "tiers": rows} if isinstance(pool, dict) else rows), capped


def featured_units(summon: dict) -> set:
    """The featured units of a Lapis summon, or nothing for summons we leave alone."""
    cost = summon.get("cost") or (summon.get("steps") or [{}])[0].get("cost") or {}
    pool = summon.get("pool")
    if summon["type"] not in ("normal", "step", "limited") or cost.get("kind") != "lapis" or not pool:
        return set()
    if isinstance(pool, dict):
        if marked := {str(u) for t in pool["tiers"] for u in t.get("featured") or []}:
            return marked
    units = (EXTRA.get(summon["id"]) or summon.get("preview_units")
             or (summon.get("community") or {}).get("unit_ids") or [])
    return {str(u) for u in units}


def change(summon: dict, featured: set, factor: float) -> dict:
    """The summon with every pool boosted: ordinary draws, the 10+1 offer, steps and guaranteed slots."""
    capped = False

    def walk(node):
        nonlocal capped
        if isinstance(node, dict):
            out = {}
            for key, value in node.items():
                if key == "pool" and value:
                    out[key], full = boost(value, featured, factor)
                    capped |= full
                else:
                    out[key] = value if key.startswith("historical") else walk(value)
            return out
        return [walk(v) for v in node] if isinstance(node, list) else node

    new = walk(summon)
    if new != summon:
        note = (f"Exvius Custom: featured odds are {'up to ' if capped else ''}{factor:g}x the original, taken from "
                "the other units of the same rarity.")
        # Always text: the Drop Rates page shows a dict (Elvlin's Season 5 summons) as raw code
        old = summon.get("rate_notice")
        if isinstance(old, str):
            keep = [x for x in re.split(r"(?<=\.)\s+", old) if not re.search("featured unit has|(featured|published) rates", x)]
            note = " ".join([*keep, note])
        new["rate_notice"] = note
    return new


def newest_assets(sources: list) -> bytes:
    found = None
    for source in sources:
        if source.suffix == ".apk":
            found = source.read_bytes()
        else:
            with zipfile.ZipFile(source) as z:
                found = z.read(ASSETS) if ASSETS in z.namelist() else found
    if found is None:
        raise SystemExit(f"none of these has {ASSETS}")
    return found


def write(out: Path, files: dict) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))  # fixed date: the same input gives the same file
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, nargs="+", required=True)
    ap.add_argument("--overlay", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--factor", type=float, default=2.0)
    args = ap.parse_args()

    with zipfile.ZipFile(args.overlay) as z:
        files = {n: z.read(n) for n in z.namelist() if not n.startswith(FULL)}
    changed, seen, others = 0, set(), {factor: {} for factor in OTHER_ODDS}
    with zipfile.ZipFile(io.BytesIO(newest_assets(args.game_assets))) as z:
        for name in sorted(n for n in z.namelist() if n.startswith(FULL)):
            old = json.loads(z.read(name))
            featured = featured_units(old)
            seen.add(old["id"])
            new = change(old, featured, args.factor) if featured else old
            if new != old:
                files[name] = json.dumps(new, ensure_ascii=False, separators=(",", ":")).encode()
                changed += 1
                for factor, found in others.items():
                    found[name] = z.read(name) if factor == 1 else json.dumps(
                        change(old, featured, factor), ensure_ascii=False, separators=(",", ":")).encode()
            elif old["id"] in EXTRA:
                raise SystemExit(f"{old['id']} {old['name']}: nothing changed, check EXTRA")
    if missing := set(EXTRA) - seen:
        raise SystemExit(f"summons in EXTRA are gone: {sorted(missing)}")
    out = args.out or args.overlay
    write(out, files)
    for factor, found in others.items():
        write(out.with_name(f"summon-odds-{factor}x.apk"), found)
    print(f"Wrote {out}: featured odds x{args.factor:g} on {changed} summons")


if __name__ == "__main__":
    main()
