#!/usr/bin/env python3
"""Write mods/clash/season_rewards.json: what each Clash of Wills season's original ranking paid, with item ids.

The list comes from Elvlin's game-assets.apk (rules/content/clash_level_rewards.json), which has the original
ranking rewards as text. His offline server never pays them; scripts/clash_seasons.py does, when a season is ended.

  python3 scripts/build_clash_rewards.py --game-assets game-assets.apk --bosses mods/clash/bosses.json
"""
import argparse
import json
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = "assets/rules/content/clash_level_rewards.json"
TROPHIES = ("Gold", "Silver", "Bronze")

# Name in the original list -> grant. Tickets are kind 23, other items kind 20.
ITEMS = {
    "Xenostone Shard": {"item_type": 20, "item_id": 1209001426},
    "Super Trust Moogle Exchange Ticket": {"item_type": 20, "item_id": 106211340},
    "NV EX Ticket (3★/4★/5★/NV)": {"item_type": 23, "item_id": 110160},
    "NV EX Ticket (4★/5★/NV)": {"item_type": 23, "item_id": 110170},
    "NV EX Ticket (5★/NV)": {"item_type": 23, "item_id": 110180},
    "4★+ Guaranteed Ticket": {"item_type": 23, "item_id": 70},
    "10% Summon Ticket (5★/NV)": {"item_type": 23, "item_id": 230},
    "30% Summon Ticket (5★/NV)": {"item_type": 23, "item_id": 240},
}
# Trust is in tenths of a percent, as in the save.
MOOGLE_BY_STARS = {"5": "904000105", "4": "904000104", "1": "904000101"}
MINITUAR = {"master_id": "900020401", "level": 60, "total_exp": 4400000}


def parse(text: str, season: str, base_emblem: int) -> dict:
    for i, trophy in enumerate(TROPHIES):
        if text == f"{season} - {trophy}":
            return {"name": text, "emblem": base_emblem + 1 + i}
    m = re.fullmatch(r"(.+) \((\d+)\)", text)
    if not m:
        raise SystemExit(f"Unknown reward: {text!r}")
    name, count = " ".join(m[1].split()), int(m[2])
    if name in ITEMS:
        return {"name": name, "count": count, "item": ITEMS[name]}
    if name == "King Metal Minituar (Max level)":
        return {"name": name, "count": count, "unit": MINITUAR}
    m = re.fullmatch(r"(\d)-star Trust Moogle \(ALL (\d+)%\)", name)
    if not m or m[1] not in MOOGLE_BY_STARS:
        raise SystemExit(f"Unknown reward: {text!r}")
    return {"name": name, "count": count,
            "unit": {"master_id": MOOGLE_BY_STARS[m[1]], "level": 1, "trust": int(m[2]) * 10}}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--game-assets", type=Path, required=True)
    ap.add_argument("--bosses", type=Path, default=ROOT / "mods/clash/bosses.json")
    ap.add_argument("--out", type=Path, default=ROOT / "mods/clash/season_rewards.json")
    args = ap.parse_args()

    with zipfile.ZipFile(args.game_assets) as z:
        source = json.loads(z.read(SOURCE))["seasons"]
    bosses = json.loads(args.bosses.read_text(encoding="utf-8"))
    assert set(source) == {b["area"] for b in bosses}, "season lists differ"

    seasons, last_full = {}, None
    for boss in bosses:
        s, area = source[boss["area"]], boss["area"]
        assert s["name"] == boss["event"], (s["name"], boss["event"])
        (base,) = s["levels"]["99"]["emblems"]
        ranks = [{"rank": r["rank"], "rewards": [parse(t, s["name"], base) for t in r["rewards"]]}
                 for r in s["ranking"]]
        complete = len(ranks[0]["rewards"]) > 1
        if complete:
            last_full = ranks
        else:
            # The last five seasons only list one thing per rank. Pay them like the season before them,
            # with their own Gold, Silver and Bronze emblems.
            own = [r["rewards"][0] for r in ranks[:3]]
            assert [r["rank"] for r in ranks] == [r["rank"] for r in last_full]
            assert all("emblem" in r for r in own)
            ranks = [{"rank": r["rank"], "rewards": ([own[i]] if i < 3 else []) +
                      [x for x in r["rewards"] if "emblem" not in x]} for i, r in enumerate(last_full)]
        seasons[boss["dungeon"]] = {"event": s["name"], "boss": boss["boss"], "from_list": complete, "ranks": ranks}

    lines = [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in seasons.items()]
    args.out.write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
    print(f"{args.out}: {len(seasons)} seasons, {sum(not s['from_list'] for s in seasons.values())} filled in")


if __name__ == "__main__":
    main()
