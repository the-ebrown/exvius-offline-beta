#!/usr/bin/env python3
"""Add missing Event Point Rewards banner rows (w2A76noc=10, wave_reward.php)
to F_BANNER_MST (Ver595_oB0YVw67.dat + oB0YVw67.i + F_BANNER_MST.ndjson) for
all 15 Season 5 Series Events (464001-478001) in exvius-offline-beta.

Usage:
  python3 scripts/patch_event_banners.py \\
    --base-dat /Users/ebrown/exvius/data/beta/r40/native/mst/Ver595_oB0YVw67.dat \\
    --base-idx /Users/ebrown/exvius/data/beta/r40/native/mst/oB0YVw67.i \\
    --merged /Users/ebrown/exvius/data/beta/merged_r45 \\
    --out mods/custom-r5
"""
import argparse
import collections
import json
import struct
from pathlib import Path


def build_banner_index(dat_bytes: bytes, ver: int = 595) -> bytes:
    """Build FFBE .i binary index for F_BANNER_MST (oB0YVw67.i)."""
    primary = []
    groups: dict[int, list[int]] = collections.defaultdict(list)
    pos = 0
    for raw_line in dat_bytes.splitlines(keepends=True):
        line_no_nl = raw_line.rstrip(b"\r\n")
        if line_no_nl:
            row = json.loads(line_no_nl)
            rid = int(row["fSxqkF10"])
            primary.append((rid, pos, len(line_no_nl)))
            if row.get("T4o9heqC"):
                groups[int(row["w2A76noc"])].append(rid)
        pos += len(raw_line)

    primary.sort(key=lambda x: x[0])

    out = bytearray()
    out += struct.pack("<IIH", 0xFFBE0000, ver, len(primary))
    for rid, off, ln in primary:
        out += struct.pack("<III", rid, off, ln)
    out += struct.pack("<H", len(groups))
    for k1 in sorted(groups.keys()):
        rids = groups[k1]
        out += struct.pack("<IH", k1, len(rids))
        out += struct.pack(f"<{len(rids)}I", *rids)
    out += struct.pack("<I", 0x0000FFBE)
    return bytes(out)


