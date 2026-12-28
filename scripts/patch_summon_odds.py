#!/usr/bin/env python3
"""Raise the odds of the featured units on summons, taken from the other units of the same rarity.

A summon's total odds per rarity never change; the featured units' share is multiplied, up to the whole rarity. The
same goes for the guaranteed slots and each step of a Step-Up. The changed summons (rules/summon/full/<id>.json of
Elvlin's game-assets.apk) are added to our custom-rules.apk overlay, next to the friends and notices already in it.

  python3 scripts/patch_summon_odds.py --game-assets game-assets.apk --overlay old/custom-rules.apk \\
    --out mods/custom-r21/static/client/custom-rules.apk --only 9400318 9400319

Run it after build_notices.py, which writes the overlay from scratch.
"""
import argparse
import json
import zipfile
from pathlib import Path

FULL = "assets/rules/summon/full/"
NOTICE = "Exvius Custom: the featured unit's odds are {}x the original, taken from the other units of the same rarity."


def boost(pool, featured: set, factor: float):
    """The same pool with the featured units' share of their rarity multiplied, at most to the whole rarity."""
    if isinstance(pool, dict):
        return {**pool, "tiers": [
            {**t, "featured_share": min(1.0, t["featured_share"] * factor)} if t.get("featured_share") else t
            for t in pool["tiers"]]}
    rows = [dict(r) for r in pool]
    for rarity in {r["rarity"] for r in rows if str(r["unit_id"]) in featured}:
        tier = [r for r in rows if r["rarity"] == rarity]
        ours = [r for r in tier if str(r["unit_id"]) in featured]
        others = [r for r in tier if str(r["unit_id"]) not in featured]
        total, mine = sum(r["rate"] for r in tier), sum(r["rate"] for r in ours)
        rest = total - mine
        if not mine or rest <= 1e-12:
            continue
        new = min(total, mine * factor)
        for r in ours:
            r["rate"] *= new / mine
        for r in others:
            r["rate"] *= (total - new) / rest
    return [r for r in rows if r["rate"] > 0]


def walk(node, featured: set, factor: float):
    """Boosts every pool in a summon: ordinary draws, the 10+1 offer, steps and guaranteed slots."""
    if isinstance(node, dict):
        return {k: boost(v, featured, factor) if k == "pool" and v else walk(v, featured, factor)
                for k, v in node.items()}
    return [walk(v, featured, factor) for v in node] if isinstance(node, list) else node


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, required=True, help="Elvlin's newest game-assets.apk")
    ap.add_argument("--overlay", type=Path, required=True, help="our newest custom-rules.apk")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--only", nargs="+", required=True, help="summon ids to change")
    ap.add_argument("--factor", type=float, default=2.0)
    args = ap.parse_args()

    files = {}
    with zipfile.ZipFile(args.overlay) as z:
        files.update((n, z.read(n)) for n in z.namelist() if not n.startswith(FULL))
    with zipfile.ZipFile(args.game_assets) as z:
        for i in args.only:
            old = json.loads(z.read(f"{FULL}{i}.json"))
            featured = {str(u) for u in old.get("preview_units") or []}
            if not featured:
                raise SystemExit(f"{i} {old['name']}: no featured unit listed")
            new = walk(old, featured, args.factor)
            if new == old:
                raise SystemExit(f"{i} {old['name']}: nothing changed")
            new["rate_notice"] = NOTICE.format(f"{args.factor:g}")  # plain text: the page shows a dict as raw JSON
            files[f"{FULL}{i}.json"] = json.dumps(new, ensure_ascii=False, indent=2).encode()
            print(f"{i} {old['name']}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(args.out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))  # fixed date: the same input gives the same file
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    print(f"Wrote {args.out}: {len(files)} files")


if __name__ == "__main__":
    main()
