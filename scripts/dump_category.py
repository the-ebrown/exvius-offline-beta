#!/usr/bin/env python3
"""Dump FFBE NV/NV+ unit category lists to dist/category-dumps/<id>_<slug>.md
for Gemini / NotebookLM reference notebooks.

Reuses the synced game tables in .build/cache/bis_data/ (from
.agents/skills/ffbe-bis-team-guide/scripts/audit_build.py).

Usage:
  # Dump a single category by name, alias, or numeric ID:
  python3 scripts/dump_category.py "FFBE S4"
  python3 scripts/dump_category.py s4
  python3 scripts/dump_category.py 40000004

  # Dump multiple categories at once (or all NV/NV+ units with --all):
  python3 scripts/dump_category.py "FFBE S1" "FFBE S2" "FFBE S3" "FFBE S4" --all
  python3 scripts/dump_category.py FFVII FFVIII FFXV

  # List every available category name and ID:
  python3 scripts/dump_category.py --list
"""
import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL_SCRIPTS = ROOT / ".agents" / "skills" / "ffbe-bis-team-guide" / "scripts"
sys.path.insert(0, str(SKILL_SCRIPTS))

import audit_build  # noqa: E402

CATEGORIES: dict[str, str] = {
    # Elements
    "10000001": "Fire",
    "10000002": "Ice",
    "10000003": "Lightning",
    "10000004": "Water",
    "10000005": "Wind",
    "10000006": "Earth",
    "10000007": "Light",
    "10000008": "Dark",
    # Roles
    "20000001": "Attacker",
    "20000002": "Mage",
    "20000003": "Physical Tank",
    "20000004": "Magic Tank",
    "20000005": "Healer",
    "20000006": "Support",
    "20000007": "Breaker",
    # Series
    "30010001": "FFI",
    "30010002": "FFII",
    "30010003": "FFIII",
    "30010004": "FFIV",
    "30010005": "FFV",
    "30010006": "FFVI",
    "30010007": "FFVII",
    "30010008": "FFVIII",
    "30010009": "FFIX",
    "30010010": "FFX",
    "30010011": "FFXI",
    "30010012": "FFXII",
    "30010013": "FFXIII",
    "30010014": "FFXIV",
    "30010015": "FFXV",
    "30010016": "FFXVI",
    "30011001": "FFBE",
    "30011002": "FFT",
    "30011003": "FF Type-0",
    "30011012": "Emblem of Roto",
    "30011013": "The Adventure of Dai",
    "30011015": "Xenogears",
    "30011016": "SaGa Series",
    "30011901": "STAR OCEAN",
    "30020001": "Another World",
    # Seasons & Tags
    "40000001": "FFBE S1",
    "40000002": "FFBE S2",
    "40000003": "FFBE S3",
    "40000004": "FFBE S4",
    "40000011": "Bestowed Power",
    "40000012": "Anniversary (JP)",
    "40000013": "Dark Lineage",
    "40000014": "Evocation",
    "40000015": "Rewards",
    "40000016": "Mana Series",
    "40000017": "Chamber of Arms",
    "40000018": "Blessing of the Crystals",
    "40000019": "The Rebellion",
    "40000020": "Bonds",
    "40000021": "WOTV FFBE",
    "40000022": "Blood of Hess",
    "40000023": "The Gathering",
    "40000024": "Royal Arms",
    "40000025": "Esper of Destruction",
    "40000026": "The Guardians",
    "40000027": "Harbingers of Chaos",
    "40000028": "Elite Soldiers",
    "40000030": "Series Boss",
    "40000031": "The Saviors",
    "40000032": "Flowers of the Battlefield",
    "40000033": "Those Who Walk the Sword's Path",
    "40000901": "The Transcendent",
    "40000902": "FFBE 5th Anniversary",
    # Clash of Wills
    "90000001": "Clash of Wills",
    "90000002": "CW - Fire",
    "90000003": "CW - Ice",
    "90000004": "CW - Lightning",
    "90000005": "CW - Water",
    "90000006": "CW - Wind",
    "90000007": "CW - Earth",
    "90000008": "CW - Light",
    "90000009": "CW - Dark",
    "90000010": "CW - Support",
}

