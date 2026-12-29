#!/usr/bin/env python3
"""
Edit an Exvius Offline / Exvius Custom exported save (.zip), apply reusable grant presets
(units, enhancement units, items, equipment, materia, Vision Cards), and re-compute
manifest SHA-256 hashes.

Examples:
  # Apply 700M Gil, 750k Lapis, Season 5 Guardians team, and Enhancement/Awakening bundle:
  python3 scripts/edit_save.py \
      --in save/pulled/MySave.zip \
      --out save/exvius-custom-save.zip \
      --gil 700,000,000 \
      --lapis 750,000 \
      --profile-name "Exvius Custom" \
      --apply-preset mods/presets/cannon-team.json \
      --apply-preset mods/presets/enhance-bundle.json

  # Push a save zip straight to a connected Android device's Download/Exvius Saves/ folder:
  python3 scripts/edit_save.py --push save/exvius-custom-save.zip
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / ".tools"


def find_adb() -> str:
    adb_local = TOOLS_DIR / "platform-tools" / "adb"
    if adb_local.exists():
        return str(adb_local)
    found = shutil.which("adb")
    if found:
        return found
    sys.exit("adb not found. Run: python3 scripts/setup_tools.py")


def push_save(zip_path: Path) -> None:
    if not zip_path.exists():
        sys.exit(f"Save zip not found: {zip_path}")
    adb = find_adb()
    remote_dir = "/sdcard/Download/Exvius Saves"
    remote_path = f"{remote_dir}/{zip_path.name}"
    subprocess.run([adb, "shell", "mkdir", "-p", f'"{remote_dir}"'], check=True)
    subprocess.run([adb, "push", str(zip_path), remote_path], check=True)
    print(f"\nPushed to tablet: {remote_path}")
    print("In Exvius Custom, tap: Save management -> Import save -> pick", zip_path.name)


def parse_int(val: str) -> int:
    return int(val.replace(",", "").replace("_", ""))


def resolve_currency(raw: str, current: int, max_val: int, label: str, mode: str = "set") -> int:
    """Resolve an absolute ('200') or relative ('+200' / '-200' / mode='add') currency value."""
    s = raw.strip().replace(",", "").replace("_", "")
    if not s:
        return current
    if s.startswith("+") or s.startswith("-"):
        new_val = current + int(s)
    elif mode == "add":
        new_val = current + int(s)
    else:
        new_val = int(s)
    if not (0 <= new_val <= max_val):
        raise ValueError(f"{label} result ({new_val:,}) must be between 0 and {max_val:,}.")
    return new_val


def next_unique_id(existing_ids: list[str], floor_ms: int) -> int:
    nums = [floor_ms]
    for s in existing_ids:
        try:
            nums.append(int(s))
        except (TypeError, ValueError):
            pass
    return max(nums) + 1


def apply_preset(campaign: dict, preset_path: Path) -> dict:
    preset = json.loads(preset_path.read_text(encoding="utf-8"))
    return grant(campaign, {"name": preset_path.name, **preset})


def grant(campaign: dict, preset: dict) -> dict:
    """Add a preset's units, items, equipment, Vision Cards and emblems to the save."""
    now_ms = int(time.time() * 1000)

    roster = campaign.setdefault("roster", [])
    inv = campaign.setdefault("inventory", {})
    inv_items = inv.setdefault("items", [])
    inv_equip = inv.setdefault("equipment", [])
    vcs = campaign.setdefault("vision_cards", [])

    # 1. Units (combat units + enhancement units like cactuars, pots, doors)
    next_uid = next_unique_id([str(u.get("instance_id", "0")) for u in roster], now_ms)
    units_added = 0
    for spec in preset.get("units", []):
        master_id = str(spec["master_id"])
        count = int(spec.get("count", 1))
        level = int(spec.get("level", 1))
        total_exp = int(spec.get("total_exp", 0))
        storage_state = int(spec.get("storage_state", 0))
        trust = spec.get("trust")  # tenths of a percent; Trust Moogles only
        for _ in range(count):
            unit_obj = {
                "instance_id": str(next_uid),
                "master_id": master_id,
                "level": level,
                "exp": 0,
                "total_exp": total_exp,
                "lb_exp": 0,
                "nv_ex_level": 0,
                "guest": 0,
                "storage_state": storage_state,
                "favourite": 0,
                "granted_rarity": None,
                "first_get_unit_id": None,
                "lb_level": 1,
                "equipment": {"1": "0", "2": "0", "3": "0", "4": "0", "5": "0", "6": "0"},
                "materia": [],
                "vision_card": "",
                "affinity_points": ["", ""],
                "affinity_info": ["", ""],
                "brave_shift": 0,
                "skin_id": 0,
            }
            if trust is not None:
                unit_obj["lb_level"] = 0
                unit_obj["affinity_points"] = [str(int(trust)), ""]
                unit_obj["affinity_info"] = ["70:0:0:1000:0:0:0", ""]
            roster.append(unit_obj)
            next_uid += 1
            units_added += 1

    # 2. Items (type 20 = materials/pearls/fragments/crysts/forticites, type 22 = materia)
    item_index = {(int(it["item_type"]), int(it["item_id"])): it for it in inv_items if "item_type" in it and "item_id" in it}
    items_added = 0
    for spec in preset.get("items", []):
        it_type = int(spec["item_type"])
        it_id = int(spec["item_id"])
        cnt = int(spec["count"])
        key = (it_type, it_id)
        if key in item_index:
            item_index[key]["count"] = int(item_index[key].get("count", 0)) + cnt
        else:
            row = {"item_type": it_type, "item_id": it_id, "count": cnt}
            inv_items.append(row)
            item_index[key] = row
        items_added += cnt

    # 3. Equipment (type 21)
    eq_index = {int(eq["item_id"]): eq for eq in inv_equip if "item_id" in eq}
    equip_added = 0
    for spec in preset.get("equipment", []):
        eq_id = int(spec["item_id"])
        cnt = int(spec["count"])
        if eq_id in eq_index:
            eq_index[eq_id]["count"] = int(eq_index[eq_id].get("count", 0)) + cnt
        else:
            row = {"item_id": eq_id, "count": cnt}
            inv_equip.append(row)
            eq_index[eq_id] = row
        equip_added += cnt

    # 4. Vision Cards (type 27)
    next_vc_id = next_unique_id([str(v.get("user_vc_id", "0")) for v in vcs], now_ms + 100000)
    vcs_added = 0
    for spec in preset.get("vision_cards", []):
        vc_id = str(spec["vc_id"])
        cnt = int(spec.get("count", 1))
        lvl = int(spec.get("level", 1))
        for _ in range(cnt):
            vcs.append(
                {
                    "user_vc_id": str(next_vc_id),
                    "vc_id": vc_id,
                    "level": lvl,
                    "exp": 0,
                    "favourite": 0,
                }
            )
            next_vc_id += 1
            vcs_added += 1

    # 5. Player emblems
    if preset.get("emblems"):
        owned = campaign.setdefault("profile", {}).setdefault("owned_emblems", [])
        owned.extend(e for e in dict.fromkeys(int(e) for e in preset["emblems"]) if e not in owned)

    # Refresh derived counts
    counts = campaign.setdefault("counts", {})
    counts["unit"] = sum(1 for u in roster if int(u.get("storage_state", 0)) == 0)
    counts["storage"] = sum(1 for u in roster if int(u.get("storage_state", 0)) != 0)
    counts["equip_item"] = len(inv_equip)
    counts["materia"] = sum(1 for it in inv_items if int(it.get("item_type", 0)) == 22)

    return {
        "name": preset.get("name", ""),
        "units_added": units_added,
        "items_added": items_added,
        "equip_added": equip_added,
        "vcs_added": vcs_added,
    }


