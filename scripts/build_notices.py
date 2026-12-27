#!/usr/bin/env python3
"""Put our house rules posts in the game's Notices screen, without an app rebuild.

The game reads assets/rules/content/changelog.json from Elvlin's game-assets.apk; files in our custom-rules.apk
overlay replace it. This writes that overlay with Elvlin's posts plus ours (house_rules/*.html), and the custom friends.

  python3 scripts/build_notices.py --overlay mods/custom-r15 --game-assets game-assets.apk --out mods/custom-r20

  --overlay      data folder or pack with our newest custom-rules.apk (keeps the custom friends)
  --game-assets  Elvlin's newest game-assets.apk, or his data packs, oldest first (the newest copy is used). Without
                 it, or if no pack has one, Elvlin's posts and friends come from --overlay.

Each post starts with a comment holding its id, title, tag, tab, date (UTC) and switch_index; ids and switch indexes must
never be reused, since saves remember which posts were read. Events, Summons and Campaigns need an app built with
scripts/patch_native_notice_tabs.py (older apps show those posts in Important). The overview must list every other post
with its tab.
"""
import argparse
import html
import io
import json
import re
import zipfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
POSTS = ROOT / "house_rules"
NOTICES, FRIENDS = "assets/rules/content/changelog.json", "assets/rules/friends.json"
OVERLAY, ASSETS = "static/client/custom-rules.apk", "static/client/game-assets.apk"
# Names the patched app understands: 9 letters, the last one is the number patch_native_notice_tabs.py expects
TABS = {"Events": "events--5", "Summons": "summons-2", "Campaigns": "campaign3", "Important": "important"}
OVERVIEW = "909501"
OUR_IDS = range(909501, 909600)
OUR_FRIENDS = range(900000201, 900000300)


class Balance(HTMLParser):
    """Stops on unclosed or crossed tags, which would break the page for everything after them."""
    def __init__(self, name):
        super().__init__()
        self.name, self.open = name, []

    def handle_starttag(self, tag, attrs):
        if tag not in ("br", "img"):
            self.open.append(tag)

    def handle_endtag(self, tag):
        if not self.open or self.open.pop() != tag:
            raise SystemExit(f"{self.name}: unexpected </{tag}> at line {self.getpos()[0]}")


def read_posts() -> list:
    style = "<style>" + (POSTS / "style.css").read_text(encoding="utf-8").replace("\n", "") + "</style>"
    posts = []
    for path in sorted(POSTS.glob("*.html")):
        head, body = re.fullmatch(r"<!-- (\{.*?\}) -->\n(.*)", path.read_text(encoding="utf-8"), re.S).groups()
        check = Balance(path.name)
        check.feed(body)
        if check.open:
            raise SystemExit(f"{path.name}: not closed: {check.open}")
        post = json.loads(head)
        if int(post["id"]) not in OUR_IDS:
            raise SystemExit(f"{path.name}: id must be in {OUR_IDS}")
        posts.append({"id": post["id"], "tag": post["tag"], "channel": "important", "tab": TABS[post["tab"]],
                      "title": post["title"], "date": post["date"], "short_date": post["date"][:10],
                      "year": post["date"][:4], "switch_index": post["switch_index"],
                      "body_html": f'{style}<div class="hr">\n{body.strip()}\n</div>'})
    names = {name: tab for tab, name in TABS.items()}
    overview = next(p for p in posts if p["id"] == OVERVIEW)["body_html"]
    listed = re.findall(r'<tr><td><strong>(.*?)</strong>.*?<span class="tab \w+">(\w+)</span></td></tr>', overview)
    expected = [(html.escape(p["title"], quote=False), names[p["tab"]]) for p in posts if p["id"] != OVERVIEW]
    if sorted(listed) != sorted(expected):
        raise SystemExit(f"the overview must list each post and its tab; differs: {sorted(set(listed) ^ set(expected))}")
    for key in ("id", "switch_index"):
        if len({p[key] for p in posts}) != len(posts):
            raise SystemExit(f"two posts share the same {key}")
    return posts


def member(source: Path, name: str) -> bytes | None:
    if source.is_dir():
        return (source / name).read_bytes() if (source / name).is_file() else None
    with zipfile.ZipFile(source) as z:
        return z.read(name) if name in z.namelist() else None


def load(apk: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(apk)) as z:
        return {name: json.loads(z.read(name)) for name in (NOTICES, FRIENDS) if name in z.namelist()}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--overlay", type=Path, required=True)
    ap.add_argument("--game-assets", type=Path, nargs="*", default=[])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()

    raw = member(args.overlay, OVERLAY)
    if raw is None:
        raise SystemExit(f"{args.overlay} has no {OVERLAY}")
    ours = load(raw)
    base = ours
    for source in args.game_assets:
        apk = source.read_bytes() if source.suffix == ".apk" else member(source, ASSETS)
        if apk:
            base = load(apk)
    if NOTICES not in base:
        raise SystemExit("Elvlin's notices not found: pass --game-assets with his newest game-assets.apk")

    notices, posts = base[NOTICES], read_posts()
    theirs = [n for n in notices["important"] if int(n["id"]) not in OUR_IDS]
    entries = [n for n in notices["entries"] if int(n["id"]) not in OUR_IDS]
    others = theirs + entries
    for key in ("id", "switch_index"):
        if taken := {p[key] for p in posts} & {n[key] for n in others}:
            raise SystemExit(f"Elvlin now uses our {key} {sorted(taken)}")
    # All of ours go in "important", also those for other tabs: the game shows everything in "entries" in Change Log
    notices["important"], notices["entries"] = posts + theirs, entries
    friends = [f for f in base[FRIENDS]["friends"] if int(f["friend_id"]) not in OUR_FRIENDS]
    friends += [f for f in ours[FRIENDS]["friends"] if int(f["friend_id"]) in OUR_FRIENDS]

    out = args.out / OVERLAY
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, value in ((FRIENDS, {**base[FRIENDS], "friends": friends}), (NOTICES, notices)):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))  # fixed date: the same input gives the same file
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, json.dumps(value, ensure_ascii=False, indent=1))
    print(f"Wrote {out}: {len(posts)} posts of ours, {len(others)} of Elvlin's, {len(friends)} friends")


if __name__ == "__main__":
    main()