ALIASES: dict[str, str] = {
    "s1": "40000001", "season1": "40000001", "season 1": "40000001", "ffbe season 1": "40000001",
    "s2": "40000002", "season2": "40000002", "season 2": "40000002", "ffbe season 2": "40000002",
    "s3": "40000003", "season3": "40000003", "season 3": "40000003", "ffbe season 3": "40000003",
    "s4": "40000004", "season4": "40000004", "season 4": "40000004", "ffbe season 4": "40000004",
    "ff1": "30010001", "ff2": "30010002", "ff3": "30010003", "ff4": "30010004",
    "ff5": "30010005", "ff6": "30010006", "ff7": "30010007", "ff8": "30010008",
    "ff9": "30010009", "ff10": "30010010", "ff11": "30010011", "ff12": "30010012",
    "ff13": "30010013", "ff14": "30010014", "ff15": "30010015", "ff16": "30010016",
    "cow": "90000001", "sword path": "40000033", "transcendent": "40000901",
    "guardians": "40000026", "rebellion": "40000019", "saviors": "40000031",
    "gathering": "40000023", "flowers": "40000032", "anniversary": "40000012",
}


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return s or "category"


def resolve_category(query: str) -> tuple[str, str]:
    q = query.strip()
    if q in CATEGORIES:
        return q, CATEGORIES[q]
    low = q.lower()
    if low in ALIASES:
        cid = ALIASES[low]
        return cid, CATEGORIES[cid]
    # Exact case-insensitive match
    for cid, name in CATEGORIES.items():
        if name.lower() == low:
            return cid, name
    # Substring match
    matches = [(cid, name) for cid, name in CATEGORIES.items() if low in name.lower()]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        opts = ", ".join(f"{n} ({c})" for c, n in matches)
        sys.exit(f"Ambiguous category '{query}'. Matches: {opts}")
    sys.exit(f"Unknown category '{query}'. Run with --list to see all valid names and IDs.")


def dump_one(gd: audit_build.GameData, cid: str, name: str, limit: int | None, out_dir: Path, stdout_only: bool) -> Path | None:
    hits = []
    for uid, r in gd.U.items():
        if int(r.get("5Mgpv8hJ") or 0) < 1 or r.get("I3SKJ4q0") == "1":
            continue
        if cid not in r.get("GPUkhv72", "").split(","):
            continue
        atk = int(r["o7Ynu1XP"].split(",")[1])
        mag = int(r["Y9H6TWnv"].split(",")[1])
        spr = int(r["sa8Ewx3H"].split(",")[1])
        nv = int(r.get("5Mgpv8hJ") or 0)
        ls = gd.LS.get(r.get("Uv6Rj1b0", ""), {})
        ls_ab = ls.get("Ga5V42LZ", "")
        ls_txt = gd.AD.get("MST_ABILITY_SHORTDESCRIPTION_" + ls_ab, "") if ls_ab else ""
        hits.append((nv, max(atk, mag, spr), uid, gd.UN.get("MST_UNIT_NAME_" + uid, uid), atk, mag, spr, ls_txt))
    hits.sort(reverse=True)

    shown = hits if limit is None else hits[:limit]
    lines = [
        f"# {name} ({cid})",
        "",
        f"Found {len(hits)} NV/NV+ units (showing top {len(shown)}):",
    ]
    for x in shown:
        lines.append(
            f"  NV{'+' if x[0] >= 2 else ' '} {x[2]} {x[3]:40s} "
            f"ATK={x[4]:3d} MAG={x[5]:3d} SPR={x[6]:3d} | LS: {x[7][:90]}"
        )
    text = "\n".join(lines) + "\n"

    if stdout_only:
        print(text)
        return None

    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{cid}_{slugify(name)}.md"
    out_path.write_text(text, encoding="utf-8")
    print(f"Wrote {out_path.relative_to(ROOT)} ({len(hits)} NV/NV+ units, showing {len(shown)})")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description="Dump FFBE unit category lists for Gemini / NotebookLM.")
    ap.add_argument("categories", nargs="*", help='Category name, alias, or ID (e.g. "FFBE S4", "s4", "FFVII", "40000004")')
    ap.add_argument("--list", action="store_true", help="List all available categories and IDs")
    ap.add_argument("--limit", type=int, default=25, help="Max units to show per file (default: 25)")
    ap.add_argument("--all", action="store_true", help="Include ALL NV/NV+ units in the category (no top-25 cap)")
    ap.add_argument("--out", type=Path, default=ROOT / "dist" / "category-dumps", help="Output directory")
    ap.add_argument("--stdout", action="store_true", help="Print to stdout instead of writing files")
    ap.add_argument("--sync", action="store_true", help="Re-sync .build/cache/bis_data/ from data/latest.json first")
    args = ap.parse_args()

    if args.list:
        for cid, name in sorted(CATEGORIES.items()):
            print(f"  {cid}  {name}")
        return

    if not args.categories:
        ap.error('Provide at least one category (e.g. "FFBE S4"), or pass --list.')

    if args.sync:
        audit_build.sync_data()

    gd = audit_build.GameData()
    limit = None if args.all else args.limit
    for q in args.categories:
        cid, name = resolve_category(q)
        dump_one(gd, cid, name, limit, args.out, args.stdout)


if __name__ == "__main__":
    main()
