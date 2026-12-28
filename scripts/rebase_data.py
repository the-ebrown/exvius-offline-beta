#!/usr/bin/env python3
"""Rebuild the custom data pack on top of a new upstream data release, in one step.

Upstream packs replace whole files, so a new one that ships a table we patch drops our changes until our pack is
rebuilt on it. This runs, in order: patch_jp_base_tiers, patch_chain_families, patch_boost_skills (the Boost
Skill bonus abilities), patch_gear_bonuses, patch_unit_upgrades (NV+ and EX Bonus for older units), build_notices
(our posts and friends), patch_summon_odds, patch_event_scoring and patch_event_drops. It then lists every other file that both the
new release and an earlier custom pack ship, because those need a look by hand: patch_fragment_shops,
patch_event_ranking and patch_event_maps have to be run again when their tables are in that list.

  --packs   upstream packs, oldest first: the previous content packs, then the new ones (the newest copy of
            each table is used)
  --new     which of those are new in this release (for the list at the end)
  --art     folder with Elvlin's unit archives for patch_unit_upgrades, used for the ones that no pack in --packs has

The unit tables need content-r54 or newer packs in --packs (r54 has the newest EX Bonus table so far).

  python3 scripts/rebase_data.py --packs exvius-content-r54.zip exvius-content-r56.zip exvius-content-r57.zip exvius-content-r58.zip \\
    --new exvius-content-r58.zip --out mods/custom-r18

It changes nothing except --out. Next: build_release.py pack, publish, then push the manifests (see CLAUDE.md).
"""
import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import patch_unit_upgrades as upgrades

ROOT = Path(__file__).resolve().parent.parent
ABILITY = "static/mst_decoded/F_ABILITY_MST.ndjson"
CHAINS = ("native/mst/Ver298_wBnzcySj.dat", "static/mst_decoded/F_CHAIN_FAMILY_DETAIL_MST.ndjson")
OVERLAY = "static/client/custom-rules.apk"
NEEDED = [
    ABILITY,
    "static/mst_decoded/F_ABILITY_EXPLAIN_MST.ndjson",
    "static/mst_decoded/F_UNIT_SERIES_LV_ACQUIRE_MST.ndjson",
    "static/mst_decoded/F_SUBLIMATION_RECIPE_MST.ndjson",
    "static/mst_decoded/F_EQUIP_ITEM_MST.ndjson",
    "static/mst_decoded/F_MATERIA_MST.ndjson",
    "static/text_decoded/F_TEXT_ABILITY_NAME.ndjson",
    "static/text_decoded/F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson",
    "native/mst/Ver298_wBnzcySj.dat",
    "native/localized_texts/en/Ver252_eSB5Ry3E.dat",
    "native/localized_texts/en/Ver269_8GJBzdQV.dat",
    "native/localized_texts/en/mst_text.bin",
]


def run(script: str, *args) -> None:
    sys.stdout.flush()
    subprocess.run([sys.executable, str(ROOT / "scripts" / script), *map(str, args)], check=True)


def newest(packs: list[Path], pattern: str) -> tuple[Path, str] | None:
    """The newest pack with a file like this, and the file's name there (Elvlin raises the number after Ver)."""
    for pack in reversed(packs):
        with zipfile.ZipFile(pack) as z:
            names = [name for name in z.namelist() if re.fullmatch(pattern, name)]
        if len(names) > 1:
            sys.exit(f"{pack.name} has more than one {pattern}: {names}")
        if names:
            return pack, names[0]
    return None


