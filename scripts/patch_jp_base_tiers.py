#!/usr/bin/env python3
"""Remap unmapped JP base-tier IDs (iUIxB65H) in F_ABILITY_MST.

Standalone replacement for the JP base-tier portion of patch_ability_awakenings.py
now that upstream v0.2.10 (r53) ships its own Daisy Cover - Physical awakening fix.
Also stages the base explain/text tables from the upstream pack so patch_boost_skills.py
can layer directly on top without reintroducing any Daisy overrides.

Usage:
  python3 scripts/patch_jp_base_tiers.py \\
    --upstream-zip .build/exvius-content-r53.zip \\
    --ver252-zip .build/exvius-content-r49.zip \\
    --out .build/r12_stage1
"""
import argparse
import json
import zipfile
from pathlib import Path


def read_from_zips(zips: list[zipfile.ZipFile], rel: str) -> bytes:
    for zf in zips:
        if rel in zf.namelist():
            return zf.read(rel)
    raise FileNotFoundError(f"{rel} not found in provided zip archives")


def main() -> None:
    ap = argparse.ArgumentParser(description="Remap unmapped JP iUIxB65H base-tier IDs in F_ABILITY_MST.")
    ap.add_argument("--upstream-zip", type=Path, required=True, help="Newest upstream content-r*.zip")
    ap.add_argument(
        "--ver252-zip",
        type=Path,
        help="Fallback upstream content-r*.zip providing Ver252_eSB5Ry3E.dat / F_TEXT_ABILITY_NAME.ndjson if absent from --upstream-zip",
    )
    ap.add_argument("--out", type=Path, required=True, help="Staging output directory")
    args = ap.parse_args()

    zips = [zipfile.ZipFile(args.upstream_zip)]
    if args.ver252_zip:
        zips.append(zipfile.ZipFile(args.ver252_zip))

    # 1. Remap unmapped JP base-tier IDs (iUIxB65H) in F_ABILITY_MST
    ab_raw = read_from_zips(zips, "static/mst_decoded/F_ABILITY_MST.ndjson")
    ab_lines = [json.loads(l) for l in ab_raw.splitlines() if l.strip()]
    ab_by_id = {r["Ga5V42LZ"]: r for r in ab_lines}
    idx_to_id: dict[str, str] = {}
    for r in ab_lines:
        idx_to_id.setdefault(str(r.get("Z0EN6jSh", "")), r["Ga5V42LZ"])

    remapped = 0
    for r in ab_lines:
        b = str(r.get("iUIxB65H") or "0")
        if b not in ("", "0") and b not in ab_by_id:
            cand = idx_to_id.get(b)
            if cand:
                r["iUIxB65H"] = cand
                remapped += 1

    ab_ndjson = ("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ab_lines) + "\n").encode(
        "utf-8"
    )

    # 2. Write staged tables for patch_boost_skills.py
    for sub in ("static/mst_decoded", "static/text_decoded", "native/mst", "native/localized_texts/en"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)

    (args.out / "static/mst_decoded/F_ABILITY_MST.ndjson").write_bytes(ab_ndjson)
    (args.out / "native/mst/Ver669_TK61DudV.dat").write_bytes(ab_ndjson)

    passthrough = [
        ("static/mst_decoded/F_ABILITY_EXPLAIN_MST.ndjson", "native/mst/Ver404_7FGj2bCh.dat"),
        ("static/text_decoded/F_TEXT_ABILITY_NAME.ndjson", None),
        ("static/text_decoded/F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson", None),
        ("native/localized_texts/en/Ver252_eSB5Ry3E.dat", None),
        ("native/localized_texts/en/Ver269_8GJBzdQV.dat", None),
        ("native/localized_texts/en/mst_text.bin", None),
    ]
    for primary, mirror in passthrough:
        data = read_from_zips(zips, primary)
        (args.out / primary).write_bytes(data)
        if mirror:
            (args.out / mirror).write_bytes(data)

    print(f"Staged JP base-tier remaps ({remapped} abilities remapped, no Daisy overrides) -> {args.out}")


if __name__ == "__main__":
    main()