def main() -> None:
    ap = argparse.ArgumentParser(description="Patch missing Season 5 Event Point Rewards banners.")
    ap.add_argument("--base-dat", type=Path, required=True, help="Upstream r40 native/mst/Ver595_oB0YVw67.dat")
    ap.add_argument("--base-idx", type=Path, required=True, help="Upstream r40 native/mst/oB0YVw67.i")
    ap.add_argument("--merged", type=Path, required=True, help="Decoded merged_r45 directory")
    ap.add_argument("--out", type=Path, required=True, help="Staging output directory (e.g. mods/custom-r5)")
    args = ap.parse_args()

    base_dat = args.base_dat.read_bytes()
    base_idx = args.base_idx.read_bytes()

    # Self-check: our index builder must reproduce upstream oB0YVw67.i byte-for-byte
    rebuilt_base = build_banner_index(base_dat, ver=595)
    assert rebuilt_base == base_idx, (
        f"Base index mismatch: rebuilt {len(rebuilt_base)} bytes vs upstream {len(base_idx)} bytes"
    )

    dat_rows = [json.loads(l) for l in base_dat.splitlines() if l.strip()]
    ndj_path = args.merged / "mst_decoded/F_BANNER_MST.ndjson"
    ndj_bytes = ndj_path.read_bytes()
    ndj_rows = [json.loads(l) for l in ndj_bytes.splitlines() if l.strip()]

    existing_ids = {int(r["fSxqkF10"]) for r in dat_rows} | {int(r["fSxqkF10"]) for r in ndj_rows}
    existing_wave_keys = {
        r["G4L0YIB2"]
        for r in dat_rows
        if r.get("w2A76noc") == "10" and "wave_reward.php" in r.get("1X65WPLU", "")
    }

    # Valid dungeon IDs
    valid_dungeons = {
        str(json.loads(l)["U9iHsau3"])
        for l in (args.merged / "mst_decoded/F_DUNGEON_MST.ndjson").read_text().splitlines()
        if l.strip()
    }

    # Event IDs that have reward tiers in F_SEASON_EVENT_REWARD_MST
    rew_counts: collections.Counter[str] = collections.Counter()
    for l in (args.merged / "mst_decoded/F_SEASON_EVENT_REWARD_MST.ndjson").read_text().splitlines():
        if l.strip():
            rew_counts[str(json.loads(l)["pvS5A4kE"])] += 1

    # Map dungeon_id -> event_id via F_SEASON_EVENT_GROUP_MST (6uIYE15X = stage_id = dungeon_id + 2 digits)
    dng_to_ev: dict[str, set[str]] = collections.defaultdict(set)
    for l in (args.merged / "mst_decoded/F_SEASON_EVENT_GROUP_MST.ndjson").read_text().splitlines():
        if not l.strip():
            continue
        r = json.loads(l)
        ev = str(r["pvS5A4kE"])
        stage = str(r.get("6uIYE15X") or "")
        if len(stage) >= 7 and stage.isdigit():
            did = stage[:-2]
            if did in valid_dungeons and rew_counts[ev] > 0:
                dng_to_ev[did].add(ev)

    # Dungeon English names for logging
    dng_names: dict[str, str] = {}
    for l in (args.merged / "text_decoded/F_TEXT_DUNGEON_NAME.ndjson").read_text().splitlines():
        if l.strip():
            vals = list(json.loads(l).values())
            if len(vals) >= 2:
                dng_names[vals[0]] = vals[1][0] if isinstance(vals[1], list) else str(vals[1])

    next_id = 9000301
    new_rows = []
    for did in sorted(dng_to_ev.keys(), key=int):
        key = f"MST_DUNGEONS_NAME_{did}"
        if key in existing_wave_keys:
            continue
        evs = sorted(dng_to_ev[did])
        assert len(evs) == 1, f"Ambiguous EventId for dungeon {did}: {evs}"
        ev = evs[0]
        while next_id in existing_ids:
            next_id += 1
        existing_ids.add(next_id)
        row = {
            "fSxqkF10": str(next_id),
            "w2A76noc": "10",
            "G4L0YIB2": key,
            "T4o9heqC": "1,2,3,101,102,103",
            "Z0EN6jSh": "61100",
            "6Dgaqir0": "",
            "1X65WPLU": f"https://lapis-prod.gumi.sg/lapisProd/app/php/web/statics/wave_reward.php?EventId={ev}",
            "xHZj7Va5": "",
            "2odVXyT8": "0",
            "rUP3Gix0": "1",
        }
        new_rows.append(row)
        print(f"  + {next_id}: {did} -> EventId={ev} ({rew_counts[ev]} tiers) | {dng_names.get(key, '?')}")
        next_id += 1

    assert len(new_rows) == 15, f"Expected 15 missing Season 5 banners, found {len(new_rows)}"

    # Append compact JSON lines (matching upstream formatting)
    extra_lines = b"".join(
        (json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        for r in new_rows
    )

    new_dat = base_dat if base_dat.endswith(b"\n") else base_dat + b"\n"
    new_dat += extra_lines
    new_idx = build_banner_index(new_dat, ver=595)

    new_ndj = ndj_bytes if ndj_bytes.endswith(b"\n") else ndj_bytes + b"\n"
    new_ndj += extra_lines

    mst_out = args.out / "native/mst"
    dec_out = args.out / "static/mst_decoded"
    mst_out.mkdir(parents=True, exist_ok=True)
    dec_out.mkdir(parents=True, exist_ok=True)

    (mst_out / "Ver595_oB0YVw67.dat").write_bytes(new_dat)
    (mst_out / "oB0YVw67.i").write_bytes(new_idx)
    (dec_out / "F_BANNER_MST.ndjson").write_bytes(new_ndj)

    print(
        f"Wrote {len(dat_rows) + len(new_rows)} rows to {mst_out / 'Ver595_oB0YVw67.dat'} "
        f"({len(new_dat)} bytes) and {mst_out / 'oB0YVw67.i'} ({len(new_idx)} bytes)"
    )
    print(f"Wrote {len(ndj_rows) + len(new_rows)} rows to {dec_out / 'F_BANNER_MST.ndjson'} ({len(new_ndj)} bytes)")


if __name__ == "__main__":
    main()
