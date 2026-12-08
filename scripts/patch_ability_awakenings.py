#!/usr/bin/env python3
"""Reproducible patcher for Exvius Custom ability awakening fixes (custom-r1 + custom-r2):

1. Fixes A Shield to Protect Friends Daisy's Cover - Physical awakening chain:
   - Clones shipped Cover - Physical III (709020) & V (709021) to Daisy-owned IDs
     1800018172 & 1800018173 with base tier iUIxB65H = 1800018171.
   - Adds matching F_ABILITY_EXPLAIN_MST rows (required by the unit screen to avoid null-deref crash).
   - Updates Daisy's 4 Sorcery multicast/stance exclude lists (1800020028/29, 1800020075/76).
   - Repoints F_SUBLIMATION_RECIPE_MST recipes 810202025 & 810202026 to 1800018171 -> 1800018172 -> 1800018173
     and rebuilds the binary M9K0SJgR.i index.
   - Adds English names & short descriptions to F_TEXT_ABILITY_NAME, F_TEXT_ABILITY_EXPLAIN_SHORT,
     Ver252_eSB5Ry3E.dat, Ver269_8GJBzdQV.dat, and patches EXVTXT01 mst_text.bin.
2. Remaps unmapped JP base-tier IDs (iUIxB65H) in F_ABILITY_MST (e.g. Rain & Lasswell's
   Undermine - Crimson and Azure sub-abilities 1800030151/53/55/57 -> 1800030149).

Usage:
  python3 scripts/patch_ability_awakenings.py \\
    --merged /path/to/merged_r45 \\
    --r44-zip /path/to/exvius-content-r44.zip \\
    --r45-zip /path/to/exvius-content-r45.zip \\
    --out mods/custom-r1
"""
import argparse
import collections
import json
import struct
import zipfile
from pathlib import Path


