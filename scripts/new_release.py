#!/usr/bin/env python3
"""Move Exvius Custom to Elvlin's newest release: collect, rebuild, check, and say what needs work. One command.

  python3 scripts/new_release.py --out mods/custom-rNN            look and rebuild; changes nothing else
  python3 scripts/new_release.py --out mods/custom-rNN --write    also put his new packs in data/ and update/latest.json

1. Reads his newest list of data packs and compares it with ours.
2. Takes the newest copy of every file we change out of his packs (scripts/upstream_packs.py; no whole packs).
3. Runs every data script on those copies. One that fails doesn't stop the others; it is in the report.
4. Keeps only files that differ from what players would get without a new pack from us.
5. Tries every app patch on his newest app (build_release.py check). --no-app skips this.
6. Reports what failed, and which files of ours his release replaces without a script that makes them again.

Upstream packs replace whole files. That is why our changes have to be made again on every new copy.
With no new release, the result has only what changed in our own scripts since the last pack: a good test of them.
Nothing is published. Next: build_release.py pack, build and publish (CLAUDE.md, Workflow C).
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
import zlib
from pathlib import Path

import patch_unit_upgrades as upgrades
from upstream_packs import Pack, newest

ROOT = Path(__file__).resolve().parent.parent
MANIFESTS = ("data/latest.json", "update/latest.json")
OVERLAY, ASSETS = "static/client/custom-rules.apk", "static/client/game-assets.apk"
MST, TEXT, EN = "static/mst_decoded/", "static/text_decoded/", "native/localized_texts/en/"
V = r"Ver\d+_"
BONUSES = [*(MST + n + r"\.ndjson" for n in ("F_UNIT_MST", "F_MISSION_MST", *(f"F_SEASON_EVENT_{t}_MST" for t in (
               "GROUP", "GROUP_ABILITY", "ABILITY", "ABILITY_TYPE")))),
           *(TEXT + n + r"\.ndjson" for n in ("F_TEXT_UNITS_NAME", "F_TEXT_ITEM_NAME", *(
               f"F_TEXT_SEASON_EVENT_ABILITY_{t}" for t in ("NAME", "TYPE_NAME", "TYPE_DESCRIPTION")))),
           *(rf"native/mst/{V}{s}\.dat" for s in ("VMIe9c6U", "I0SUr3WY")),
           *(rf"{EN}{V}{s}\.dat" for s in ("9ligF2RJ", "q81b55dv", "xT67VZAS")), EN + r"mst_text\.bin"]
VENV = ROOT / ".tools/venv/bin/python3"         # has the image library that some scripts need
PYTHON = str(VENV) if VENV.is_file() else sys.executable
# Ours, but Elvlin's own data has the same fix: the recipes since r53, the map archives since r59
SETTLED = (r"native/mst/(Ver\d+_)?M9K0SJgR\.(dat|i)|static/mst_decoded/F_SUBLIMATION_RECIPE_MST\.ndjson"
           r"|native/(common_lang|en)/sd/area/(Ver\d+_)?area_parade[23]_K4shv2U7\.cpk")

ABILITIES = [MST + n + r"\.ndjson" for n in (
    "F_ABILITY_MST", "F_ABILITY_EXPLAIN_MST", "F_UNIT_SERIES_LV_ACQUIRE_MST", "F_SUBLIMATION_RECIPE_MST",
    "F_EQUIP_ITEM_MST", "F_MATERIA_MST")] + [
    TEXT + r"F_TEXT_ABILITY_NAME\.ndjson", TEXT + r"F_TEXT_ABILITY_EXPLAIN_SHORT\.ndjson",
    rf"native/mst/{V}wBnzcySj\.dat", rf"{EN}{V}eSB5Ry3E\.dat", rf"{EN}{V}8GJBzdQV\.dat", EN + r"mst_text\.bin"]
MADE_BEFORE = ("TK61DudV", "7FGj2bCh")          # the unit script gets these from the ability scripts
UNITS = [rf"native/mst/{V}{s}\.dat" for s in (*upgrades.TABLES, upgrades.LB_TABLE) if s not in MADE_BEFORE] + [
    rf"native/mst/{s}\.i" for s in upgrades.INDEXES] + [
    re.escape(EN + name) for name, _, _ in upgrades.TEXTS.values()] + [
    rf"{MST}{name}\.ndjson" for s, name in upgrades.TABLES.items() if s not in MADE_BEFORE] + [
    rf"{TEXT}{name}\.ndjson" for _, _, name in upgrades.TEXTS.values()]
UNIT_ART = [r"native/common_lang/sd/unit/" + re.escape(n)
            for n in sorted({upgrades.ART_HOME, *(cfg["art"] for cfg in upgrades.UNITS)})]


class Failed(Exception):
    pass


class Release:
    def __init__(self, packs: list, tmp: Path, friends: Path):
        self.packs, self.tmp, self.friends = packs, tmp, friends
        self.upstream = [p for p in packs if not p.ours]
        self.out, self.results, self.count = tmp / "out", [], 0
        self.out.mkdir()

    def collect(self, patterns: list, layout: str = "pack") -> Path:
        """A new folder with the newest upstream copies. Layouts: as in a pack, as in the app's files folder, or flat."""
        self.count += 1
        folder = self.tmp / f"in{self.count}"
        folder.mkdir()
        for pattern in patterns:
            hit = newest(self.upstream, pattern)
            if not hit:
                raise Failed(f"no pack has {pattern}")
            pack, name = hit
            place = Path(name).name if layout == "flat" else name
            if layout == "app":
                place = name.removeprefix("native/") if name.startswith("native/") else "exvius/data/" + name
            (folder / place).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pack.get(name), folder / place)
        return folder

    def script(self, name: str, *args) -> None:
        done = subprocess.run([PYTHON, str(ROOT / "scripts" / name), *map(str, args)], capture_output=True, text=True)
        if done.returncode:
            lines = [x for x in (done.stderr or done.stdout).strip().split("\n") if x.strip()]
            raise Failed(f"{name}: " + "\n".join(lines[-1:] if "Traceback" not in done.stderr else lines[-4:]))

    def step(self, name: str, work, needs: tuple = ()) -> None:
        """Run work(folder). Only when it succeeds do its files count."""
        failed = {n for n, error in self.results if error}
        error = None
        folder = self.tmp / f"step{len(self.results)}"
        folder.mkdir()
        if (self.out / OVERLAY).is_file():
            (folder / OVERLAY).parent.mkdir(parents=True)
            shutil.copyfile(self.out / OVERLAY, folder / OVERLAY)
        if missing := failed & set(needs):
            error = "not tried: needs " + ", ".join(sorted(missing))
        else:
            try:
                work(folder)
                shutil.copytree(folder, self.out, dirs_exist_ok=True)
            except Failed as e:
                error = str(e)
        shutil.rmtree(folder)
        self.results.append((name, error))
        print(f"  {'FAILED' if error else 'ok    '} {name}" + (f"\n         {error}" if error else ""), flush=True)

    # The steps

    def abilities(self, folder: Path) -> None:
        base = self.collect(ABILITIES)
        packed = self.tmp / "base.zip"
        with zipfile.ZipFile(packed, "w") as z:
            for p in sorted(base.rglob("*")):
                if p.is_file():
                    z.write(p, p.relative_to(base).as_posix())
        tiers, chains, made = (self.tmp / n for n in ("tiers", "chains", "made"))
        self.script("patch_jp_base_tiers.py", "--upstream-zip", packed, "--out", tiers)
        self.script("patch_chain_families.py", "--merged", base / "static", "--r44-zip", packed, "--out", chains)
        self.script("patch_boost_skills.py", "--base-r1", tiers, "--base-r2", base, "--out", made)
        for p in [*chains.rglob("*wBnzcySj.dat"), *chains.rglob("F_CHAIN_FAMILY_DETAIL_MST.ndjson")]:
            (made / p.relative_to(chains)).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, made / p.relative_to(chains))
        self.script("patch_gear_bonuses.py", "--base", made, "--in-place")
        shutil.copytree(made, folder, dirs_exist_ok=True)

    def units(self, folder: Path) -> None:
        art = self.collect(UNIT_ART, "flat")
        made = self.tmp / "upgraded"
        self.script("patch_unit_upgrades.py", "--base", self.out, self.collect(UNITS), "--art", art, "--out", made)
        shutil.copytree(made, folder, dirs_exist_ok=True)

    def bonuses(self, folder: Path) -> None:
        self.script("patch_event_bonuses.py", "--base", self.out, self.collect(BONUSES), "--out", folder)

    def names(self, folder: Path) -> None:
        base = self.collect([
            *(rf"{EN}{V}{s}\.dat" for s in ("0xkPiwVI", "4bQbA2FH", "AyVqkz2B", "pa6vblsG", "hge62ssc")),
            *(TEXT + n + r"\.ndjson" for n in ("F_TEXT_MONSTER_NAME", "F_TEXT_CHALLENGE_NAME", "F_TEXT_DUNGEON_NAME",
                                               "F_TEXT_MISSION", "F_TEXT_SPCHALLENGE")), EN + r"mst_text\.bin"])
        self.script("patch_monster_names.py", "--base", self.out, base, "--game-assets", self.assets(),
                    "--overlay", self.out / OVERLAY, "--out", folder)

    def cutoff_text(self, folder: Path) -> None:
        base = self.collect([rf"{EN}{V}a6kiwI22\.dat", TEXT + r"F_TEXT_RULE_DESCRIPTION\.ndjson"])
        self.script("patch_release_cutoff_text.py", "--base", self.out, base, "--out", folder)

    def on_files(self, script: str, patterns: list, layout: str = "app"):
        return lambda folder: self.script(script, "--files", self.collect(patterns, layout), "--out", folder)

    def on_archive(self, script: str, pattern: str):
        def work(folder: Path) -> None:
            source = self.collect([pattern], "flat")
            self.script(script, "--archive", next(source.iterdir()), "--out", folder)
        return work

    def on_overlay(self, script: str):
        return lambda folder: self.script(script, "--game-assets", self.assets(), "--overlay", folder / OVERLAY)

    def assets(self) -> Path:
        hit = newest(self.upstream, re.escape(ASSETS))
        return hit[0].get(hit[1])

    def notices(self, folder: Path) -> None:
        self.script("build_notices.py", "--overlay", self.friends, "--game-assets", self.assets(), "--out", folder)

    def tower_texts(self, folder: Path) -> None:
        source = self.collect([EN + r"Ver264_0ThfQQWd\.dat", EN + r"Ver265_0ThfQQWd\.dat"], "flat")
        self.script("patch_tower_texts.py", "--tables", *sorted(source.iterdir()), "--out", folder)

    def event_summons(self, folder: Path) -> None:
        art = self.collect([rf"native/en/sd/area/event_{a}\.png" for a in (1018, 1033, 1046, 1056, 1108)], "flat")
        self.script("patch_event_summons.py", "--game-assets", self.assets(), "--area-art", art, "--out", folder)

    def abyss(self, folder: Path) -> None:
        name = "event_dark_visions_abyss.png"
        (folder / "native/en/sd/area").mkdir(parents=True)
        shutil.copyfile(ROOT / "branding/abyss-banner" / name, folder / "native/en/sd/area" / name)

    def run_all(self) -> None:
        posts, drops, gear = "Posts and friends", "World of Visions boss drops", "Boost Skills, gear bonuses, chain badges"
        forms = "Clash: evolved forms"
        self.step(gear, self.abilities)
        self.step("Older units' NV+ and EX Bonus", self.units, (gear,))
        self.step("Event unit bonuses", self.bonuses, (gear,))
        self.step(posts, self.notices)
        self.step("Summon odds", self.on_overlay("patch_summon_odds.py"), (posts,))
        self.step("World of Visions points", self.on_overlay("patch_event_scoring.py"), (posts,))
        self.step("Twinkling Treant all year", self.on_overlay("patch_twinkling_treant.py"), (posts, "World of Visions points"))
        self.step(drops, self.on_overlay("patch_event_drops.py"), (posts,))
        self.step("Steel Castle coins and shop", self.on_overlay("patch_steel_castle.py"), (posts, drops))
        self.step("Monster names", self.names, (gear, "Event unit bonuses", posts, drops))
        self.step("Dark Visions Abyss: rule text", self.cutoff_text, ("Monster names",))
        self.step("World of Visions ranking rewards", self.on_files("patch_event_ranking.py", [
            rf"native/mst/{V}Snj41EiQ\.dat", rf"native/mst/{V}RU2MH9o5\.dat", MST + r"F_SEASON_EVENT_REWARD_MST\.ndjson",
            *(TEXT + n + r"\.ndjson" for n in ("F_TEXT_ITEM_NAME", "F_TEXT_EMBLEM", "F_TEXT_RECIPE_BOOK_NAME"))]))
        self.step("Memory Fragment shops", self.on_files("patch_fragment_shops.py", [
            rf"native/mst/{V}FxLAYGHn\.dat", r"native/mst/FxLAYGHn\.i", MST + r"F_GACHA_STORE_MST\.ndjson",
            r"native/en/sd/banner/Ver1_banner2\.cpk", r"native/en/sd/banner/Ver328_banner1\.cpk"]))
        self.step("Fragment trials: Repeat", self.on_files("patch_fragment_repeat.py", [
            rf"native/mst/{V}7s4egUBN\.dat", MST + r"F_RULE_MST\.ndjson",
            rf"{EN}{V}dhR7sSxt\.dat", TEXT + r"F_TEXT_BATTLE_SCRIPT\.ndjson"]))
        self.step("Battle lines", lambda folder: self.script(
            "patch_battle_lines.py", "--base", self.out, "--out", folder), ("Fragment trials: Repeat",))
        self.step("Banner table: Steel Castle shop, Season 5 points pages", self.on_files("patch_banner_table.py", [
            rf"native/mst/{V}oB0YVw67\.dat", r"native/mst/oB0YVw67\.i", MST + r"F_BANNER_MST\.ndjson"]))
        self.step("Dark Visions Abyss banner", self.abyss)
        self.step("Series boss banners", self.on_archive(
            "patch_series_banners.py", rf"native/en/sd/area/{V}spdungeon2\.cpk"))
        self.step("Clash: banners", lambda folder: self.script(
            "patch_clash_banners.py", "--game-assets", self.assets(), "--out", folder), (posts,))
        self.step(forms, lambda folder: self.script(
            "patch_clash_forms.py", "--overlay", folder / OVERLAY), (drops, posts))
        self.step("Dark Visions: Global's final bosses", self.on_overlay("patch_dark_visions_bosses.py"), (posts, drops))
        self.step("Event coin summons", self.event_summons, (posts, drops, forms))
        self.step("Clash: rewards and gambits", self.on_files("patch_clash_tables.py", [
            *(rf"native/mst/{V}{s}\.dat" for s in ("a46f3a95", "RU2MH9o5", "SuM2XA05")),
            *(MST + n + r"\.ndjson" for n in ("F_TFA_GAMBIT_EVENT_MST", "F_SUMALLY_REWARD_MST", "F_EMBLEM_ITEM_MST"))]))
        self.step("Clash: Aldhibah's option", self.on_files("patch_clash_options.py", [
            rf"native/mst/{V}ea60f5f4\.dat", MST + r"F_TFA_GAMBIT_MST\.ndjson", MST + r"F_TFA_GAMBIT_EVENT_MST\.ndjson"], "flat"))
        self.step("Clash: help pages", self.on_files("patch_clash_help.py", [
            rf"native/mst/{V}PSDIR8b1\.dat", MST + r"F_PICTURE_STORY_MST\.ndjson", rf"native/en/sd/tuto/{V}tuto2\.cpk"], "flat"))
        self.step("Clash: Aldhibah's place", self.on_archive(
            "patch_clash_placement.py", rf"native/common_lang/sd/monster/{V}monster_sg_common\.cpk"))
        self.step("Clash: End Season picture", self.on_archive(
            "patch_clash_season_button.py", rf"native/en/sd/resources/{V}resources\.cpk"))
        self.step("House Rules button: gear", self.on_archive(
            "patch_menu_icon.py", rf"native/en/sd/resources/{V}resources_pretutorial\.cpk"))
        self.step("Soul Palace: battle pictures", self.on_archive(
            "patch_tower_battle_art.py", rf"native/en/sd/resources/{V}resources_tutorial\.cpk"))
        self.step("Soul Palace: texts", self.tower_texts)


