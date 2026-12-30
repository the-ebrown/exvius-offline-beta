#!/usr/bin/env python3
"""Give Clash of Wills events their own Vortex banner, with number, boss name and event name.

All 35 Clashes share event_clash_of_wills.png. Each has its own entry in three lists in Elvlin's game-assets.apk;
this puts copies with our file names in custom-rules.apk (files there replace his) and adds the pictures.
Only the events in mods/cow_banners/manifest.json change, so a partial set works. The folder keeps the shared name, with
our own picture (cow_base_banner.png). Run it after
patch_event_scoring.py, which writes one of the same lists.

  python3 scripts/patch_clash_banners.py --game-assets game-assets.apk --out mods/custom-r26
"""
import argparse
import hashlib
import io
import json
import shutil
import struct
import zipfile
from pathlib import Path

from patch_event_scoring import newest_assets

ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "mods" / "cow_banners"
SHARED = "event_clash_of_wills.png"
FOLDER = ART / "cow_base_banner.png"
ARCHIVE, EVENT_ART, TREE = (f"assets/rules/{n}.json" for n in ("event_archive", "event_art", "event_banner_tree"))


def check_picture(path: Path) -> bytes:
    data = path.read_bytes()
    # PNG header: size, 8 bits a channel, colour type 6 (RGBA)
    if data[:8] != b"\x89PNG\r\n\x1a\n" or struct.unpack(">IIBB", data[16:26]) != (640, 240, 8, 6):
        raise SystemExit(f"{path.name}: must be a 640x240 PNG with transparency")
    return data


def load_banners() -> dict:
    bosses = {b["area"]: b for b in json.loads((ROOT / "mods/clash/bosses.json").read_text(encoding="utf-8"))}
    banners = {}
    for m in json.loads((ART / "manifest.json").read_text(encoding="utf-8")):
        area, name = str(m["area_id"]), m["filename"]
        boss = bosses.get(area)
        if not boss or area in banners or m["num"] != boss["num"] or m["event_name"] != boss["event"]:
            raise SystemExit(f"{name}: number or event name does not match mods/clash/bosses.json ({boss})")
        source, inside = ART / name, ART / "headers" / f"header_{m['num']:02d}.png"
        for path in (source, inside):
            data = check_picture(path)
        # "file" is the banner in the list, "inside" the picture on the opened event's own screen
        banners[area] = {"file": name, "source": source, "inside": name[:-4] + "_in.png", "inside_source": inside,
                         "data": data, "num": m["num"], "boss": m["boss_name"]}
    return banners


def rename(rows: list, banners: dict, key: str, what: str, use: str) -> None:
    for area, b in banners.items():
        found = [r for r in rows if str(r.get(key)) == area and r.get("filename") == SHARED]
        if len(found) != 1:
            raise SystemExit(f"{what}: Clash {area} found {len(found)} times")
        found[0]["filename"] = b[use]


def own_folder(tree: dict, events: list) -> None:
    """Move the Clash folder from inside Challenges to the Special tab, next to Dark Visions.

    The folder and the first Clash share area 7100, and an area has one picture, so a folder inside another folder
    always shows the same picture as its first event. Folders on a tab have their own picture (as Dark Visions does,
    with 01 inside). A new area for the folder does not work: the game hides inner folders without battles.
    The folder's first event must name the same tab, or the folder is not shown at all.
    """
    children = tree["parents"]["challenges"]["children"]
    inside = [c for c in children if c.get("parent_id") == "clash_of_wills"]
    roots = tree["roots"]
    place = [i for i, r in enumerate(roots) if r["parent_id"] == "family_dark_visions"]
    if len(inside) != 1 or len(place) != 1 or any(r["parent_id"] == "clash_of_wills" for r in roots):
        raise SystemExit("banner list: the Clash folder is not where it was, check it by hand")
    children.remove(inside[0])
    roots.insert(place[0] + 1, {"area_id": "7100", "parent_id": "clash_of_wills", "tab": roots[place[0]]["tab"],
                                "always_visible": True})
    by_area = {e["area"]: e for e in events}
    for key in ("vortex_tab", "vortex_category"):
        by_area["7100"][key] = by_area[roots[place[0]]["area_id"]][key]


def allow_banners(tree: dict, banners: dict) -> None:
    """Let the Clash's own screen load its banner.

    That screen only takes pictures that belong to a folder in the banner list (or that are built into the app);
    any other name shows as plain white. So each banner gets a folder that nothing links to and that holds nothing.
    """
    for area, b in banners.items():
        key = f"banner_clash_{area}"
        if key in tree["parents"]:
            raise SystemExit(f"banner list already has {key}")
        tree["parents"][key] = {"area_id": "7100", "label": "Clash of Wills", "filename": b["inside"], "children": []}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True, help="data pack folder that already has custom-rules.apk")
    args = ap.parse_args()
    banners = load_banners()
    check_picture(FOLDER)
    overlay = args.out / "static/client/custom-rules.apk"

    with zipfile.ZipFile(overlay) as z:
        files = [(i, z.read(i)) for i in z.infolist()]
    ours = {i.filename: data for i, data in files}
    with zipfile.ZipFile(io.BytesIO(newest_assets(args.game_assets))) as z:
        archive, art, tree = (json.loads(ours.get(n) or z.read(n)) for n in (ARCHIVE, EVENT_ART, TREE))

    rename(archive["events"], banners, "area", "event list", "inside")
    rename(tree["parents"]["clash_of_wills"]["children"], banners, "area_id", "banner list", "file")
    own_folder(tree, archive["events"])
    allow_banners(tree, banners)
    for area, b in banners.items():
        for row in (art["events"][area], art["dungeons"][area + "01"]):
            if row["filename"] != SHARED:
                raise SystemExit(f"art list: Clash {area} already has {row['filename']}")
            row.update(filename=b["inside"], runtime_file=f"data/overlay/en/sd/area/{b['inside']}",
                       runtime_sha256=hashlib.sha256(b["data"]).hexdigest(), size=[640, 240],
                       conversion="Exvius Custom banner with the boss name")

    new = {ARCHIVE: archive, EVENT_ART: art, TREE: tree}
    files = [(i, d) for i, d in files if i.filename not in new]
    for name, content in new.items():
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))  # fixed date: the same input gives the same file
        info.compress_type = zipfile.ZIP_DEFLATED
        files.append((info, json.dumps(content, ensure_ascii=False, separators=(",", ":")).encode()))
    with zipfile.ZipFile(overlay, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for info, data in files:
            z.writestr(info, data)

    folder = args.out / "native/en/sd/area"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(FOLDER, folder / SHARED)
    for b in banners.values():
        shutil.copyfile(b["source"], folder / b["file"])
        shutil.copyfile(b["inside_source"], folder / b["inside"])
        print(f"{b['num']:02d} {b['boss']}: {b['file']}")
    print(f"{len(banners)} of 35 Clash banners in {args.out}")


if __name__ == "__main__":
    main()