def unit_files(packs: list[Path], art: Path | None, base: Path, art_out: Path) -> None:
    """Collect what patch_unit_upgrades reads and the steps before it don't make."""
    patterns = [rf"native/mst/Ver\d+_{stem}\.dat" for stem in (*upgrades.TABLES, upgrades.LB_TABLE)
                if stem not in ("TK61DudV", "7FGj2bCh")]  # the ability tables come from the earlier steps
    patterns += [rf"native/mst/{stem}\.i" for stem in upgrades.INDEXES]
    patterns += [re.escape(f"native/localized_texts/en/{name}") for name, _, _ in upgrades.TEXTS.values()]
    patterns += [f"static/mst_decoded/{name}\\.ndjson" for stem, name in upgrades.TABLES.items()
                 if stem not in ("TK61DudV", "7FGj2bCh")]
    patterns += [f"static/text_decoded/{name}\\.ndjson" for _, _, name in upgrades.TEXTS.values()]
    archives = sorted({upgrades.ART_HOME, *(cfg["art"] for cfg in upgrades.UNITS)})
    found = {pattern: newest(packs, pattern) for pattern in patterns}
    if missing := [pattern for pattern, hit in found.items() if not hit]:
        sys.exit("Not in any of the packs (add an older content pack in front):\n  " + "\n  ".join(missing))
    for name in archives:
        found[name] = newest(packs, rf"native/common_lang/sd/unit/{re.escape(name)}")
    for key, hit in found.items():
        target = (art_out / key) if key in archives else base / hit[1]
        target.parent.mkdir(parents=True, exist_ok=True)
        if hit:
            print(f"  {hit[1]}  <-  {hit[0].name}")
            with zipfile.ZipFile(hit[0]) as z:
                target.write_bytes(z.read(hit[1]))
        elif art and (art / key).is_file():
            print(f"  {key}  <-  {art}")
            shutil.copyfile(art / key, target)
        else:
            sys.exit(f"No pack has {key}: pass --art with a folder that has it")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--packs", type=Path, nargs="+", required=True, help="upstream content packs, oldest first")
    ap.add_argument("--new", type=Path, nargs="*", default=[], help="the packs that are new in this release")
    ap.add_argument("--custom", type=Path, nargs="*", help="our packs (default: those in data/latest.json, from dist/)")
    ap.add_argument("--art", type=Path, default=ROOT / ".build" / "unit-art", help="folder with Elvlin's unit archives")
    ap.add_argument("--out", type=Path, required=True, help="new staging folder, e.g. mods/custom-r18")
    args = ap.parse_args()
    if args.out.exists():
        sys.exit(f"{args.out} already exists; choose a new folder.")

    published = [p["id"] for p in json.loads((ROOT / "data" / "latest.json").read_text(encoding="utf-8"))["packs"]]
    customs = args.custom or [ROOT / "dist" / f"exvius-{i}.zip" for i in published if i.startswith("custom-")]
    if absent := [p.name for p in customs if not p.is_file()]:
        sys.exit("Can't compare with our earlier packs, missing: " + ", ".join(absent))
    owners = {}
    for pack in customs:
        with zipfile.ZipFile(pack) as z:
            owners.update((name, pack) for name in z.namelist() if not name.endswith("/"))
    if OVERLAY not in owners:
        sys.exit(f"None of our earlier packs has {OVERLAY}")

    where = {}
    for pack in args.packs:
        with zipfile.ZipFile(pack) as z:
            where.update((name, pack) for name in z.namelist())
    if missing := [name for name in NEEDED if name not in where]:
        sys.exit("Not in any of the packs (add an older content pack in front):\n  " + "\n  ".join(missing))

    with tempfile.TemporaryDirectory() as tmp:
        base, base_zip = Path(tmp) / "base", Path(tmp) / "base.zip"
        with zipfile.ZipFile(base_zip, "w") as merged:
            for name in NEEDED:
                print(f"  {name}  <-  {where[name].name}")
                with zipfile.ZipFile(where[name]) as z:
                    raw = z.read(name)
                merged.writestr(name, raw)
                (base / name).parent.mkdir(parents=True, exist_ok=True)
                (base / name).write_bytes(raw)
        stage, chains, out = Path(tmp) / "stage", Path(tmp) / "chains", Path(tmp) / "out"
        run("patch_jp_base_tiers.py", "--upstream-zip", base_zip, "--out", stage)
        run("patch_chain_families.py", "--merged", base / "static", "--r44-zip", base_zip, "--out", chains)
        run("patch_boost_skills.py", "--base-r1", stage, "--base-r2", base, "--out", out)
        for name in CHAINS:
            (out / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(chains / name, out / name)
        run("patch_gear_bonuses.py", "--base", out, "--in-place")
        units, art, upgraded = Path(tmp) / "units", Path(tmp) / "art", Path(tmp) / "upgraded"
        unit_files(args.packs, args.art, units, art)
        run("patch_unit_upgrades.py", "--base", out, units, "--art", art, "--out", upgraded)
        shutil.copytree(upgraded, out, dirs_exist_ok=True)
        shutil.copytree(out, args.out)
    run("build_notices.py", "--overlay", owners[OVERLAY], "--game-assets", *args.packs, "--out", args.out)
    if any("static/client/game-assets.apk" in zipfile.ZipFile(p).namelist() for p in args.packs):
        run("patch_summon_odds.py", "--game-assets", *args.packs, "--overlay", args.out / OVERLAY)
        run("patch_event_scoring.py", "--game-assets", *args.packs, "--overlay", args.out / OVERLAY)
        run("patch_event_drops.py", "--game-assets", *args.packs, "--overlay", args.out / OVERLAY)
    else:
        sys.exit("No pack has game-assets.apk, so the summon odds can't be rebuilt: add the newest one that does.")
    done = {p.relative_to(args.out).as_posix() for p in args.out.rglob("*") if p.is_file()}
    print(f"\nBuilt {args.out} ({len(done)} files)")

    clashes = set()
    for pack in args.new:
        with zipfile.ZipFile(pack) as z:
            clashes |= {name for name in z.namelist() if name in owners and name not in done}
    if clashes:
        print("\nLook at these by hand: the new release replaces them, and this script doesn't rebuild them:")
        for name in sorted(clashes):
            print(f"  {name}  (ours: {owners[name].name})")
    elif args.new:
        print("The new release replaces no other file of ours.")


if __name__ == "__main__":
    main()