def same(name: str, new: Path, pack: Pack) -> bool:
    if zlib.crc32(new.read_bytes()) == pack.files[name]:
        return True
    if not name.endswith(".apk"):
        return False
    with zipfile.ZipFile(new) as a, zipfile.ZipFile(pack.get(name)) as b:       # a zip: compare what is inside
        return {i.filename: i.CRC for i in a.infolist()} == {i.filename: i.CRC for i in b.infolist()}


def merge(ours: dict, theirs: dict) -> tuple[list, list, list]:
    """Our list with his changes: packs he changed in place, packs he dropped left out, new ones at the end."""
    his, known = {p["id"]: p for p in theirs["packs"]}, {p["id"] for p in ours["packs"]}
    if taken := [i for i in his if i.startswith("custom-")]:
        sys.exit(f"Elvlin has packs named like ours: {taken}")
    packs, new, notes = [], [], []
    for p in ours["packs"]:
        if p["id"].startswith("custom-"):
            packs.append(p)
        elif p["id"] not in his:
            notes.append(f"he dropped the pack {p['id']}")
        else:
            packs.append(his[p["id"]])
            if his[p["id"]]["sha256"] != p["sha256"]:
                notes.append(f"he changed the pack {p['id']}")
                new.append(p["id"])
    for p in theirs["packs"]:
        if p["id"] not in known:
            packs.append(p)
            new.append(p["id"])
    order = [p["id"] for p in packs if p["id"] in his]
    if order != list(his):
        notes.append("the order of his packs changed: compare the two lists by hand")
    return packs, new, notes


