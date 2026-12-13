#!/usr/bin/env python3
"""Re-apply Exvius Custom ability names/descriptions on top of the newest upstream text.

Run after merging any upstream pack that ships localized_texts: those files are whole-file
replacements, so they drop our entries (raw MST_ABILITY_NAME_<id> in game), and our older
overlays drop upstream's new text on fresh installs.

Usage:
  python3 scripts/rebase_custom_text.py \\
    --upstream-zip exvius-content-r48.zip \\
    --custom mods/custom-r7 \\
    --out mods/custom-r8
"""
import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_ability_awakenings import patch_mst_text_bin  # noqa: E402

# Daisy's cloned Cover abilities + the Boost Skill helper range
OURS = re.compile(r"_(180001817[23]|18990001\d\d)$")
EN = "native/localized_texts/en/"
# (mst_text.bin file index, text table, decoded table)
TABLES = [
    (0, "Ver269_8GJBzdQV.dat", "F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson"),
    (1, "Ver252_eSB5Ry3E.dat", "F_TEXT_ABILITY_NAME.ndjson"),
]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--upstream-zip", type=Path, required=True)
    ap.add_argument("--custom", type=Path, required=True, help="Newest custom staging dir with text")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    entries, sizes, outputs = [], {}, {}
    with zipfile.ZipFile(args.upstream_zip) as up:
        for fidx, dat, decoded in TABLES:
            lines = (args.custom / EN / dat).read_text(encoding="utf-8").split("\n")
            ours = [l for l in lines if "^" in l and OURS.search(l.split("^", 1)[0])]
            assert ours, f"No custom entries in {dat}"
            if EN + dat not in up.namelist():
                # Upstream did not ship this table, so the installed copy is still ours (with our lines).
                # Leave it as is; mst_text.bin only needs our entries and that file's size.
                for line in ours:
                    key, val = line.split("^")[:2]
                    entries.append((fidx, key, val))
                sizes[fidx] = (args.custom / EN / dat).stat().st_size
                continue
            base = up.read(EN + dat).rstrip(b"\n") + b"\n"
            for line in ours:
                key, val = line.split("^")[:2]
                assert f"\n{key}^".encode() not in base, f"Upstream already defines {key}"
                entries.append((fidx, key, val))
            outputs[EN + dat] = base + ("\n".join(ours) + "\n").encode("utf-8")
            sizes[fidx] = len(outputs[EN + dat])

            rows = up.read("static/text_decoded/" + decoded).rstrip(b"\n") + b"\n"
            for line in ours:
                key, val, alt = line.split("^")[:3]
                row = {"key": key, "v": [val, alt]}
                rows += (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
            outputs["static/text_decoded/" + decoded] = rows

        outputs[EN + "mst_text.bin"] = patch_mst_text_bin(up.read(EN + "mst_text.bin"), entries, sizes)

    for rel, data in outputs.items():
        (args.out / rel).parent.mkdir(parents=True, exist_ok=True)
        (args.out / rel).write_bytes(data)
    print(f"Re-applied {len(entries)} custom text entries -> {args.out}")


if __name__ == "__main__":
    main()
