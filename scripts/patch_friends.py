#!/usr/bin/env python3
"""
Generate a custom-rules.apk overlay containing rules/friends.json that preserves
all of Elvlin's upstream offline friends and appends mirrored Season 5 units
from a pulled Exvius save archive (Party 3 + Roca from Party 2).

Usage:
    python3 scripts/patch_friends.py \
        --save save/pulled/Main-Custom-2026-12-20_121420-0600.zip \
        --out-dir mods/custom-r15
"""

from __future__ import annotations

import argparse
import io
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BASE_PACK = ROOT / ".build" / "exvius-content-r54.zip"
DEFAULT_BASE_CACHE = ROOT / ".build" / "cache" / "base_friends.json"

# Units to mirror: (display_name, deck_index_0based, slot_index_or_None_for_all, master_id_filter)
# Party 3 is deck index 2 (all 5 slots); Party 2 is deck index 1 (Roca = 810004527).
MIRROR_SPECS = [
    ("ebrown-Seph", 2, 0, "810002027"),
    ("ebrown-Fina", 2, 1, "810004727"),
    ("ebrown-Daisy", 2, 2, "810004627"),
    ("ebrown-Snov", 2, 3, "810005027"),
    ("ebrown-R&L", 2, 4, "810005127"),
    ("ebrown-Roca", 1, 2, "810004527"),
]

CUSTOM_FRIEND_ID_START = 900000201


def load_base_friends(base_pack: Path, cache_path: Path) -> dict:
    if cache_path.is_file():
        return json.loads(cache_path.read_text(encoding="utf-8"))
    if not base_pack.is_file():
        raise FileNotFoundError(
            f"Neither cached {cache_path} nor upstream pack {base_pack} exists."
        )
    with zipfile.ZipFile(base_pack) as z:
        apk_bytes = z.read("static/client/game-assets.apk")
    with zipfile.ZipFile(io.BytesIO(apk_bytes)) as az:
        raw = az.read("assets/rules/friends.json")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(raw)
    return json.loads(raw.decode("utf-8"))


def build_friend_entry(
    friend_id: int,
    display_name: str,
    rank: int,
    unit: dict,
    esper_id: int,
    beasts_by_id: dict[str, dict],
    vcs_by_uid: dict[str, dict],
) -> dict:
    eq_map = unit.get("equipment") or {}
    equipment = [int(eq_map.get(str(slot), 0) or 0) for slot in range(1, 7)]

    abilities = [int(m) for m in (unit.get("materia") or []) if int(m or 0) != 0]

    vc_raw = str(unit.get("vision_card") or "")
    vc_uid = vc_raw.split("-")[-1] if vc_raw else ""
    vc_obj = vcs_by_uid.get(vc_uid)
    vc_master = str(vc_obj["vc_id"]) if vc_obj and vc_obj.get("vc_id") else ""

    beast = beasts_by_id.get(str(esper_id)) if esper_id else None

    unit_obj: dict = {
        "master_id": int(unit["master_id"]),
        "level": int(unit.get("level", 120)),
        "lb_level": int(unit.get("lb_level", 40)),
        "equipment": equipment,
        "abilities": abilities,
    }
    if int(unit.get("lb_exp", 0) or 0) > 0:
        unit_obj["lb_exp"] = int(unit["lb_exp"])
    if vc_master:
        unit_obj["vision_card"] = vc_master
    if beast:
        unit_obj["esper"] = int(beast["esper_id"])
        unit_obj["esper_rarity"] = int(beast.get("rarity", 3))
        unit_obj["esper_level"] = int(beast.get("level", 60))

    return {
        "display_name": display_name,
        "friend_id": friend_id,
        "rank": rank,
        "unit": unit_obj,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build custom-rules.apk with mirrored Season 5 friends.")
    parser.add_argument("--save", required=True, type=Path, help="Path to pulled save .zip")
    parser.add_argument("--out-dir", required=True, type=Path, help="Output mod pack directory (e.g. mods/custom-r15)")
    parser.add_argument("--base-pack", type=Path, default=DEFAULT_BASE_PACK, help="Upstream pack containing game-assets.apk")
    parser.add_argument("--base-cache", type=Path, default=DEFAULT_BASE_CACHE, help="Cached base friends.json path")
    args = parser.parse_args()

    base_data = load_base_friends(args.base_pack, args.base_cache)
    friends = list(base_data["friends"])
    existing_ids = {int(f["friend_id"]) for f in friends}

    with zipfile.ZipFile(args.save) as z:
        save = json.loads(z.read("campaign.json").decode("utf-8"))

    decks = save["party"]["decks"]
    beast_decks = save.get("beast_decks", {})
    beasts_by_id = {str(b["esper_id"]): b for b in save.get("beasts", [])}
    roster_by_id = {str(u["instance_id"]): u for u in save.get("roster", [])}
    vcs_by_uid = {str(v["user_vc_id"]): v for v in save.get("vision_cards", [])}
    player_rank = int(save.get("rank", {}).get("rank", 200) if isinstance(save.get("rank"), dict) else (save.get("rank") or 200))
    if player_rank < 1:
        player_rank = 200

    added = []
    next_id = CUSTOM_FRIEND_ID_START
    for display_name, deck_idx, slot_idx, expected_master in MIRROR_SPECS:
        deck = decks[deck_idx]
        member = next((m for m in deck["members"] if m["disp_order"] == slot_idx), None)
        if member is None:
            raise RuntimeError(f"Deck {deck_idx} slot {slot_idx} is empty in {args.save}")
        unit = roster_by_id[str(member["instance_id"])]
        if expected_master and str(unit["master_id"]) != expected_master:
            raise RuntimeError(
                f"Deck {deck_idx} slot {slot_idx} has master_id {unit['master_id']}, expected {expected_master}"
            )
        b_slots = beast_decks.get(str(deck_idx), [])
        esper_id = int(b_slots[slot_idx]) if slot_idx < len(b_slots) else 0

        while next_id in existing_ids:
            next_id += 1
        existing_ids.add(next_id)

        entry = build_friend_entry(
            friend_id=next_id,
            display_name=display_name,
            rank=player_rank,
            unit=unit,
            esper_id=esper_id,
            beasts_by_id=beasts_by_id,
            vcs_by_uid=vcs_by_uid,
        )
        friends.append(entry)
        added.append(entry)
        next_id += 1

    out_json = json.dumps({"friends": friends}, indent=2, ensure_ascii=False).encode("utf-8")

    # Package as static/client/custom-rules.apk (plain APK/ZIP with assets/rules/friends.json)
    apk_out = args.out_dir / "static" / "client" / "custom-rules.apk"
    apk_out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(apk_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as az:
        az.writestr("assets/rules/friends.json", out_json)

    print(f"Base friends : {len(base_data['friends'])}")
    print(f"Added friends: {len(added)}")
    for e in added:
        u = e["unit"]
        print(
            f"  [{e['friend_id']}] {e['display_name']:14s} master={u['master_id']} "
            f"lv={u['level']} lb={u['lb_level']} esper={u.get('esper', 0)} vc={u.get('vision_card', '-')}"
        )
    print(f"Total friends: {len(friends)}")
    print(f"Wrote overlay: {apk_out} ({apk_out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