def replaced(packs: list, new: list, made: set) -> list:
    """Files of ours that his new packs replace, or have under another number, and that no step made again."""
    last, found = {}, []
    for pack in packs:
        for name in pack.files:
            last[name] = pack
    stem = lambda name: re.sub(r"Ver\d+_", "Ver*_", name)
    theirs = {}
    for pack in packs:
        if pack.id in new:
            for name in pack.files:
                theirs.setdefault(stem(name), {})[name] = pack.id
    for name in sorted({n for p in packs if p.ours for n in p.files}):
        for other, pack in theirs.get(stem(name), {}).items():
            if re.fullmatch(SETTLED, name):
                continue
            if other == name and name not in made and not last[name].ours:
                found.append(f"{name}  (his: {pack})")
            elif other != name:
                found.append(f"{name}: his {pack} has it as {Path(other).name}, so the game may not read ours any more")
    return found


def get_app(app: dict) -> Path:
    """Elvlin's newest app, downloaded to release/ unless it is there."""
    path = ROOT / "release" / app["url"].rsplit("/", 1)[1]
    if not path.is_file():
        print(f"  Downloading {path.name}")
        with urllib.request.urlopen(app["url"], timeout=120) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != app["sha256"]:
            sys.exit(f"{path.name}: the download doesn't match his list")
        path.write_bytes(data)
    elif hashlib.sha256(path.read_bytes()).hexdigest() != app["sha256"]:
        sys.exit(f"{path} is not the app in his list: move it away and run this again")
    return path


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, required=True, help="new folder for our next data pack, e.g. mods/custom-r29")
    ap.add_argument("--write", action="store_true", help="add his new packs to our two lists (only if nothing failed)")
    ap.add_argument("--no-app", action="store_true", help="don't try the app patches")
    ap.add_argument("--manifest", type=Path, help="use this list of Elvlin's instead of the newest (for tests)")
    ap.add_argument("--ours", type=Path, default=ROOT / MANIFESTS[0], help="use this list of ours (for tests)")
    args = ap.parse_args()
    if args.out.exists():
        sys.exit(f"{args.out} already exists; choose a new folder.")

    if args.manifest:
        theirs = json.loads(args.manifest.read_text(encoding="utf-8"))
    else:
        subprocess.run(["git", "fetch", "-q", "upstream"], cwd=ROOT, check=True)
        theirs = json.loads(subprocess.run(["git", "show", "upstream/main:data/latest.json"], cwd=ROOT, check=True,
                                           capture_output=True).stdout)
    ours = json.loads(args.ours.read_text(encoding="utf-8"))
    entries, new, notes = merge(ours, theirs)
    packs = [Pack(p) for p in entries]
    print(f"Elvlin's data revision {theirs['revision']}, app {theirs['app']['version']} ({theirs['app']['versionCode']})")
    print("New packs: " + (", ".join(new) or "none"))
    for note in notes:
        print(f"  Look at this: {note}")

    print("\nOur data on his newest files:")
    friends = next((p for p in reversed(packs) if p.ours and OVERLAY in p.files), None)
    if not friends:
        sys.exit(f"None of our packs has {OVERLAY}")
    with tempfile.TemporaryDirectory(dir=ROOT / ".build") as tmp:
        release = Release(packs, Path(tmp), friends.local or friends.get(OVERLAY).parents[2])
        release.run_all()
        made, kept = set(), []
        for path in sorted(p for p in release.out.rglob("*") if p.is_file()):
            name = path.relative_to(release.out).as_posix()
            made.add(name)
            last = next((p for p in reversed(packs) if name in p.files), None)
            if not last or not same(name, path, last):
                kept.append(name)
                (args.out / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, args.out / name)
        failed = [n for n, error in release.results if error]

    print(f"\n{len(made)} files made; {len(kept)} differ from what players would get now" + (f", in {args.out}:" if kept else "."))
    for name in kept:
        print(f"  {name}")
    lost = replaced(packs, new, made)
    if lost:
        print("\nLook at these by hand: his release replaces them and no script made them again:")
        for line in lost:
            print(f"  {line}")

    app_ok = True
    if not args.no_app:
        print("\nOur app patches on his newest app:")
        done = subprocess.run([sys.executable, str(ROOT / "scripts/build_release.py"), "check", "--base-apk", str(get_app(theirs["app"]))],
                              capture_output=True, text=True)
        app_ok = done.returncode == 0
        print((done.stdout.split("Result:")[-1].strip("\n") + "\n" + done.stderr[-1500:]).rstrip())

    print("\n" + "=" * 60)
    if failed or lost or notes or not app_ok:
        print("Needs work: " + "; ".join(filter(None, [
            f"{len(failed)} data steps failed ({', '.join(failed)})" if failed else "", f"{len(lost)} files to look at" if lost else "",
            f"{len(notes)} notes about his packs" if notes else "", "" if app_ok else "app patches failed"])))
    else:
        print("Everything carried over." + (" App patches were not tried." if args.no_app else ""))
    if args.write and new:
        if failed or not app_ok:
            sys.exit("The lists were not changed, because something failed.")
        for rel in MANIFESTS:
            data = json.loads((ROOT / rel).read_text(encoding="utf-8"))
            data["packs"] = entries
            data["downloadBytes"], data["installedBytes"] = (sum(p[k] for p in entries) for k in ("size", "unpackedSize"))
            (ROOT / rel).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        print("His new packs are in both lists. Now add ours with build_release.py pack, which raises the revision.")
    if failed or not app_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