DAISY_LEGACY_MAP = {
    1800018172: 709020,
    1800018173: 709021,
    "1800018172": "709020",
    "1800018173": "709021",
}


def migrate_daisy_abilities(obj) -> int:
    """Rewrite legacy Exvius Custom Daisy Cover III/V IDs (1800018172/73) to upstream IDs (709020/21)."""
    count = 0
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, (int, str)) and not isinstance(v, bool) and v in DAISY_LEGACY_MAP:
                obj[k] = DAISY_LEGACY_MAP[v]
                count += 1
            elif isinstance(v, str) and ("1800018172" in v or "1800018173" in v):
                nv = v.replace("1800018172", "709020").replace("1800018173", "709021")
                if nv != v:
                    obj[k] = nv
                    count += 1
            else:
                count += migrate_daisy_abilities(v)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, (int, str)) and not isinstance(v, bool) and v in DAISY_LEGACY_MAP:
                obj[i] = DAISY_LEGACY_MAP[v]
                count += 1
            elif isinstance(v, str) and ("1800018172" in v or "1800018173" in v):
                nv = v.replace("1800018172", "709020").replace("1800018173", "709021")
                if nv != v:
                    obj[i] = nv
                    count += 1
            else:
                count += migrate_daisy_abilities(v)
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect, edit, apply presets, and push Exvius Custom save .zip archives.")
    parser.add_argument("--in", dest="in_zip", default="save/exvius-beta-test-save.zip", help="Input save .zip")
    parser.add_argument("--out", dest="out_zip", default="save/exvius-custom-save.zip", help="Output save .zip")
    parser.add_argument("--gil", help="Gil balance ('700,000,000' to set, or '+50,000,000' / '-10,000' to adjust)")
    parser.add_argument("--lapis", help="Free Lapis balance ('750,000' to set, or '+200' / '-5,000' to adjust)")
    parser.add_argument("--player-name", help="Update in-game player handle_name (e.g. Rain)")
    parser.add_argument("--profile-name", help="Save slot label shown in Save Management")
    parser.add_argument("--apply-preset", action="append", default=[], help="Path to a JSON grant preset (repeatable)")
    parser.add_argument("--migrate-daisy", action="store_true", help="Migrate legacy Daisy Cover III/V IDs (1800018172/73 -> 709020/21) for upstream v0.2.10+")
    parser.add_argument("--show", action="store_true", help="Print current save summary without writing")
    parser.add_argument("--push", metavar="SAVE_ZIP", nargs="?", const="", help="Push output (or given) save .zip to tablet via adb")
    args = parser.parse_args()

    # If user only passed `--push <file>` with no edits, just push that file
    if (
        args.push
        and args.gil is None
        and args.lapis is None
        and not args.player_name
        and not args.profile_name
        and not args.apply_preset
        and not args.migrate_daisy
        and not args.show
    ):
        push_save(Path(args.push).resolve())
        return

    in_path = Path(args.in_zip).resolve()
    if not in_path.exists():
        sys.exit(f"Input save zip does not exist: {in_path}")

    with zipfile.ZipFile(in_path, "r") as zf:
        other_entries = {}
        for name in zf.namelist():
            if name not in ("manifest.json", "campaign.json"):
                other_entries[name] = zf.read(name)
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        campaign = json.loads(zf.read("campaign.json").decode("utf-8"))

    if args.show:
        inv = campaign.get("inventory", {})
        print(f"Save: {in_path}")
        print(f"  Profile Name : {manifest.get('profile_name')}")
        print(f"  Player Name  : {campaign.get('identity', {}).get('handle_name')}")
        print(f"  Rank         : {campaign.get('rank', {}).get('level')}")
        print(f"  Gil          : {campaign.get('currencies', {}).get('gil'):,}")
        print(f"  Lapis (free) : {campaign.get('currencies', {}).get('lapis_free'):,}")
        print(f"  Lapis (paid) : {campaign.get('currencies', {}).get('lapis_paid'):,}")
        print(f"  Roster units : {len(campaign.get('roster', []))}")
        print(f"  Equipment    : {len(inv.get('equipment', []))} unique")
        print(f"  Items/Mat    : {len(inv.get('items', []))} unique")
        print(f"  Vision Cards : {len(campaign.get('vision_cards', []))}")
        return

    currencies = campaign.setdefault("currencies", {})
    if args.gil is not None:
        try:
            currencies["gil"] = resolve_currency(args.gil, int(currencies.get("gil", 0)), 1_000_000_000, "Gil")
        except ValueError as exc:
            sys.exit(f"Error: {exc}")

    if args.lapis is not None:
        try:
            currencies["lapis_free"] = resolve_currency(args.lapis, int(currencies.get("lapis_free", 0)), 999_999_999, "Lapis")
            currencies["lapis_paid"] = 0
        except ValueError as exc:
            sys.exit(f"Error: {exc}")

    if args.player_name:
        campaign.setdefault("identity", {})["handle_name"] = args.player_name

    if args.profile_name:
        manifest["profile_name"] = args.profile_name
        manifest["source_slot"] = args.profile_name

    for p_str in args.apply_preset:
        p_path = Path(p_str).resolve()
        if not p_path.exists():
            sys.exit(f"Preset not found: {p_path}")
        summary = apply_preset(campaign, p_path)
        print(
            f"Applied preset '{summary['name']}': "
            f"+{summary['units_added']} units, +{summary['items_added']} items/materia, "
            f"+{summary['equip_added']} equipment, +{summary['vcs_added']} VCs"
        )

    if args.migrate_daisy:
        replaced = migrate_daisy_abilities(campaign)
        print(f"Daisy legacy ID migration: {replaced} reference(s) updated (1800018172/73 -> 709020/21)")

    # Serialize campaign.json compactly and recompute all manifest entry hashes/lengths
    campaign_bytes = json.dumps(campaign, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    entries = {
        "campaign.json": {
            "length": len(campaign_bytes),
            "sha256": hashlib.sha256(campaign_bytes).hexdigest(),
        }
    }
    for name, raw in other_entries.items():
        entries[name] = {
            "length": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
        }

    manifest["game"] = "exvius.offline"
    manifest["format"] = "exvius-save-1"
    manifest["exported_at"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    manifest["entries"] = entries

    manifest_bytes = json.dumps(manifest, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    out_path = Path(args.out_zip).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", manifest_bytes)
        zf.writestr("campaign.json", campaign_bytes)
        for name, raw in other_entries.items():
            zf.writestr(name, raw)

    print(f"\nSaved custom save archive: {out_path}")
    print(f"  Profile Name : {manifest.get('profile_name')}")
    print(f"  Gil          : {currencies.get('gil'):,}")
    print(f"  Lapis (free) : {currencies.get('lapis_free'):,}")
    print(f"  Roster total : {len(campaign.get('roster', []))}")
    print(f"  SHA-256      : {entries['campaign.json']['sha256']}")

    if args.push is not None:
        target = Path(args.push).resolve() if args.push else out_path
        push_save(target)


if __name__ == "__main__":
    main()
