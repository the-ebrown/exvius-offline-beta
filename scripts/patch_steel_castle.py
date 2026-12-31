#!/usr/bin/env python3
"""Steel Castle Coins drop in Steel Castle Melfikya (Equip. Enhance), and a shop takes them.

The game has the coin, the weapons, their Enhancites and the "+" recipes, but nothing gives the coin and there is no
shop. In the original game the coins came from the castle's monthly event points, which Elvlin's server doesn't keep, so
each floor drops them instead: 3 per 100 of its points, 300 for all ten floors. Prices are those on the Exvius Wiki.
Protective Pendant++ is our addition: it was only in a bundle for real money.

  python3 scripts/patch_steel_castle.py --game-assets game-assets.apk --overlay mods/custom-r31/static/client/custom-rules.apk

  --game-assets  Elvlin's newest game-assets.apk, or his data packs, oldest first (the newest copy is used)
  --overlay      our custom-rules.apk, changed in place

Run it after build_notices.py and patch_event_drops.py, which write the overlay and the same monster table.
The server numbers shops by their place in the list, so ours goes at the end. Without a category it is on the page
"Coin Exchange Shops", with the EX Coin and Daily Coin shops. patch_banner_table.py gives it its banner,
which the game shows only if the server says it is open: that is what the four new links are for.
"""
import argparse
import io
import json
import zipfile
from pathlib import Path

from patch_banner_table import CASTLE_SHOP, FIRST_SHOP, SHOPS as BANNERS
from patch_event_drops import MEDAL, PARTS, drops
from patch_summon_odds import newest_assets

SHOPS = "assets/rules/content/permanent_shops.json"
LINKS = "assets/rules/raid_summon_links.json"      # the server also calls every banner in this list open
GROUPS = "assets/rules/content/battle/F_BATTLE_GROUP_MST.tsv"
COIN = 1209001709
GEAR_PRICE, BUNDLE_PRICE = 200, 800
# floor: (monster, its name, how many of it, coins from each)
FLOORS = {1: (102003010, "マーキュリバット", 1, 9), 2: (108006007, "おにび", 1, 12), 3: (104021032, "ボム", 1, 15),
          4: (105017001, "ジョーカー", 1, 18), 5: (205047000, "カタンナーバ", 2, 10), 6: (212016001, "バティン", 1, 27),
          7: (208005000, "うばいつくすもの", 1, 33), 8: (312006000, "デッドリーナイト", 1, 40),
          9: (207045000, "ミヅチ", 1, 50), 10: (404007000, "オリヴィエル", 1, 76)}
# weapon, its Enhancite, recipe of the "+" version
GEAR = [(1100000596, 1209001710, 1000000350),   # Abbess's Staff
        (1100000599, 1209001711, 1000000351),   # Forgotten Edge
        (1100000617, 1209001712, 1000000352),   # Moonscourge
        (1100000600, 1209001751, 1000000382),   # Jester's Claymore
        (1100000542, 1209001752, 1000000383),   # Mana Willow
        (1100000523, 1209001753, 1000000384),   # Wandering Knight's Lance
        (1100000558, 1209001807, 1000000418),   # Dah Hamma
        (1100000590, 1209001808, 1000000419),   # Mint Magic Stick
        (1100000636, 1209001809, 1000000420),   # Forgotten Ceremonial Blade
        (1100000755, 1209001873, 1000000441),   # Jungle Machete
        (1100000757, 1209001874, 1000000442),   # Cold Tyrant's Blade
        (1100000759, 1209001875, 1000000443),   # Hayabusa Gloves
        (1100000792, 1209001945, 1000000473),   # Daybreak's Dial
        (1100000794, 1209001946, 1000000474),   # Dragonspine
        (1100000796, 1209001947, 1000000475),   # Scepter of Evocation
        (1100000808, 1209002015, 1000000488),   # Slice Slice Revolution
        (1100000810, 1209002016, 1000000489),   # T-Radius
        (1100000812, 1209002017, 1000000490)]   # Solitude Snake
PENDANT = (1209001716, 1000000354)              # Protective Pendant+ itself comes from Grave Hexvius


def table(raw: bytes) -> tuple[list, list]:
    lines = raw.split(b"\n")
    return json.loads(lines[0].decode("utf-8-sig").lstrip("#"))["fields"], lines


