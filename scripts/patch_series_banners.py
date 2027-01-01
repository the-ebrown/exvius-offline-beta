#!/usr/bin/env python3
"""Put the series boss banners of draw_series_banners.py in the game's archive of event banners (data only).

F_ICON_MST already names them. The game shows them only from an archive called spdungeon*, never as loose files.
  scripts/patch_series_banners.py --archive Ver26_spdungeon2.cpk --out mods/custom-rNN
Not spdungeon8 or 9: those have an index by number too, which cpk.add_files can't make.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cpk

BANNERS = Path(__file__).resolve().parent.parent / "branding/series-bosses"
PLACE = "native/en/sd/area"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--archive", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    old = args.archive.read_bytes()
    try:
        cpk.listing(old)
    except Exception:
        old = cpk.unscramble(old)
    pictures = {p.name: p.read_bytes() for p in sorted(BANNERS.glob("spd_*.png"))}
    if len(pictures) != 6:
        sys.exit(f"Expected six banners in {BANNERS}")
    new = cpk.add_files(old, {name: (raw, len(raw)) for name, raw in pictures.items()})
    before, after = cpk.listing(old), cpk.listing(new)
    for name, row in after.items():
        data = new[row["at"]:row["at"] + row["FileSize"]]
        was = before.get(name)
        if data != (pictures[name] if was is None else old[was["at"]:was["at"] + was["FileSize"]]):
            sys.exit(f"{name} came out wrong")
    if len(after) != len(before) + len(pictures):
        sys.exit("A picture is missing from the new archive")
    out = args.out / PLACE / args.archive.name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(new)
    print(f"  {len(pictures)} series boss banners in {out}")


if __name__ == "__main__":
    main()
