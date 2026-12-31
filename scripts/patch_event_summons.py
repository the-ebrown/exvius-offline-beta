#!/usr/bin/env python3
"""Add the missing coin summons of five wave events, and the coins their battles should drop.

Bad Hare Day, Training with Elena, Curse of the Tree Demon, Cattle-clysmic Beginnings and Yearning for Peace had a Raid
Summon with their crafting materials. Elvlin's game has the coins, materials and recipes, but not the summons, and
battles give coins only once, for their missions. mods/event_summons/summons.json has prizes, costs and drops from the
Exvius Wiki. The wiki has no odds or counts: "share" (percent of all summons) and the counts there are our estimates.

  python3 scripts/patch_event_summons.py --game-assets game-assets.apk --out mods/custom-r30

  --game-assets  Elvlin's newest game-assets.apk, or his data packs, oldest first (the newest copy is used)
  --out          pack folder with our custom-rules.apk; the banners go there too
  --area-art     folder with the events' own banners (event_<area>.png), copied to the summon list

Run it after build_notices.py, patch_event_drops.py and patch_clash_forms.py: they write the same overlay or battle list.
If Elvlin adds one of these summons or drops himself, the script stops or keeps his.
"""
import argparse
import io
import json
import shutil
import zipfile
from pathlib import Path

from patch_event_drops import ENCOUNTERS, FRAGMENT, MEDAL, drops
from patch_summon_odds import FULL, newest_assets

ROOT = Path(__file__).resolve().parent.parent
RULES = "assets/rules/"
INDEX, RAIDS, OFFERS, LINKS = (RULES + n for n in (
    "summon/index.json", "gacha_raid.json", "raid_summon_offers.json", "raid_summon_links.json"))
BANNERS = "native/en/sd/static_banner/gacha/main"
KINDS = {"unit": 10, "item": 20, "ticket": 23}


def trust(moogle: int, points: int, name: str, target: str | None) -> dict:
    row = {"kind": 10, "id": moogle, "count": 1, "affinity_points": [str(points), ""], "display_name": name}
    if target:
        row["affinity_info"] = [f"{target}:1:1000:10:30:50", ""]
    return row


def pool(event: dict, common: dict) -> list:
    """Each group's share is split evenly over its rows."""
    out = []
    for group in event["prizes"]:
        rows = common[group["use"]] if "use" in group else group["rows"]
        for row in rows:
            if "trust" in row:
                made = trust(row["id"], row["trust"], row["name"], row.get("for"))
            else:
                made = {"kind": KINDS[row["kind"]], "id": row["id"], "count": row.get("count", 1)}
                if "level" in row:
                    made["level"] = row["level"]
            out.append({**made, "rate": group["share"] / 100 / len(rows)})
    if abs(sum(r["rate"] for r in out) - 1) > 1e-9:
        raise SystemExit(f"{event['name']}: the shares don't add up to 100")
    return out