def fnv1a64(bs: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in bs:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def build_sublimation_index(dat_bytes: bytes, ver: int = 276) -> bytes:
    """Build FFBE .i binary index for F_SUBLIMATION_RECIPE_MST (M9K0SJgR.i)."""
    primary = []
    groups = collections.defaultdict(list)
    pos = 0
    for raw_line in dat_bytes.splitlines(keepends=True):
        line_no_nl = raw_line.rstrip(b"\r\n")
        if line_no_nl:
            row = json.loads(line_no_nl)
            rid = int(row["SJ56uhz2"])
            k1 = int(row["j1z0Nxo9"])
            k2 = int(row["hxu12ZFS"])
            primary.append((rid, pos, len(line_no_nl)))
            groups[(k1, k2)].append(rid)
        pos += len(raw_line)

    out = bytearray()
    out += struct.pack("<IIH", 0xFFBE0000, ver, len(primary))
    for rid, off, ln in primary:
        out += struct.pack("<III", rid, off, ln)
    out += struct.pack("<H", len(groups))
    for k1, k2 in sorted(groups.keys()):
        rids = groups[(k1, k2)]
        out += struct.pack("<IIH", k1, k2, len(rids))
        out += struct.pack(f"<{len(rids)}I", *rids)
    return bytes(out)


def patch_mst_text_bin(
    mt_bytes: bytes, new_entries: list[tuple[int, str, str]], file_sizes: dict[int, int]
) -> bytes:
    """Append new (file_idx, key, val) entries (FNV-1a open addressing) and update file sizes in EXVTXT01."""
    assert mt_bytes[:8] == b"EXVTXT01"
    (
        ver,
        total_sz,
        nfiles,
        nkeys,
        nbuckets,
        files_off,
        entries_off,
        buckets_off,
        strings_off,
        strings_sz,
    ) = struct.unpack_from("<QQIIQQQQQQ", mt_bytes, 8)
    assert files_off == 80
    assert entries_off == files_off + nfiles * 64
    assert buckets_off == entries_off + nkeys * 32
    assert strings_off == buckets_off + nbuckets * 4
    assert strings_off + strings_sz == total_sz

    files_buf = bytearray(mt_bytes[files_off:entries_off])
    for fidx, new_sz in file_sizes.items():
        struct.pack_into("<Q", files_buf, fidx * 64 + 56, new_sz)

    entries_buf = bytearray(mt_bytes[entries_off:buckets_off])
    buckets = list(struct.unpack_from(f"<{nbuckets}I", mt_bytes, buckets_off))
    strings_buf = bytearray(mt_bytes[strings_off:])

    mask = nbuckets - 1
    next_idx = nkeys
    for fidx, key_str, val_str in new_entries:
        kb = key_str.encode("utf-8")
        vb = val_str.encode("utf-8")
        h = fnv1a64(kb)
        bidx = h & mask

        k_off = len(strings_buf)
        strings_buf += kb + b"\x00"
        v_off = len(strings_buf)
        strings_buf += vb + b"\x00"

        while buckets[bidx] != 0xFFFFFFFF:
            bidx = (bidx + 1) & mask
        entries_buf += struct.pack("<QIIIIII", h, k_off, len(kb), v_off, len(vb), fidx, 0)
        buckets[bidx] = next_idx
        next_idx += 1

    new_nkeys = next_idx
    new_entries_off = files_off + nfiles * 64
    new_buckets_off = new_entries_off + new_nkeys * 32
    new_strings_off = new_buckets_off + nbuckets * 4
    new_strings_sz = len(strings_buf)
    new_total_sz = new_strings_off + new_strings_sz

    header = b"EXVTXT01" + struct.pack(
        "<QQIIQQQQQQ",
        ver,
        new_total_sz,
        nfiles,
        new_nkeys,
        nbuckets,
        files_off,
        new_entries_off,
        new_buckets_off,
        new_strings_off,
        new_strings_sz,
    )
    buckets_buf = struct.pack(f"<{nbuckets}I", *buckets)
    result = header + bytes(files_buf) + bytes(entries_buf) + buckets_buf + bytes(strings_buf)
    assert len(result) == new_total_sz
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Build Exvius Custom ability awakening fix overlay pack.")
    ap.add_argument("--merged", type=Path, required=True, help="Decoded merged_r45 directory")
    ap.add_argument("--r44-zip", type=Path, required=True, help="Upstream exvius-content-r44.zip")
    ap.add_argument("--r45-zip", type=Path, required=True, help="Upstream exvius-content-r45.zip")
    ap.add_argument("--out", type=Path, required=True, help="Staging output directory (e.g. mods/custom-r1)")
    args = ap.parse_args()

    # 1. Patch F_ABILITY_MST
    ab_lines = [json.loads(l) for l in open(args.merged / "mst_decoded/F_ABILITY_MST.ndjson") if l.strip()]
    ab_by_id = {r["Ga5V42LZ"]: r for r in ab_lines}
    idx_to_id = {}
    for r in ab_lines:
        idx_to_id.setdefault(str(r.get("Z0EN6jSh", "")), r["Ga5V42LZ"])

    assert "1800018172" not in ab_by_id and "1800018173" not in ab_by_id
    daisy_c3 = dict(ab_by_id["709020"], Ga5V42LZ="1800018172", iUIxB65H="1800018171")
    daisy_c5 = dict(ab_by_id["709021"], Ga5V42LZ="1800018173", iUIxB65H="1800018171")
    ab_lines.extend([daisy_c3, daisy_c5])
    ab_by_id["1800018172"] = daisy_c3
    ab_by_id["1800018173"] = daisy_c5

    for aid in ("1800020028", "1800020029", "1800020075", "1800020076"):
        r = ab_by_id[aid]
        r["Ha9G5sCS"] = (
            r["Ha9G5sCS"]
            .replace("243392&709020&709021", "1800018171&1800018172&1800018173")
            .replace("1800018171&709020&709021", "1800018171&1800018172&1800018173")
        )

    remapped = 0
    for r in ab_lines:
        b = str(r.get("iUIxB65H") or "0")
        if b not in ("", "0") and b not in ab_by_id:
            cand = idx_to_id.get(b)
            if cand:
                r["iUIxB65H"] = cand
                remapped += 1

    # 2. Patch F_SUBLIMATION_RECIPE_MST
    rec_lines = [
        json.loads(l) for l in open(args.merged / "mst_decoded/F_SUBLIMATION_RECIPE_MST.ndjson") if l.strip()
    ]
    for r in rec_lines:
        if r["SJ56uhz2"] == "810202025":
            r["Q1n9iYgz"] = "1800018172"
        elif r["SJ56uhz2"] == "810202026":
            r["hxu12ZFS"] = "1800018172"
            r["Q1n9iYgz"] = "1800018173"

    # 3. Patch F_ABILITY_EXPLAIN_MST (starting from r44 Ver404_7FGj2bCh.dat)
    zf44 = zipfile.ZipFile(args.r44_zip)
    zf45 = zipfile.ZipFile(args.r45_zip)
    exp_dat = zf44.read("native/mst/Ver404_7FGj2bCh.dat")
    if not exp_dat.endswith(b"\n"):
        exp_dat += b"\n"
    explain_text = (
        "All allies: Boost ATK/DEF/MAG/SPR<br>"
        "All allies: Reduce damage taken<br>"
        "All allies: Reduce physical damage taken<br>"
        "Self: Chance to cover allies against physical damage"
    )
    for aid in ("1800018172", "1800018173"):
        exp_dat += (
            json.dumps({"Ga5V42LZ": aid, "T7aEx3Mj": explain_text}, ensure_ascii=False, separators=(",", ":")).encode(
                "utf-8"
            )
            + b"\n"
        )

    # 4. Patch ability text tables & mst_text.bin
    ab_name_rows = [json.loads(l) for l in open(args.merged / "text_decoded/F_TEXT_ABILITY_NAME.ndjson") if l.strip()]
    ab_short_rows = [
        json.loads(l) for l in open(args.merged / "text_decoded/F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson") if l.strip()
    ]
    name_map = {r["key"]: r["v"] for r in ab_name_rows}
    short_map = {r["key"]: r["v"] for r in ab_short_rows}
    new_names = [
        ("MST_ABILITY_NAME_1800018172", name_map["MST_ABILITY_NAME_709020"]),
        ("MST_ABILITY_NAME_1800018173", name_map["MST_ABILITY_NAME_709021"]),
    ]
    new_shorts = [
        ("MST_ABILITY_SHORTDESCRIPTION_1800018172", short_map["MST_ABILITY_SHORTDESCRIPTION_709020"]),
        ("MST_ABILITY_SHORTDESCRIPTION_1800018173", short_map["MST_ABILITY_SHORTDESCRIPTION_709021"]),
    ]
    for k, v in new_names:
        ab_name_rows.append({"key": k, "v": v})
    for k, v in new_shorts:
        ab_short_rows.append({"key": k, "v": v})

    ver252 = zf44.read("native/localized_texts/en/Ver252_eSB5Ry3E.dat")
    ver269 = zf45.read("native/localized_texts/en/Ver269_8GJBzdQV.dat")
    if not ver252.endswith(b"\n"):
        ver252 += b"\n"
    if not ver269.endswith(b"\n"):
        ver269 += b"\n"
    for k, v in new_names:
        ver252 += f"{k}^{'^'.join(v)}\n".encode("utf-8")
    for k, v in new_shorts:
        ver269 += f"{k}^{'^'.join(v)}\n".encode("utf-8")

    mt_patched = patch_mst_text_bin(
        zf45.read("native/localized_texts/en/mst_text.bin"),
        [
            (1, new_names[0][0], new_names[0][1][0]),
            (1, new_names[1][0], new_names[1][1][0]),
            (0, new_shorts[0][0], new_shorts[0][1][0]),
            (0, new_shorts[1][0], new_shorts[1][1][0]),
        ],
        {0: len(ver269), 1: len(ver252)},
    )

    # 5. Write overlay pack tree
    for sub in ("static/mst_decoded", "static/text_decoded", "native/mst", "native/localized_texts/en"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)

    ab_ndjson = ("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ab_lines) + "\n").encode(
        "utf-8"
    )
    rec_ndjson = (
        "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rec_lines) + "\n"
    ).encode("utf-8")
    name_ndjson = (
        "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ab_name_rows) + "\n"
    ).encode("utf-8")
    short_ndjson = (
        "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ab_short_rows) + "\n"
    ).encode("utf-8")

    (args.out / "static/mst_decoded/F_ABILITY_MST.ndjson").write_bytes(ab_ndjson)
    (args.out / "static/mst_decoded/F_SUBLIMATION_RECIPE_MST.ndjson").write_bytes(rec_ndjson)
    (args.out / "static/mst_decoded/F_ABILITY_EXPLAIN_MST.ndjson").write_bytes(exp_dat)
    (args.out / "static/text_decoded/F_TEXT_ABILITY_NAME.ndjson").write_bytes(name_ndjson)
    (args.out / "static/text_decoded/F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson").write_bytes(short_ndjson)

    (args.out / "native/mst/Ver669_TK61DudV.dat").write_bytes(ab_ndjson)
    (args.out / "native/mst/Ver276_M9K0SJgR.dat").write_bytes(rec_ndjson)
    (args.out / "native/mst/M9K0SJgR.i").write_bytes(build_sublimation_index(rec_ndjson, ver=276))
    (args.out / "native/mst/Ver404_7FGj2bCh.dat").write_bytes(exp_dat)

    (args.out / "native/localized_texts/en/Ver252_eSB5Ry3E.dat").write_bytes(ver252)
    (args.out / "native/localized_texts/en/Ver269_8GJBzdQV.dat").write_bytes(ver269)
    (args.out / "native/localized_texts/en/mst_text.bin").write_bytes(mt_patched)

    print(f"Built overlay pack in {args.out} (Daisy Cover III/V + explain + text + {remapped} JP iUIxB65H remaps)")


if __name__ == "__main__":
    main()
