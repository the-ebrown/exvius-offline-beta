#!/usr/bin/env python3
"""
Edit an Exvius Offline / Exvius Custom exported save (.zip) and re-compute manifest SHA-256 hashes.

Examples:
  # Create/update save/exvius-custom-save.zip with 700M Gil and 750k Lapis:
  python3 scripts/edit_save.py \
      --in save/exvius-beta-test-save.zip \
      --out save/exvius-custom-save.zip \
      --gil 700000000 \
      --lapis 750000 \
      --profile-name "Exvius Custom"

  # Push a save zip straight to a connected Android device's Download/Exvius Saves/ folder:
  python3 scripts/edit_save.py --push save/exvius-custom-save.zip
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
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


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect, edit, and push Exvius Custom save .zip archives.")
    parser.add_argument("--in", dest="in_zip", default="save/exvius-beta-test-save.zip", help="Input save .zip")
    parser.add_argument("--out", dest="out_zip", default="save/exvius-custom-save.zip", help="Output save .zip")
    parser.add_argument("--gil", type=parse_int, help="New Gil balance (0 .. 1,000,000,000)")
    parser.add_argument("--lapis", type=parse_int, help="New free Lapis balance (0 .. 999,999,999)")
    parser.add_argument("--player-name", help="Update in-game player handle_name (e.g. Rain)")
    parser.add_argument("--profile-name", help="Save slot label shown in Save Management")
    parser.add_argument("--show", action="store_true", help="Print current save summary without writing")
    parser.add_argument("--push", metavar="SAVE_ZIP", nargs="?", const="", help="Push output (or given) save .zip to tablet via adb")
    args = parser.parse_args()

    # If user only passed `--push <file>` with no edits, just push that file
    if args.push and args.gil is None and args.lapis is None and not args.player_name and not args.profile_name and not args.show:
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
        print(f"Save: {in_path}")
        print(f"  Profile Name : {manifest.get('profile_name')}")
        print(f"  Player Name  : {campaign.get('identity', {}).get('handle_name')}")
        print(f"  Rank         : {campaign.get('rank', {}).get('level')}")
        print(f"  Gil          : {campaign.get('currencies', {}).get('gil'):,}")
        print(f"  Lapis (free) : {campaign.get('currencies', {}).get('lapis_free'):,}")
        print(f"  Lapis (paid) : {campaign.get('currencies', {}).get('lapis_paid'):,}")
        print(f"  Units owned  : {len(campaign.get('roster', []))}")
        return

    currencies = campaign.setdefault("currencies", {})
    if args.gil is not None:
        if not (0 <= args.gil <= 1_000_000_000):
            sys.exit("Error: --gil must be between 0 and 1,000,000,000.")
        currencies["gil"] = args.gil

    if args.lapis is not None:
        if not (0 <= args.lapis <= 999_999_999):
            sys.exit("Error: --lapis must be between 0 and 999,999,999.")
        currencies["lapis_free"] = args.lapis
        currencies["lapis_paid"] = 0

    if args.player_name:
        campaign.setdefault("identity", {})["handle_name"] = args.player_name

    if args.profile_name:
        manifest["profile_name"] = args.profile_name
        manifest["source_slot"] = args.profile_name

    # Serialize campaign.json compactly and recompute all manifest entry hashes/lengths
    campaign_bytes = json.dumps(campaign, ensure_ascii=False, separators=(",", ":")).encode("utf-8")

    entries = {}
    entries["campaign.json"] = {
        "length": len(campaign_bytes),
        "sha256": hashlib.sha256(campaign_bytes).hexdigest(),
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

    print(f"Saved custom save archive: {out_path}")
    print(f"  Profile Name : {manifest.get('profile_name')}")
    print(f"  Gil          : {currencies.get('gil'):,}")
    print(f"  Lapis (free) : {currencies.get('lapis_free'):,}")
    print(f"  SHA-256      : {entries['campaign.json']['sha256']}")

    if args.push is not None:
        target = Path(args.push).resolve() if args.push else out_path
        push_save(target)


if __name__ == "__main__":
    main()