def insert(ids: list, new: str, release: str, dates: dict) -> None:
    """After the last raid summon that isn't newer, else at the end."""
    older = [i for i, x in enumerate(ids) if x in dates and dates[x] <= release]
    ids.insert(older[-1] + 1 if older else len(ids), new)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, nargs="+", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--area-art", type=Path, required=True)
    args = ap.parse_args()
    config = json.loads((ROOT / "mods/event_summons/summons.json").read_text(encoding="utf-8"))
    overlay = args.out / "static/client/custom-rules.apk"
    with zipfile.ZipFile(overlay) as z:
        files = {i.filename: (i, z.read(i)) for i in z.infolist()}
    assets = zipfile.ZipFile(io.BytesIO(newest_assets(args.game_assets)))

    def load(name: str) -> dict:
        return json.loads((files[name][1] if name in files else assets.read(name)).decode("utf-8-sig"))

    index, raids, offers, links, battles = map(load, (INDEX, RAIDS, OFFERS, LINKS, ENCOUNTERS))
    dates = {b["id"]: b["release"] for b in raids["banners"]}
    known = {str(b["id"]) for b in index["banners"]}
    new = {}
    for event in config["events"]:
        area, coin = event["area"], event["coin"]
        summon, art = str(9600000 + area), f"event_{area}.png"
        cost = {"kind": "item", "item_id": coin, "amount": event["cost"], "is_coin": True}
        if summon in known or str(coin) in offers["currencies"] or any(x["event_id"] == str(area) for x in links["links"]):
            raise SystemExit(f"{event['name']}: there is a summon for this event now")
        if not (args.area_art / art).is_file():
            raise SystemExit(f"{art} is not in {args.area_art}")
        base = {"id": summon, "name": f"{event['name']} Raid Summon", "name_override": True, "type": "normal",
                "release": event["release"], "detail_id": summon + "1", "cost": cost, "draws": 1, "exe_type": "primary",
                "art": {"banner": art, "detail_banner": art, "anime_file": "gacha_animation",
                        "anime_name": "gacha_moogle_normal/anime"}, "img_btn_primary": "gacha_btns_gold_1"}
        full = {**base, "tab": "free", "reward_pool": pool(event, config["common"]), "raid_event_id": str(area),
                "raid_currency_id": coin, "activation_ready": True, "season": event["season"],
                "rate_source": {"url": event["wiki"], "scope": "Prizes from the wiki; odds and counts are estimates."}}
        new[f"{FULL}{summon}.json"] = full
        raids["banners"].append(full)
        entry = {**base, "_list_only": True, "_list_permanent": False, "preview_units": [], "_list_unit_name": "", "tab": "pay"}
        order = [str(b["id"]) for b in index["banners"]]
        insert(order, summon, event["release"], dates)
        index["banners"].insert(order.index(summon), entry)
        groups = [g for g in index["groups"] if g["id"] in ("standard", event["season"])]
        if len(groups) != 2:
            raise SystemExit("The summon list has other groups now")
        for group in groups:
            insert(group["ids"], summon, event["release"], dates)
            group["count"] = len(group["ids"])
        dates[summon] = event["release"]
        offers["currencies"][str(coin)] = {"normal": {
            "source_url": event["wiki"], "single_cost": event["cost"], "batch_limit": event["batch"]}}
        links["links"].append({"event_id": str(area), "dungeon_id": f"{area}01", "gacha_id": summon, "banner_id": summon,
                               "name": event["name"]})
        done = 0
        for battle in event["battles"]:
            for number in range(battle["first"], battle.get("last", battle["first"]) + 1):
                mission = f"{area}01{number:02}"
                found = battles["missions"].get(mission)
                if not found or battle["boss"] not in [e["enemy"] for e in found["enemies"]]:
                    raise SystemExit(f"{mission}: no battle with {battle['boss']}")
                rows = found["bundle"]["y35YvQjZ"]
                if any(row[FRAGMENT] or row[MEDAL] for row in rows):
                    print(f"  {mission}: Elvlin has his own drops now, kept")
                    continue
                rows[-1][FRAGMENT] = drops([(coin, battle["coins"])])   # the last enemy: paid once per battle
                done += 1
        (args.out / BANNERS).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.area_art / art, args.out / BANNERS / art)
        print(f"  {event['name']}: summon {summon} with {len(full['reward_pool'])} prizes, coins in {done} battles")
    new.update({INDEX: index, RAIDS: raids, OFFERS: offers, LINKS: links, ENCOUNTERS: battles})
    for name, data in new.items():
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))     # fixed date: the same input gives the same file
        info.compress_type = zipfile.ZIP_DEFLATED
        files[name] = (info, json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode())
    with zipfile.ZipFile(overlay, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for info, data in files.values():
            z.writestr(info, data)
    print(f"Wrote {overlay}: {len(config['events'])} event summons")


if __name__ == "__main__":
    main()
