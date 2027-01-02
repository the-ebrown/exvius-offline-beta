#!/usr/bin/env python3
"""Web pages (reward lists, Notices, rates) have their v0.2.13 text size again. A change in libgame.so.

Since v0.2.14 their text is at least 3.5% of the page's width, about 1.6 times as large on a tablet, and may break
anywhere, so narrow columns split numbers ("500,00" and "0"). Now it is the normal size, and only words that are too
long for a line of their own are split. The new text is as long as the old, filled up with spaces.

Called by scripts/build_release.py. Standalone, on a fresh decode:
  python3 scripts/patch_native_page_text.py path/to/libgame.so [--check]
"""
import argparse
import sys
from pathlib import Path

OLD = b"<style>html{font-size:max(100%,3.5vmin)}*{box-sizing:border-box}body{margin:0;overflow-wrap:anywhere}"
NEW = b"<style>html{font-size:100%}*{box-sizing:border-box}body{margin:0;overflow-wrap:break-word}".ljust(len(OLD))


def apply(lib: Path, check_only: bool = False) -> None:
    data = lib.read_bytes()
    if data.count(OLD) != 1:
        sys.exit(f"Page text patch: the pages' style was found {data.count(OLD)} times. Either this library is already "
                 "patched (use a fresh decode) or upstream changed it; check the text size of a rewards page.")
    if not check_only:
        lib.write_bytes(data.replace(OLD, NEW))
    print(f"  {'Would patch' if check_only else 'Patched'} {lib.name}: normal text size on web pages")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("lib", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    apply(args.lib, args.check)
