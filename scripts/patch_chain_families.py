#!/usr/bin/env python3
"""Add missing chain-family badges to F_CHAIN_FAMILY_DETAIL_MST (Ver298_wBnzcySj.dat)
across all unbadged player chaining abilities in exvius-offline-beta (r45).

Matches each unbadged ability's hit-frame gap pattern (a9DvZ70c) against unambiguous
canonical chain-family signatures learned from the existing 7,869 badged entries
(>= 90% dominance, >= 10 examples), including 24-hit triple AMoE and 27-hit triple BS.

Usage:
  python3 scripts/patch_chain_families.py \\
    --merged /Users/ebrown/exvius/data/beta/merged_r45 \\
    --r44-zip /Users/ebrown/exvius/data/beta/dl/r44/exvius-content-r44.zip \\
    --out mods/custom-r3
"""
import argparse
import collections
import json
import zipfile
from pathlib import Path


def frame_sig(s: str | None) -> tuple[int, ...] | None:
    if not s:
        return None
    best = None
    for part in str(s).split("@"):
        hits = [int(h.split(":")[0]) for h in part.split("-") if ":" in h]
        if len(hits) >= 3:
            gaps = tuple(hits[i + 1] - hits[i] for i in range(len(hits) - 1))
            if best is None or len(gaps) > len(best):
                best = gaps
    return best


def main() -> None:
    ap = argparse.ArgumentParser(description="Auto-badge unbadged chain-family moves for Exvius Custom.")
    ap.add_argument("--merged", type=Path, required=True, help="Decoded merged_r45 directory")
    ap.add_argument("--r44-zip", type=Path, required=True, help="Upstream exvius-content-r44.zip (base Ver298_wBnzcySj.dat)")
    ap.add_argument("--out", type=Path, required=True, help="Staging output directory (e.g. mods/custom-r3)")
    args = ap.parse_args()

    # Load abilities and existing chain-family rows
    ab_by_id = {
        r["Ga5V42LZ"]: r
        for r in (json.loads(l) for l in open(args.merged / "mst_decoded/F_ABILITY_MST.ndjson") if l.strip())
    }
    zf44 = zipfile.ZipFile(args.r44_zip)
    cf_rows = [json.loads(l) for l in zf44.read("native/mst/Ver298_wBnzcySj.dat").splitlines() if l.strip()]
    existing_ab = {r["ULAYukCb"] for r in cf_rows}

    # Learn unambiguous frame-gap signatures (>= 90% dominance and >= 10 examples)
    sig_fams: dict[tuple[int, ...], collections.Counter] = collections.defaultdict(collections.Counter)
    for r in cf_rows:
        aid = r["ULAYukCb"]
        if aid in ab_by_id:
            sig = frame_sig(ab_by_id[aid].get("a9DvZ70c"))
            if sig:
                sig_fams[sig][r["wNqUFdyn"]] += 1

    clean_sig: dict[tuple[int, ...], str] = {}
    for sig, ctr in sig_fams.items():
        fid, cnt = ctr.most_common(1)[0]
        tot = sum(ctr.values())
        if cnt >= 10 and (cnt / tot) >= 0.90:
            clean_sig[sig] = fid

    # Collect player-owned / player-usable ability IDs (skip monster-only skills)
    player_abs: set[str] = set()
    for l in open(args.merged / "mst_decoded/F_UNIT_SERIES_LV_ACQUIRE_MST.ndjson"):
        if not l.strip():
            continue
        for a in str(json.loads(l).get("1Zsh27mS") or "").split(","):
            if a:
                player_abs.add(a)
    for l in open(args.merged / "mst_decoded/F_SUBLIMATION_RECIPE_MST.ndjson"):
        if not l.strip():
            continue
        r = json.loads(l)
        player_abs.add(str(r["hxu12ZFS"]))
        player_abs.add(str(r["Q1n9iYgz"]))
    for fn in ("F_EQUIP_ITEM_MST.ndjson", "F_MATERIA_MST.ndjson"):
        for l in open(args.merged / "mst_decoded" / fn):
            if not l.strip():
                continue
            for a in str(json.loads(l).get("t42Xb3jV") or "").split(","):
                if a:
                    player_abs.add(a)
    # Include unlocked / combo / cooldown child abilities (2 hops) from player_abs
    for _ in range(2):
        extra = set()
        for aid in player_abs:
            r = ab_by_id.get(aid)
            if not r:
                continue
            for tok in str(r.get("Ha9G5sCS") or "").replace("@", ",").replace("&", ",").split(","):
                if tok in ab_by_id and tok not in player_abs:
                    extra.add(tok)
        player_abs |= extra

    # Badge every unbadged player ability whose frame signature matches a clean chain family
    added_counts = collections.Counter()
    added_rows = []
    for aid in sorted(player_abs):
        if aid in existing_ab or aid not in ab_by_id:
            continue
        r = ab_by_id[aid]
        sig = frame_sig(r.get("a9DvZ70c"))
        if sig in clean_sig:
            fid = clean_sig[sig]
            added_rows.append({"wNqUFdyn": fid, "ULAYukCb": aid, "5H4tCuqh": ""})
            added_counts[fid] += 1

    all_rows = cf_rows + added_rows
    dat_bytes = ("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in all_rows) + "\n").encode(
        "utf-8"
    )

    (args.out / "static/mst_decoded").mkdir(parents=True, exist_ok=True)
    (args.out / "native/mst").mkdir(parents=True, exist_ok=True)
    (args.out / "static/mst_decoded/F_CHAIN_FAMILY_DETAIL_MST.ndjson").write_bytes(dat_bytes)
    (args.out / "native/mst/Ver298_wBnzcySj.dat").write_bytes(dat_bytes)

    print(f"F_CHAIN_FAMILY_DETAIL_MST: {len(cf_rows)} existing + {len(added_rows)} newly badged = {len(all_rows)} total")
    for fid, cnt in added_counts.most_common():
        print(f"  fam {fid:>2}: +{cnt}")


if __name__ == "__main__":
    main()