def check_floors(raw: bytes) -> None:
    """Each floor's monster must be in that floor's battle only, as often as we count on."""
    fields, lines = table(raw)
    group, monster = fields.index("2fY1IomW"), fields.index("xqartN26")
    rows = [line.split(b"\t") for line in lines[1:] if line.strip()]
    for floor, (who, name, count, _) in FLOORS.items():
        groups = [r[group].decode() for r in rows if r[monster].strip().decode() == str(who)]
        if len(groups) != count or len(set(groups)) != 1 or not groups[0].startswith(f"786{floor:02}"):
            raise SystemExit(f"Floor {floor}: {name} is in battles {groups} now")


def fill(raw: bytes) -> bytes:
    fields, lines = table(raw)
    who, title, medal = (fields.index(k) for k in ("xqartN26", "G4L0YIB2", MEDAL))
    wanted = {str(m): (floor, name, coins) for floor, (m, name, _, coins) in FLOORS.items()}
    if medal == len(fields) - 1:
        raise SystemExit("The drop field is the last one now")
    for i, line in enumerate(lines[1:], 1):
        cells = line.split(b"\t")
        if len(cells) != len(fields) or cells[who].decode() not in wanted:
            continue
        floor, name, coins = wanted.pop(cells[who].decode())
        if cells[title].decode() != name or cells[medal]:
            raise SystemExit(f"Floor {floor}: {cells[title].decode()} has other data or drops now")
        cells[medal] = drops([(COIN, coins)]).encode()
        lines[i] = b"\t".join(cells)
    if wanted:
        raise SystemExit(f"Monsters not found: {sorted(wanted)}")
    return b"\n".join(lines)


def add_shop(raw: bytes) -> bytes:
    data = json.loads(raw.decode("utf-8-sig"))
    if any(shop["currency"] == [20, str(COIN)] for shop in data["shops"]):
        raise SystemExit("There is a Steel Castle Coin shop now")
    products = []
    for gear, stone, recipe in GEAR:
        products += [{"price": GEAR_PRICE, "limit": 1, "reward": f"21:{gear}:1"},
                     {"price": BUNDLE_PRICE, "limit": 1, "reward": f"20:{stone}:1,60:{recipe}:1"}]
    products.append({"price": BUNDLE_PRICE, "limit": 1, "reward": f"20:{PENDANT[0]}:1,60:{PENDANT[1]}:1"})
    data["shops"].append({"name": "Steel Castle Coin Exchange", "currency": [20, str(COIN)], "reset_months": 0,
                          "source": "https://exvius.fandom.com/wiki/Steel_Castle_Coin",
                          "products": products})
    if 850001000 + len(data["shops"]) != CASTLE_SHOP:
        raise SystemExit("Upstream's list of shops changed: set CASTLE_SHOP in patch_banner_table.py to "
                         f"{850001000 + len(data['shops'])}")
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def open_banners(raw: bytes) -> bytes:
    data = json.loads(raw.decode("utf-8-sig"))
    for i, (shop, (name, _)) in enumerate(BANNERS.items()):
        data["links"].append({"event_id": str(shop), "dungeon_id": "0", "gacha_id": str(shop),
                              "banner_id": str(FIRST_SHOP + i), "name": name})
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, nargs="+", required=True)
    ap.add_argument("--overlay", type=Path, required=True)
    args = ap.parse_args()
    with zipfile.ZipFile(args.overlay) as z:
        files = {i.filename: (i, z.read(i)) for i in z.infolist()}
    with zipfile.ZipFile(io.BytesIO(newest_assets(args.game_assets))) as z:
        def read(name: str) -> bytes:
            return files[name][1] if name in files else z.read(name)
        check_floors(read(GROUPS))
        new = {PARTS: fill(read(PARTS)), SHOPS: add_shop(read(SHOPS)), LINKS: open_banners(read(LINKS))}
    for name, data in new.items():
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))     # fixed date: the same input gives the same file
        info.compress_type = zipfile.ZIP_DEFLATED
        files[name] = (info, data)
    with zipfile.ZipFile(args.overlay, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for info, data in files.values():
            z.writestr(info, data)
    total = sum(count * coins for _, _, count, coins in FLOORS.values())
    print(f"Wrote {args.overlay}: {total} coins for ten floors, shop with {2 * len(GEAR) + 1} offers")


if __name__ == "__main__":
    main()
