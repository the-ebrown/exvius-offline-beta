#!/usr/bin/env python3
"""
Local Wi-Fi Web Save Editor for Exvius Custom (zero external dependencies).

Run on your MacBook:
  python3 scripts/save_server.py

Then open the printed http://<your-mac-ip>:8765 URL (or scan the terminal QR code)
in Chrome on your Android tablet:
  1. Export save in Exvius Custom -> Save management -> Export save
  2. Upload the .zip on the web page (or tap "Pull Latest from Tablet" if plugged in via USB)
  3. Tweak Gil/Lapis, refill Orbs/NRG, end/reset Clash seasons, pick presets, or add custom grants
  4. Tap Download Edited Save (or Push to Tablet) -> Import save in Exvius Custom

Automatically detects sibling ../exvius-team-lab/site/games/ffbe/ for FFBE Companion
theme fonts, backgrounds, and unit/item/equipment/VC icons (graceful fallback if absent).
"""

import argparse
import base64
import hashlib
import io
import json
import mimetypes
import re
import shutil
import socket
import subprocess
import sys
import urllib.parse
import zipfile
from collections import Counter
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESETS_DIR = ROOT / "mods" / "presets"
MST_CACHE_DIR = ROOT / ".build" / "cache" / "mst"
BACKUP_DIR = ROOT / "save" / "pulled"
COW_BANNERS_DIR = ROOT / "mods" / "cow_banners"
BRANDING_DIR = ROOT / "branding"
DEFAULT_TEAM_LAB_FFBE = ROOT.parent / "exvius-team-lab" / "site" / "games" / "ffbe"
REMOTE_SAVES_DIR = "/sdcard/Download/Exvius Saves"

# Reuse save preset logic from scripts/edit_save.py
sys.path.insert(0, str(Path(__file__).resolve().parent))
import clash_seasons  # noqa: E402
import edit_save  # noqa: E402

NAME_SOURCES = [
    ("F_TEXT_UNITS_NAME.ndjson", "MST_UNIT_NAME_", 10, "Unit"),
    ("F_TEXT_ITEM_NAME.ndjson", "MST_ITEM_NAME_", 20, "Item"),
    ("F_TEXT_ITEM_EQUIP_NAME.ndjson", "MST_EQUIP_ITEM_NAME_", 21, "Equip"),
    ("F_TEXT_MATERIA_NAME.ndjson", "MST_MATERIA_NAME_", 22, "Ability"),
    ("F_TEXT_VISION_CARD_NAME.ndjson", "MST_VISION_CARD_NAME_", 27, "VC"),
]

# Key crafting/awakening materials shown in the Save Stats bar: (label, ids, override_icon, quick_add_step)
KEY_ITEMS = [
    ("Pearls", (293000100, 872000053), "img/icon-transcension-pearl.webp", 10),
    ("Crowns", (235037700,), None, 10),
    ("Omniprisms", (900000001,), None, 5),
    ("Dark Matter", (235004100, 235018200), None, 1000),
    ("Xenostone", (1209001426,), None, 1000),
]

ORB_POOLS = ("clsm", "event", "equip_grow", "tfa")

MIME_OVERRIDES = {
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".css": "text/css; charset=utf-8",
}

TEAM_LAB_DIR: Path | None = None
ASSETS_DIR: Path | None = None
NAME_INDEX: list[dict] = []
NAME_LOOKUP: dict[tuple[int, str], str] = {}
ICON_LOOKUP: dict[tuple[int, str], str] = {}
UNIT_ICON_BY_NAME: dict[str, str] = {}
ITEM_ICON_BY_NAME: dict[tuple[int, str], str] = {}
ITEM_ICON_ANY_NAME: dict[str, str] = {}
VC_ICON_BY_NAME: dict[str, str] = {}
UNIT_ORIGIN_BY_NAME: dict[str, str] = {}
UNIT_MAX_RARITY: dict[str, str] = {}
UNIT_MAX_RARITY_BY_NAME: dict[str, str] = {}
STORY_UNIT_STEMS: set[str] = set()
STORY_UNIT_NAMES: set[str] = set()
UNIT_CAPS: dict[str, dict] = {}
ESPER_META: dict[str, dict] = {}
COW_BANNER_MAP: dict[str, str] = {}
NAME_META: dict = {"count": 0, "sources": 0, "updated": "", "has_assets": False}


# ---- Minimal pure-Python QR code generator (Byte mode, ECC Level L, Versions 1-4) ----

def _gf_init() -> tuple[list[int], list[int]]:
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


_GF_EXP, _GF_LOG = _gf_init()


def _rs_remainder(data: list[int], ec_len: int) -> list[int]:
    gen = [1]
    for i in range(ec_len):
        nxt = [0] * (len(gen) + 1)
        a = _GF_EXP[i]
        for j, g in enumerate(gen):
            nxt[j] ^= g
            nxt[j + 1] ^= _GF_EXP[_GF_LOG[g] + _GF_LOG[a]] if g else 0
        gen = nxt
    rem = list(data) + [0] * ec_len
    for i in range(len(data)):
        coef = rem[i]
        if coef:
            lc = _GF_LOG[coef]
            for j, g in enumerate(gen):
                if g:
                    rem[i + j] ^= _GF_EXP[_GF_LOG[g] + lc]
    return rem[len(data):]


def make_qr_ascii(text: str) -> str:
    """Render a compact Unicode half-block QR code (Versions 1-4, ECC-L) for short URLs."""
    raw = text.encode("utf-8")
    specs = [
        (1, 21, 19, 7, ()),
        (2, 25, 34, 10, (18,)),
        (3, 29, 55, 15, (22,)),
        (4, 33, 80, 20, (26,)),
    ]
    chosen = None
    for spec in specs:
        if len(raw) + 2 <= spec[2]:
            chosen = spec
            break
    if chosen is None:
        return ""
    ver, size, data_cap, ec_len, aligns = chosen

    bits = [0, 1, 0, 0]
    for i in range(7, -1, -1):
        bits.append((len(raw) >> i) & 1)
    for b in raw:
        for i in range(7, -1, -1):
            bits.append((b >> i) & 1)
    bits.extend([0] * min(4, data_cap * 8 - len(bits)))
    while len(bits) % 8:
        bits.append(0)
    codewords = [sum(bits[i + k] << (7 - k) for k in range(8)) for i in range(0, len(bits), 8)]
    pad = (0xEC, 0x11)
    while len(codewords) < data_cap:
        codewords.append(pad[len(codewords) % 2])
    full = codewords + _rs_remainder(codewords, ec_len)

    m = [[-1] * size for _ in range(size)]
    reserved = [[False] * size for _ in range(size)]

    def put(r: int, c: int, v: int) -> None:
        if 0 <= r < size and 0 <= c < size:
            m[r][c] = v
            reserved[r][c] = True

    def finder(r0: int, c0: int) -> None:
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if not (0 <= r < size and 0 <= c < size):
                    continue
                if 0 <= dr <= 6 and 0 <= dc <= 6:
                    v = 1 if (dr in (0, 6) or dc in (0, 6) or (2 <= dr <= 4 and 2 <= dc <= 4)) else 0
                else:
                    v = 0
                put(r, c, v)

    finder(0, 0)
    finder(0, size - 7)
    finder(size - 7, 0)
    for ar in aligns:
        for dr in range(-2, 3):
            for dc in range(-2, 3):
                v = 1 if (max(abs(dr), abs(dc)) in (0, 2)) else 0
                put(ar + dr, ar + dc, v)
    for i in range(8, size - 8):
        put(6, i, 1 - (i % 2))
        put(i, 6, 1 - (i % 2))
    put(size - 8, 8, 1)
    for i in range(9):
        if i != 6:
            reserved[8][i] = reserved[i][8] = True
    for i in range(8):
        reserved[8][size - 1 - i] = reserved[size - 1 - i][8] = True

    stream = [(b >> k) & 1 for b in full for k in range(7, -1, -1)]
    idx = 0
    col = size - 1
    up = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(size - 1, -1, -1) if up else range(size)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not reserved[r][c]:
                    bit = stream[idx] if idx < len(stream) else 0
                    idx += 1
                    m[r][c] = bit ^ (1 if (r + c) % 2 == 0 else 0)
        col -= 2
        up = not up

    fmt = 0x77C4
    fmt_bits = [(fmt >> i) & 1 for i in range(15)]
    coords_a = [(8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
                (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8)]
    coords_b = [(size - 1, 8), (size - 2, 8), (size - 3, 8), (size - 4, 8), (size - 5, 8), (size - 6, 8),
                (size - 7, 8), (8, size - 8), (8, size - 7), (8, size - 6), (8, size - 5), (8, size - 4),
                (8, size - 3), (8, size - 2), (8, size - 1)]
    for i, b in enumerate(fmt_bits):
        r1, c1 = coords_a[14 - i]
        r2, c2 = coords_b[14 - i]
        m[r1][c1] = b
        m[r2][c2] = b

    pad_q = 2
    grid = [[0] * (size + 2 * pad_q) for _ in range(pad_q)]
    for row in m:
        grid.append([0] * pad_q + row + [0] * pad_q)
    grid.extend([[0] * (size + 2 * pad_q) for _ in range(pad_q)])
    if len(grid) % 2:
        grid.append([0] * len(grid[0]))
    lines = []
    for r in range(0, len(grid), 2):
        top, bot = grid[r], grid[r + 1]
        chars = []
        for t, b in zip(top, bot):
            lt, lb = (1 - t), (1 - b)
            chars.append(" " if (lt == 0 and lb == 0) else ("▀" if (lt == 1 and lb == 0) else ("▄" if (lt == 0 and lb == 1) else "█")))
        lines.append("  " + "".join(chars))
    return "\n".join(lines)


# ---- Asset, Icon & Name Index Loaders ----

def load_team_lab_icons(ffbe_dir: Path | None) -> dict[tuple[int, str], str]:
    """Build (grant_type, id) -> '/assets/...' icon URL map from exvius-team-lab data."""
    lookup: dict[tuple[int, str], str] = {}
    if not ffbe_dir or not (ffbe_dir / "assets").is_dir():
        return lookup
    data_dir = ffbe_dir / "data"
    assets_dir = ffbe_dir / "assets"

    def norm_icon(rel: str) -> str:
        if not rel:
            return ""
        rel = rel.lstrip("/")
        if rel.startswith("assets/"):
            return "/" + rel
        return "/assets/" + rel

    # Units (type 10) — also populate name-based icon & maxRarity fallbacks for remapped 81000xxxx / awakened IDs
    units_file = data_dir / "units.json"
    if units_file.is_file():
        try:
            u = json.loads(units_file.read_text(encoding="utf-8"))
            fields = u.get("fields", [])
            icon_idx = fields.index("icon") if "icon" in fields else -1
            name_idx = fields.index("name") if "name" in fields else -1
            mr_idx = fields.index("maxRarity") if "maxRarity" in fields else -1
            acq_idx = fields.index("acquisition") if "acquisition" in fields else -1
            orig_idx = fields.index("origin") if "origin" in fields else -1
            rarity_rank = {"NV+": 4, "NV": 3, "7★": 2, "6★": 1}
            if icon_idx >= 0:
                for uid, row in (u.get("rows") or {}).items():
                    uid_s = str(uid)
                    mr = str(row[mr_idx]) if (mr_idx >= 0 and len(row) > mr_idx and row[mr_idx]) else ""
                    if mr:
                        UNIT_MAX_RARITY[uid_s] = mr
                    if acq_idx >= 0 and len(row) > acq_idx and str(row[acq_idx]) == "Story Units":
                        if len(uid_s) >= 7:
                            STORY_UNIT_STEMS.add(uid_s[:-2])
                        if name_idx >= 0 and len(row) > name_idx and row[name_idx]:
                            STORY_UNIT_NAMES.add(str(row[name_idx]).strip().lower())
                    url = norm_icon(str(row[icon_idx])) if (len(row) > icon_idx and row[icon_idx]) else ""
                    if url:
                        lookup[(10, uid_s)] = url
                    orig = str(row[orig_idx]).strip() if (orig_idx >= 0 and len(row) > orig_idx and row[orig_idx]) else ""
                    if name_idx >= 0 and len(row) > name_idx and row[name_idx]:
                        nm = str(row[name_idx]).strip().lower()
                        prev_mr = UNIT_MAX_RARITY_BY_NAME.get(nm, "")
                        if rarity_rank.get(mr, 0) >= rarity_rank.get(prev_mr, 0):
                            if mr:
                                UNIT_MAX_RARITY_BY_NAME[nm] = mr
                            if url:
                                UNIT_ICON_BY_NAME[nm] = url
                            if orig:
                                UNIT_ORIGIN_BY_NAME[nm] = orig
                        else:
                            if url and nm not in UNIT_ICON_BY_NAME:
                                UNIT_ICON_BY_NAME[nm] = url
                            if orig and nm not in UNIT_ORIGIN_BY_NAME:
                                UNIT_ORIGIN_BY_NAME[nm] = orig
        except Exception:
            pass

    # Items (20), Equipment (21), Materia/Abilities (22)
    items_file = data_dir / "items.json"
    if items_file.is_file():
        try:
            it = json.loads(items_file.read_text(encoding="utf-8"))
            fields = it.get("fields", [])
            icon_idx = fields.index("icon") if "icon" in fields else -1
            kind_idx = fields.index("kind") if "kind" in fields else -1
            name_idx = fields.index("name") if "name" in fields else -1
            kind_map = {"item": 20, "equipment": 21, "equip": 21, "materia": 22, "ability": 22}
            prefix_map = {"i": 20, "e": 21, "m": 22}
            if icon_idx >= 0:
                for key, row in (it.get("rows") or {}).items():
                    if len(row) <= icon_idx or not row[icon_idx]:
                        continue
                    url = norm_icon(str(row[icon_idx]))
                    k = str(key)
                    digits = k[1:] if k and k[0].isalpha() else k
                    gtype = None
                    if kind_idx >= 0 and len(row) > kind_idx:
                        gtype = kind_map.get(str(row[kind_idx]).lower())
                    if gtype is None and k and k[0].lower() in prefix_map:
                        gtype = prefix_map[k[0].lower()]
                    if digits.isdigit():
                        if gtype is not None:
                            lookup[(gtype, digits)] = url
                        else:
                            for gt in (20, 21, 22):
                                lookup.setdefault((gt, digits), url)
                    if name_idx >= 0 and len(row) > name_idx and row[name_idx]:
                        nm = str(row[name_idx]).strip().lower()
                        if gtype is not None:
                            ITEM_ICON_BY_NAME.setdefault((gtype, nm), url)
                        ITEM_ICON_ANY_NAME.setdefault(nm, url)
        except Exception:
            pass

    # Vision Cards (type 27) — IDs from files + name fallback from visioncards.json for remapped 883000xxx VCs
    vc_dir = assets_dir / "visioncards"
    if vc_dir.is_dir():
        for p in vc_dir.iterdir():
            m = re.fullmatch(r"vc-(\d+)\.(webp|png)", p.name)
            if m:
                lookup[(27, m.group(1))] = f"/assets/visioncards/{p.name}"
    vc_file = data_dir / "visioncards.json"
    if vc_file.is_file():
        try:
            vd = json.loads(vc_file.read_text(encoding="utf-8"))
            fields = vd.get("fields", [])
            n_idx = fields.index("name") if "name" in fields else -1
            ic_idx = fields.index("icon") if "icon" in fields else -1
            if n_idx >= 0 and ic_idx >= 0:
                for vid, row in (vd.get("rows") or {}).items():
                    if len(row) > max(n_idx, ic_idx) and row[n_idx] and row[ic_idx]:
                        url = norm_icon(str(row[ic_idx]))
                        lookup.setdefault((27, str(vid)), url)
                        VC_ICON_BY_NAME.setdefault(str(row[n_idx]).strip().lower(), url)
        except Exception:
            pass

    return lookup


def load_cow_banner_map() -> dict[str, str]:
    """Map Clash of Wills dungeon_id -> '/cow-banner/event_cow_NN_AREA.png'."""
    out: dict[str, str] = {}
    bosses_file = ROOT / "mods" / "clash" / "bosses.json"
    if not bosses_file.is_file() or not COW_BANNERS_DIR.is_dir():
        return out
    try:
        for b in json.loads(bosses_file.read_text(encoding="utf-8")):
            fname = f"event_cow_{int(b['num']):02d}_{b['area']}.png"
            if (COW_BANNERS_DIR / fname).is_file():
                out[str(b["dungeon"])] = f"/cow-banner/{fname}"
    except Exception:
        pass
    return out


def load_unit_caps() -> dict[str, dict]:
    """Load per-unit max level, max LB, rarity, and pot/door caps from F_UNIT_MST.ndjson."""
    stat_keys = ("em5hx4FX", "L0MX7edB", "o7Ynu1XP", "6tyb58Kc", "Y9H6TWnv", "sa8Ewx3H")
    candidates = [p for p in (ROOT / ".build").glob("*/static/mst_decoded/F_UNIT_MST.ndjson") if p.is_file()]
    if not candidates:
        return {}
    fpath = max(candidates, key=lambda p: (p.stat().st_mtime, p.stat().st_size))
    caps: dict[str, dict] = {}
    for line in fpath.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(line)
            uid = str(r.get("3HriTp6B", ""))
            if not uid.isdigit():
                continue
            pots, doors = [], []
            for sk in stat_keys:
                parts = str(r.get(sk, "0,0,0,0")).split(",")
                pots.append(int(parts[2]) if len(parts) >= 4 and parts[2].isdigit() else 0)
                doors.append(int(parts[3]) if len(parts) >= 4 and parts[3].isdigit() else 0)
            caps[uid] = {
                "max_lv": int(r.get("aU3o2D4t") or 120),
                "max_lb": int(r.get("0W7g6YXS") or 30),
                "rarity": int(r.get("9fW0TePj") or 5),
                "pots": pots,
                "doors": doors,
            }
        except Exception:
            continue
    return caps


def load_esper_meta(ffbe_dir: Path | None) -> dict[str, dict]:
    """Load Esper names, max rarity, and portrait icons from exvius-team-lab/data/espers.json."""
    out: dict[str, dict] = {}
    if not ffbe_dir:
        return out
    ep = ffbe_dir / "data" / "espers.json"
    if not ep.is_file():
        return out
    try:
        d = json.loads(ep.read_text(encoding="utf-8"))
        fields = d.get("fields", [])
        n_idx = fields.index("name") if "name" in fields else 0
        t_idx = fields.index("thumb") if "thumb" in fields else -1
        r_idx = fields.index("ranks") if "ranks" in fields else -1
        for eid, row in (d.get("rows") or {}).items():
            thumb = str(row[t_idx]) if (t_idx >= 0 and len(row) > t_idx and row[t_idx]) else ""
            icon = ("/" + thumb.lstrip("/")) if thumb.startswith("assets/") else (f"/assets/{thumb}" if thumb else "")
            out[str(eid)] = {
                "name": str(row[n_idx]) if len(row) > n_idx else f"Esper #{eid}",
                "max_rarity": int(row[r_idx]) if (r_idx >= 0 and len(row) > r_idx and row[r_idx]) else 3,
                "icon": icon,
            }
    except Exception:
        pass
    return out


def refresh_names_from_pack(pack_zip: Path) -> int:
    """Extract F_TEXT_*_NAME.ndjson tables from an upstream content pack .zip into .build/cache/mst/."""
    MST_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    wanted = {fn for fn, _, _, _ in NAME_SOURCES}
    copied = 0
    with zipfile.ZipFile(pack_zip, "r") as zf:
        for member in zf.namelist():
            base = Path(member).name
            if base in wanted and member.endswith(".ndjson"):
                (MST_CACHE_DIR / base).write_bytes(zf.read(member))
                copied += 1
    return copied


def find_newest_name_file(filename: str) -> Path | None:
    """Find the newest copy of a text_decoded NDJSON table across .build/ caches."""
    candidates: list[Path] = []
    direct = MST_CACHE_DIR / filename
    if direct.is_file():
        candidates.append(direct)
    build_dir = ROOT / ".build"
    if build_dir.is_dir():
        for pattern in (f"*/static/text_decoded/{filename}", f"cache/*/text_decoded/{filename}"):
            candidates.extend(p for p in build_dir.glob(pattern) if p.is_file())
    if not candidates:
        return None
    return max(candidates, key=lambda p: (p.stat().st_mtime, p.stat().st_size))


def load_name_index() -> tuple[list[dict], dict[tuple[int, str], str], dict]:
    """Load cached unit, item, equipment, ability/materia, and VC names from the newest local tables."""
    entries: list[dict] = []
    lookup: dict[tuple[int, str], str] = {}
    sources_loaded = 0
    latest_mtime = 0.0
    for filename, prefix, gtype, kind in NAME_SOURCES:
        fpath = find_newest_name_file(filename)
        if not fpath:
            continue
        sources_loaded += 1
        latest_mtime = max(latest_mtime, fpath.stat().st_mtime)
        for line in fpath.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
                gid = r["key"].replace(prefix, "")
                name = r["v"][0]
                if name and gid.isdigit():
                    entries.append({"type": gtype, "id": gid, "name": name, "kind": kind})
                    lookup[(gtype, gid)] = name
            except Exception:
                continue
    updated = datetime.fromtimestamp(latest_mtime).strftime("%Y-%m-%d") if latest_mtime else ""
    meta = {
        "count": len(entries),
        "sources": sources_loaded,
        "updated": updated,
        "has_assets": ASSETS_DIR is not None,
        "icons_count": len(ICON_LOOKUP),
    }
    return entries, lookup, meta


def resolve_label(gtype: int, gid: str | int) -> str:
    return NAME_LOOKUP.get((int(gtype), str(gid)), f"{gtype}:{gid}")


def resolve_icon(gtype: int, gid: str | int, name: str = "") -> str:
    gt, gs = int(gtype), str(gid)
    nm = (name or NAME_LOOKUP.get((gt, gs), "")).strip()
    # Unit fragments: always prefer crisp unit portraits first so GL & JP fragments render at uniform size
    if gt == 20 and nm:
        low = nm.lower()
        for suf in ("'s fragment", " fragment"):
            if low.endswith(suf):
                hit = UNIT_ICON_BY_NAME.get(low[:-len(suf)].strip())
                if hit:
                    return hit
    hit = ICON_LOOKUP.get((gt, gs))
    if hit:
        return hit
    if gt == 10:
        if len(gs) >= 7:
            stem = gs[:-2]
            for suf in ("07", "17", "05", "02", "27"):
                hit = ICON_LOOKUP.get((10, stem + suf))
                if hit:
                    return hit
        if nm:
            hit = UNIT_ICON_BY_NAME.get(nm.lower())
            if hit:
                return hit
    elif gt == 27 and nm:
        hit = VC_ICON_BY_NAME.get(nm.lower())
        if hit:
            return hit
    elif gt in (20, 21, 22, 23) and nm:
        low = nm.lower()
        # 1. Unit fragments ("<Unit Name> Fragment"): prefer crisp unit portrait first so all fragments match size
        if gt == 20:
            for suf in ("'s fragment", " fragment", " shard"):
                if low.endswith(suf):
                    unit_nm = low[:-len(suf)].strip()
                    hit = UNIT_ICON_BY_NAME.get(unit_nm)
                    if hit:
                        return hit
        # 2. Exact name match in team-lab items.json (fixes remapped 880/881/882xxxxxx JP IDs)
        hit = ITEM_ICON_BY_NAME.get((gt, low)) or ITEM_ICON_ANY_NAME.get(low)
        if hit:
            return hit
        if gt == 20:
            if "azure pearl" in low and ASSETS_DIR:
                return "/assets/img/icon-azure-pearl.webp"
            if "transcension pearl" in low and ASSETS_DIR:
                return "/assets/img/icon-transcension-pearl.webp"
    return ""


def collect_party_instance_ids(obj) -> set[str]:
    """Recursively collect every unit instance_id referenced in campaign['party']."""
    ids: set[str] = set()
    if isinstance(obj, dict):
        iid = obj.get("instance_id")
        if iid and str(iid) not in ("0", ""):
            ids.add(str(iid))
        for v in obj.values():
            if isinstance(v, (dict, list)):
                ids |= collect_party_instance_ids(v)
    elif isinstance(obj, list):
        for v in obj:
            if isinstance(v, (dict, list)):
                ids |= collect_party_instance_ids(v)
    return ids


# ---- Save Inspection & Preset Helpers ----

def extract_cow_seasons(campaign: dict) -> list[dict]:
    """Return all Clash of Wills seasons with progress (or currently active) in campaign.json."""
    tfa = campaign.get("exvius_tfa") or {}
    active_dungeon = str(tfa.get("dungeon") or "")
    rewards = clash_seasons.load_rewards()
    out: list[dict] = []
    for did, s in (tfa.get("seasons") or {}).items():
        did = str(did)
        if did not in rewards:
            continue
        cleared = clash_seasons.cleared_level(s)
        unlocked = clash_seasons.unlocked_level(s)
        score = clash_seasons.best_score(s)
        if score <= 0 and cleared <= 0 and unlocked <= 1:
            continue
        rank = clash_seasons.season_payout(rewards, did, cleared)
        out.append(
            {
                "dungeon_id": did,
                "boss": rewards[did]["boss"],
                "name": rewards[did]["event"],
                "banner": COW_BANNER_MAP.get(did, ""),
                "active": did == active_dungeon,
                "max_level": unlocked,
                "cleared_level": cleared,
                "best_score": score,
                "rank": rank["rank"] if rank else "",
                "rewards": [
                    r["name"] + (f" x{r['count']:,}" if r.get("count", 1) > 1 else "") for r in rank["rewards"]
                ] if rank else [],
            }
        )
    out.sort(key=lambda r: (not r["active"], -r["cleared_level"], -r["max_level"], -r["best_score"], r["dungeon_id"]))
    return out


def summarize_preset_details(data: dict) -> list[dict]:
    """Build a readable list of contents (with icons) for an expandable preset preview."""
    lines: list[dict] = []
    for u in data.get("units", []):
        gid = str(u.get("master_id", ""))
        cnt = int(u.get("count", 1))
        lvl = int(u.get("level", 1))
        label = u.get("note") or u.get("name") or resolve_label(10, gid)
        lvl_s = f" Lv.{lvl}" if lvl > 1 else ""
        lines.append({"text": f"Unit: {label} x{cnt}{lvl_s}", "icon": resolve_icon(10, gid)})
    for it in data.get("items", []):
        gt = int(it.get("item_type", 20))
        gid = str(it.get("item_id", ""))
        cnt = int(it.get("count", 1))
        label = it.get("note") or it.get("name") or resolve_label(gt, gid)
        kind = "Ability" if gt == 22 else "Item"
        lines.append({"text": f"{kind}: {label} x{cnt:,}", "icon": resolve_icon(gt, gid)})
    for eq in data.get("equipment", []):
        gid = str(eq.get("item_id", ""))
        cnt = int(eq.get("count", 1))
        label = eq.get("note") or eq.get("name") or resolve_label(21, gid)
        lines.append({"text": f"Equip: {label} x{cnt:,}", "icon": resolve_icon(21, gid)})
    for vc in data.get("vision_cards", []):
        gid = str(vc.get("vc_id", ""))
        cnt = int(vc.get("count", 1))
        lvl = int(vc.get("level", 1))
        label = vc.get("note") or vc.get("name") or resolve_label(27, gid)
        lvl_s = f" Lv.{lvl}" if lvl > 1 else ""
        lines.append({"text": f"VC: {label} x{cnt}{lvl_s}", "icon": resolve_icon(27, gid)})
    return lines


def list_presets() -> list[dict]:
    result = []
    if not PRESETS_DIR.exists():
        return result
    for p in sorted(PRESETS_DIR.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            u_cnt = sum(int(u.get("count", 1)) for u in data.get("units", []))
            i_cnt = len(data.get("items", []))
            e_cnt = len(data.get("equipment", []))
            v_cnt = sum(int(v.get("count", 1)) for v in data.get("vision_cards", []))
            result.append(
                {
                    "file": p.name,
                    "name": data.get("name", p.stem),
                    "summary": f"{u_cnt} units, {i_cnt} item/mat types, {e_cnt} equip types, {v_cnt} VCs",
                    "details": summarize_preset_details(data),
                }
            )
        except Exception as exc:
            result.append({"file": p.name, "name": p.stem, "summary": f"Error reading preset: {exc}", "details": []})
    return result


def build_owned_counts(campaign: dict) -> dict[str, int]:
    """Return owned counts keyed by 'TYPE:ID' for fast client-side '(Own: N)' badges."""
    owned: Counter[str] = Counter()
    for u in campaign.get("roster", []):
        mid = str(u.get("master_id", ""))
        if mid:
            owned[f"10:{mid}"] += 1
    inv = campaign.get("inventory", {})
    for it in inv.get("items", []):
        if "item_type" in it and "item_id" in it:
            owned[f"{int(it['item_type'])}:{int(it['item_id'])}"] += int(it.get("count", 0))
    for eq in inv.get("equipment", []):
        if "item_id" in eq:
            owned[f"21:{int(eq['item_id'])}"] += int(eq.get("count", 0))
    for vc in campaign.get("vision_cards", []):
        vid = str(vc.get("vc_id", ""))
        if vid:
            owned[f"27:{vid}"] += 1
    return dict(owned)


def classify_inventory_item(gt: int, name: str, party_unit_names: set[str] | None = None) -> tuple[int, str, int, str, str]:
    """Return (cat_ord, cat_name, sub_ord, sub_label, series) for smart family + tier inventory grouping."""
    if gt == 21:
        return 8, "Equipment", 0, "", ""
    if gt == 22:
        return 9, "Abilities / Materia", 0, "", ""
    if gt == 23:
        return 6, "Materials", 0, "", ""
    low = name.lower()

    if "ticket" in low:
        if "nv" in low:
            return 0, "Tickets", 0, "NV Tickets", ""
        if "select" in low:
            return 0, "Tickets", 1, "Select Tickets", ""
        if "ex " in low or "ex ticket" in low:
            return 0, "Tickets", 2, "EX Tickets", ""
        if any(k in low for k in ("rare", "10+1", "guaranteed", "30%", "10%", "5★", "4★")):
            return 0, "Tickets", 3, "Summon Tickets", ""
        return 0, "Tickets", 4, "Event & Exchange", ""

    if low.endswith(" fragment") or low.endswith("'s fragment"):
        unit_nm = re.sub(r"('s)?\s+fragment$", "", low).strip()
        series = UNIT_ORIGIN_BY_NAME.get(unit_nm, "")
        in_p = bool(party_unit_names and unit_nm in party_unit_names)
        return 1, "Fragments", (0 if in_p else 1), ("In Parties" if in_p else (series or "Other")), series

    if any(k in low for k in ("transcension pearl", "ascension pearl", "azure pearl")):
        return 2, "Awakening", 0, "Pearls", ""
    if "crown" in low or "omniprism" in low:
        return 2, "Awakening", 1, "Crowns & Omniprisms", ""
    if "forticite" in low:
        colors = ("red", "blue", "green", "yellow", "purple", "orange", "white", "black")
        tiers = ("fragment", "crystal", "pure")
        c_i = next((i for i, c in enumerate(colors) if c in low), 9)
        t_i = next((i for i, t in enumerate(tiers) if t in low), 9)
        return 2, "Awakening", 20 + c_i * 10 + t_i, "Forticite", ""
    if "insignia" in low:
        return 2, "Awakening", 120, "Brave Insignias", ""
    if "crystallized power" in low:
        return 2, "Awakening", 130, "Crystallized Power", ""

    if any(k in low for k in ("supercite", "magicite", "megacite")):
        colors = ("red", "blue", "green", "yellow", "violet", "orange", "white", "black")
        tiers = ("shard", "magicite", "megacite", "supercite")
        c_i = next((i for i, c in enumerate(colors) if c in low), 9)
        t_i = next((i for i, t in enumerate(tiers) if t in low), 9)
        c_lbl = colors[c_i].title() if c_i < len(colors) else "Other"
        return 3, "Supercite & Magicite", c_i * 10 + t_i, c_lbl, ""

    if any(k in low for k in ("purecryst", "giancryst", "heavicryst", "milcryst", "alcryst")):
        kinds = ("power", "guard", "tech", "healing", "support", "black", "white", "green")
        tiers = ("alcryst", "milcryst", "heavicryst", "giancryst", "purecryst")
        k_i = next((i for i, k in enumerate(kinds) if k in low), 9)
        t_i = next((i for i, t in enumerate(tiers) if t in low), 9)
        k_lbl = kinds[k_i].title() if k_i < len(kinds) else "Other"
        return 4, "Crysts", k_i * 10 + t_i, k_lbl, ""

    if any(k in low for k in ("dark matter", "xenostone", "coin", "medal", "star quartz", "relic", "key", "fragment")):
        return 5, "Event & Currency", 0, "", ""
    return 7, "Items", 0, "", ""


def inspect_save_bytes(raw_zip: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        campaign = json.loads(zf.read("campaign.json").decode("utf-8"))
    inv = campaign.get("inventory", {})
    curr = campaign.get("currencies", {})
    rank = campaign.get("rank", {})
    orbs_raw = campaign.get("orbs", {})
    orbs = {k: int((orbs_raw.get(k) or {}).get("point", 0)) for k in ORB_POOLS}
    owned = build_owned_counts(campaign)
    key_items = []
    for label, ids, override_icon, step in KEY_ITEMS:
        icon = f"/assets/{override_icon}" if (override_icon and ASSETS_DIR) else ""
        if not icon:
            for iid in ids:
                icon = resolve_icon(20, iid)
                if icon:
                    break
        primary_id = next((iid for iid in ids if owned.get(f"20:{iid}", 0) > 0), ids[0])
        key_items.append({
            "label": label,
            "count": sum(owned.get(f"20:{iid}", 0) for iid in ids),
            "primary_key": f"20:{primary_id}",
            "primary_count": owned.get(f"20:{primary_id}", 0),
            "step": step,
            "icon": icon,
        })

    # Roster summary for Unit Maxer
    party_ids = collect_party_instance_ids(campaign.get("party") or {})
    roster_out = []
    for u in campaign.get("roster", []):
        mid = str(u.get("master_id", ""))
        if not mid or mid.startswith("9"):  # skip pure enhancement fodder (9xxxxxxx cactuars/pots/moogles)
            continue
        cap = UNIT_CAPS.get(mid, {})
        uname = resolve_label(10, mid)
        mr = UNIT_MAX_RARITY.get(mid) or UNIT_MAX_RARITY_BY_NAME.get(uname.strip().lower(), "")
        max_lv = int(cap.get("max_lv") or (130 if int(u.get("level", 1)) > 120 else 120))
        max_lb = int(cap.get("max_lb") or 40)
        lv = int(u.get("level", 1))
        ex_lv = int(u.get("nv_ex_level", 0))
        lb_lv = int(u.get("lb_level", 1))
        lim_ex = int(u.get("limit_ex_level", 0))
        is_nv_plus = (max_lv >= 130) or (mr == "NV+")
        is_nv = is_nv_plus or (mr == "NV") or (ex_lv > 0) or (lim_ex > 0)
        aff = u.get("affinity_points") or ["", ""]
        tmr = int(aff[0]) if len(aff) > 0 and str(aff[0]).isdigit() else 0
        stmr = int(aff[1]) if len(aff) > 1 and str(aff[1]).isdigit() else 0
        pots = u.get("stat_pots") or [0] * 6
        doors = u.get("stat_doors") or [0] * 6
        pot_caps = cap.get("pots") or [0] * 6
        door_caps = cap.get("doors") or [0] * 6
        potted = all(int(pots[i]) >= pot_caps[i] for i in range(6)) and all(int(doors[i]) >= door_caps[i] for i in range(6)) if any(pot_caps) else False
        is_maxed = lv >= max_lv and (not is_nv or ex_lv >= 3) and lb_lv >= max_lb and tmr >= 1000 and (not is_nv or stmr >= 1000) and (not any(pot_caps) or potted)
        uid_str = str(u.get("instance_id", ""))
        is_story = (len(mid) >= 7 and mid[:-2] in STORY_UNIT_STEMS) or (uname.strip().lower() in STORY_UNIT_NAMES)
        roster_out.append({
            "instance_id": uid_str,
            "master_id": mid,
            "name": uname,
            "icon": resolve_icon(10, mid, uname),
            "level": lv,
            "max_lv": max_lv,
            "nv_ex_level": ex_lv,
            "lb_level": lb_lv,
            "max_lb": max_lb,
            "tmr": tmr // 10,
            "stmr": stmr // 10,
            "potted": potted,
            "is_nv": is_nv,
            "is_nv_plus": is_nv_plus,
            "is_story": is_story,
            "in_party": uid_str in party_ids,
            "storage_state": int(u.get("storage_state", 0)),
            "is_maxed": is_maxed,
        })
    roster_out.sort(key=lambda r: (r["storage_state"] != 0, not r["in_party"], not r["is_nv_plus"], not r["is_nv"], -r["nv_ex_level"], -r["level"], r["name"]))

    # Espers (beasts)
    beasts_out = []
    for b in campaign.get("beasts", []):
        eid = str(b.get("esper_id", ""))
        meta = ESPER_META.get(eid, {})
        max_r = int(meta.get("max_rarity", 3))
        beasts_out.append({
            "esper_id": eid,
            "name": meta.get("name", f"Esper #{eid}"),
            "icon": meta.get("icon", ""),
            "rarity": int(b.get("rarity", 1)),
            "max_rarity": max_r,
            "level": int(b.get("level", 1)),
            "cp": int(b.get("cp", 0)),
        })
    beasts_out.sort(key=lambda b: int(b["esper_id"]) if b["esper_id"].isdigit() else 999)

    # Vision Cards
    vcs_out = []
    for v in campaign.get("vision_cards", []):
        vid = str(v.get("vc_id", ""))
        vname = resolve_label(27, vid)
        vcs_out.append({
            "user_vc_id": str(v.get("user_vc_id", "")),
            "vc_id": vid,
            "name": vname,
            "icon": resolve_icon(27, vid, vname),
            "level": int(v.get("level", 1)),
        })
    vcs_out.sort(key=lambda v: (v["level"] >= 10, -v["level"], v["name"]))

    # Owned inventory list for direct count editing, grouped by category + sub-family
    party_unit_names = {u["name"].strip().lower() for u in roster_out if u["in_party"]}
    inv_list = []
    for it in inv.get("items", []):
        if "item_type" in it and "item_id" in it:
            gt, gid = int(it["item_type"]), str(int(it["item_id"]))
            iname = resolve_label(gt, gid)
            cat_ord, cat_name, sub_ord, sub_label, series = classify_inventory_item(gt, iname, party_unit_names)
            inv_list.append({
                "type": gt,
                "id": gid,
                "kind": "Fragment" if cat_name == "Fragments" else cat_name,
                "cat": cat_name,
                "cat_ord": cat_ord,
                "sub_ord": sub_ord,
                "sub": sub_label,
                "series": series,
                "name": iname,
                "icon": resolve_icon(gt, gid, iname),
                "count": int(it.get("count", 0)),
            })
    for eq in inv.get("equipment", []):
        if "item_id" in eq:
            gid = str(int(eq["item_id"]))
            ename = resolve_label(21, gid)
            inv_list.append({
                "type": 21,
                "id": gid,
                "kind": "Equip",
                "cat": "Equipment",
                "cat_ord": 8,
                "sub_ord": 0,
                "sub": "",
                "series": "",
                "name": ename,
                "icon": resolve_icon(21, gid, ename),
                "count": int(eq.get("count", 0)),
            })
    inv_list.sort(key=lambda x: (x["cat_ord"], x["sub_ord"], x["sub"].lower(), x["name"].lower()))

    return {
        "profile_name": manifest.get("profile_name", ""),
        "player_name": campaign.get("identity", {}).get("handle_name", ""),
        "rank": rank.get("level", 1),
        "nrg": int(rank.get("nrg", 0)),
        "orbs": orbs,
        "gil": curr.get("gil", 0),
        "lapis_free": curr.get("lapis_free", 0),
        "lapis_paid": curr.get("lapis_paid", 0),
        "roster_count": len(campaign.get("roster", [])),
        "equipment_count": len(inv.get("equipment", [])),
        "items_count": len(inv.get("items", [])),
        "vision_cards_count": len(campaign.get("vision_cards", [])),
        "key_items": key_items,
        "owned": owned,
        "roster": roster_out,
        "beasts": beasts_out,
        "vision_cards": vcs_out,
        "inventory_list": inv_list,
        "cow_seasons": extract_cow_seasons(campaign),
    }


def parse_custom_grants(text: str) -> dict:
    """
    Parse lines like:
      10:810004907:1         (unit; optional 4th field = level, e.g. 10:900020401:10:60)
      20:235037700:50        (item / pearl / fragment / cryst / forticite)
      21:302016500:2         (equipment)
      22:1500000277:5        (materia / EX ability)
      27:401011101:1         (vision card; optional 4th field = level)
    """
    preset = {"name": "Custom Grants", "units": [], "items": [], "equipment": [], "vision_cards": []}
    for raw_line in text.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        for token in re.split(r"[\s,]+", line):
            if not token:
                continue
            parts = token.split(":")
            if len(parts) < 2:
                raise ValueError(f"Invalid grant '{token}'. Expected TYPE:ID[:COUNT[:LEVEL]] (e.g. 20:235037700:50).")
            gtype = int(parts[0])
            gid = parts[1].strip()
            cnt = int(parts[2]) if len(parts) >= 3 and parts[2] else 1
            lvl = int(parts[3]) if len(parts) >= 4 and parts[3] else 1
            if not gid.isdigit() or cnt < 1 or lvl < 1:
                raise ValueError(f"Invalid grant '{token}': ID must be numeric and count/level >= 1.")
            if gtype == 10:
                u = {"master_id": gid, "count": cnt, "level": lvl}
                if gid == "900020401" and lvl == 60:
                    u["total_exp"] = 4500000
                preset["units"].append(u)
            elif gtype in (20, 22):
                preset["items"].append({"item_type": gtype, "item_id": int(gid), "count": cnt})
            elif gtype == 21:
                preset["equipment"].append({"item_id": int(gid), "count": cnt})
            elif gtype == 27:
                preset["vision_cards"].append({"vc_id": gid, "count": cnt, "level": lvl})
            else:
                raise ValueError(f"Unsupported grant type '{gtype}' in '{token}'. Use 10, 20, 21, 22, or 27.")
    return preset


def save_custom_preset(name: str, custom_text: str) -> dict:
    """Save custom grant lines as a reusable JSON preset in mods/presets/."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Preset name is required.")
    parsed = parse_custom_grants(custom_text)
    total = len(parsed["units"]) + len(parsed["items"]) + len(parsed["equipment"]) + len(parsed["vision_cards"])
    if total == 0:
        raise ValueError("Add at least one grant code before saving a preset.")
    slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "custom-preset"
    PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    target = PRESETS_DIR / f"{slug}.json"
    if target.exists():
        slug = f"{slug}-{datetime.now().strftime('%H%M%S')}"
        target = PRESETS_DIR / f"{slug}.json"
    parsed["name"] = clean_name
    target.write_text(json.dumps(parsed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"file": target.name, "name": clean_name, "presets": list_presets()}


def delete_preset_file(fname: str) -> dict:
    """Delete a preset JSON file inside mods/presets/."""
    p_path = (PRESETS_DIR / Path(fname).name).resolve()
    if p_path.parent != PRESETS_DIR.resolve() or p_path.suffix != ".json" or not p_path.is_file():
        raise ValueError(f"Unknown preset: {fname}")
    p_path.unlink()
    return {"deleted": p_path.name, "presets": list_presets()}


def backup_uploaded_zip(raw_zip: bytes, orig_filename: str) -> str:
    """Save an untouched copy of the uploaded save under save/pulled/ (gitignored)."""
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^a-zA-Z0-9._-]+", "-", Path(orig_filename or "save").stem).strip("-") or "save"
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = BACKUP_DIR / f"{stem}-backup-{ts}.zip"
    dest.write_bytes(raw_zip)
    return dest.name


def apply_edits_to_zip(payload: dict) -> tuple[bytes, str, list[str]]:
    raw_zip = base64.b64decode(payload["zip_base64"])
    summary: list[str] = []

    if payload.get("backup_original", True):
        bname = backup_uploaded_zip(raw_zip, str(payload.get("filename", "save.zip")))
        summary.append(f"Backed up original -> save/pulled/{bname}")

    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
        other_entries = {}
        for name in zf.namelist():
            if name not in ("manifest.json", "campaign.json"):
                other_entries[name] = zf.read(name)
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        campaign = json.loads(zf.read("campaign.json").decode("utf-8"))

    currencies = campaign.setdefault("currencies", {})
    gil_str = str(payload.get("gil", "")).strip()
    if gil_str:
        old_gil = int(currencies.get("gil", 0))
        gil_mode = str(payload.get("gil_mode", "set")).strip().lower()
        new_gil = edit_save.resolve_currency(gil_str, old_gil, 1_000_000_000, "Gil", mode=gil_mode)
        currencies["gil"] = new_gil
        summary.append(f"Gil: {old_gil:,} -> {new_gil:,}")

    lapis_str = str(payload.get("lapis", "")).strip()
    if lapis_str:
        old_lapis = int(currencies.get("lapis_free", 0))
        lapis_mode = str(payload.get("lapis_mode", "set")).strip().lower()
        new_lapis = edit_save.resolve_currency(lapis_str, old_lapis, 999_999_999, "Lapis", mode=lapis_mode)
        currencies["lapis_free"] = new_lapis
        currencies["lapis_paid"] = 0
        summary.append(f"Lapis: {old_lapis:,} -> {new_lapis:,}")

    if payload.get("refill_orbs"):
        orbs = campaign.setdefault("orbs", {})
        for k in ORB_POOLS:
            orbs[k] = {"point": 10, "anchor_utc": None}
        summary.append("Refilled all orbs (Colosseum/Event/IW/CoW -> 10)")

    if payload.get("refill_nrg"):
        rank = campaign.setdefault("rank", {})
        old_nrg = int(rank.get("nrg", 0))
        new_nrg = max(old_nrg, 300)
        rank["nrg"] = new_nrg
        summary.append(f"NRG: {old_nrg} -> {new_nrg}")

    rank_str = str(payload.get("rank_level", "")).strip()
    if rank_str:
        new_rank = edit_save.parse_int(rank_str)
        if not (1 <= new_rank <= 500):
            raise ValueError(f"Player Rank ({new_rank}) must be between 1 and 500.")
        rank = campaign.setdefault("rank", {})
        old_rank = int(rank.get("level", 1))
        rank["level"] = new_rank
        summary.append(f"Rank: {old_rank} -> {new_rank}")

    # Roster / Unit Maxer
    roster_max_ids = set(str(x) for x in (payload.get("roster_max_ids") or []))
    roster_max_all_nv = bool(payload.get("roster_max_all_nv"))
    if roster_max_ids or roster_max_all_nv:
        units_maxed = 0
        for u in campaign.get("roster", []):
            uid = str(u.get("instance_id", ""))
            mid = str(u.get("master_id", ""))
            if mid.startswith("9"):
                continue
            cap = UNIT_CAPS.get(mid, {})
            max_lv = int(cap.get("max_lv") or (130 if int(u.get("level", 1)) > 120 else 120))
            max_lb = int(cap.get("max_lb") or 40)
            rarity = int(cap.get("rarity") or (7 if int(u.get("nv_ex_level", 0)) > 0 or max_lv >= 120 else 5))
            is_nv = rarity >= 7 or max_lv >= 120
            should_max = (uid in roster_max_ids) or (roster_max_all_nv and is_nv and int(u.get("storage_state", 0)) == 0)
            if not should_max:
                continue
            u["level"] = max(int(u.get("level", 1)), max_lv)
            u["lb_level"] = max(int(u.get("lb_level", 1)), max_lb)
            if is_nv:
                u["nv_ex_level"] = max(int(u.get("nv_ex_level", 0)), 3)
                u["limit_ex_level"] = max(int(u.get("limit_ex_level", 0)), 10)
            aff = list(u.get("affinity_points") or ["", ""])
            while len(aff) < 2:
                aff.append("")
            aff[0] = "1000"
            if is_nv:
                aff[1] = "1000"
            u["affinity_points"] = aff
            if cap.get("pots"):
                cur_p = list(u.get("stat_pots") or [0] * 6)
                u["stat_pots"] = [max(int(cur_p[i]) if i < len(cur_p) else 0, cap["pots"][i]) for i in range(6)]
            if cap.get("doors"):
                cur_d = list(u.get("stat_doors") or [0] * 6)
                u["stat_doors"] = [max(int(cur_d[i]) if i < len(cur_d) else 0, cap["doors"][i]) for i in range(6)]
            units_maxed += 1
        if units_maxed:
            summary.append(f"Maxed {units_maxed} unit(s) (Lv/EX+3/LB/Pots/Doors/TMR+STMR)")

    # Esper Maxer
    esper_max_ids = set(str(x) for x in (payload.get("esper_max_ids") or []))
    esper_max_all = bool(payload.get("esper_max_all"))
    if esper_max_ids or esper_max_all:
        espers_maxed = 0
        for b in campaign.get("beasts", []):
            eid = str(b.get("esper_id", ""))
            if esper_max_all or eid in esper_max_ids:
                max_r = int(ESPER_META.get(eid, {}).get("max_rarity", 3))
                b["rarity"] = max(int(b.get("rarity", 1)), max_r)
                b["level"] = max(int(b.get("level", 1)), 60)
                b["cp"] = max(int(b.get("cp", 0)), 999)
                espers_maxed += 1
        if espers_maxed:
            summary.append(f"Maxed {espers_maxed} Esper(s) (max★ Lv.60 + 999 SP)")

    # Vision Card Maxer
    vc_max_ids = set(str(x) for x in (payload.get("vc_max_ids") or []))
    vc_max_all = bool(payload.get("vc_max_all"))
    if vc_max_ids or vc_max_all:
        vcs_maxed = 0
        for v in campaign.get("vision_cards", []):
            vid = str(v.get("user_vc_id", ""))
            if (vc_max_all or vid in vc_max_ids) and int(v.get("level", 1)) < 10:
                v["level"] = 10
                vcs_maxed += 1
        if vcs_maxed:
            summary.append(f"Maxed {vcs_maxed} Vision Card(s) to Lv.10")

    # Direct Inventory Count Edits
    inv_edits = payload.get("inventory_edits") or {}
    if isinstance(inv_edits, dict) and inv_edits:
        inv = campaign.setdefault("inventory", {})
        inv_items = inv.setdefault("items", [])
        inv_equip = inv.setdefault("equipment", [])
        edited_cnt = 0
        for key, new_val in inv_edits.items():
            gt_s, gid_s = str(key).split(":", 1)
            gt, gid, nv = int(gt_s), int(gid_s), int(new_val)
            if nv < 0:
                raise ValueError(f"Inventory count for {key} cannot be negative.")
            if gt == 21:
                if nv == 0:
                    inv_equip[:] = [e for e in inv_equip if int(e.get("item_id", -1)) != gid]
                else:
                    row = next((e for e in inv_equip if int(e.get("item_id", -1)) == gid), None)
                    if row:
                        row["count"] = nv
                    else:
                        inv_equip.append({"item_id": gid, "count": nv})
                edited_cnt += 1
            elif gt in (20, 22, 23):
                if nv == 0:
                    inv_items[:] = [it for it in inv_items if not (int(it.get("item_type", -1)) == gt and int(it.get("item_id", -1)) == gid)]
                else:
                    row = next((it for it in inv_items if int(it.get("item_type", -1)) == gt and int(it.get("item_id", -1)) == gid), None)
                    if row:
                        row["count"] = nv
                    else:
                        inv_items.append({"item_type": gt, "item_id": gid, "count": nv})
                edited_cnt += 1
        if edited_cnt:
            counts = campaign.setdefault("counts", {})
            counts["equip_item"] = len(inv_equip)
            counts["materia"] = sum(1 for it in inv_items if int(it.get("item_type", 0)) == 22)
            summary.append(f"Edited {edited_cnt} inventory stack(s)")

    player_name = str(payload.get("player_name", "")).strip()
    if player_name:
        campaign.setdefault("identity", {})["handle_name"] = player_name
        summary.append(f"Player name -> {player_name}")

    profile_name = str(payload.get("profile_name", "")).strip()
    if profile_name:
        manifest["profile_name"] = profile_name
        manifest["source_slot"] = profile_name
        summary.append(f"Slot label -> {profile_name}")

    for fname in payload.get("presets", []):
        p_path = (PRESETS_DIR / Path(fname).name).resolve()
        if p_path.parent != PRESETS_DIR.resolve() or not p_path.exists():
            raise ValueError(f"Unknown preset: {fname}")
        res = edit_save.apply_preset(campaign, p_path)
        summary.append(
            f"Preset '{res['name']}': +{res['units_added']}u, +{res['items_added']}i, +{res['equip_added']}e, +{res['vcs_added']}vc"
        )

    cow_actions = payload.get("cow_actions") or {}
    if isinstance(cow_actions, dict) and cow_actions:
        rewards = clash_seasons.load_rewards()
        res = edit_save.grant(campaign, clash_seasons.apply_actions(campaign, cow_actions))
        for did, act in cow_actions.items():
            boss = rewards.get(str(did), {}).get("boss", str(did))
            summary.append(f"Clash ({boss}): {'ended & claimed' if act == 'end' else 'reset to Lv.1'}")
        if res["items_added"] or res["equip_added"] or res["units_added"]:
            summary.append(
                f"Clash payouts: +{res['items_added']}i, +{res['equip_added']}e, +{res['units_added']}u"
            )

    custom_text = str(payload.get("custom_grants", "")).strip()
    if custom_text:
        custom_preset = parse_custom_grants(custom_text)
        res = edit_save.grant(campaign, custom_preset)
        summary.append(
            f"Custom grants: +{res['units_added']}u, +{res['items_added']}i, +{res['equip_added']}e, +{res['vcs_added']}vc"
        )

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

    out_buf = io.BytesIO()
    with zipfile.ZipFile(out_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", manifest_bytes)
        zf.writestr("campaign.json", campaign_bytes)
        for name, raw in other_entries.items():
            zf.writestr(name, raw)

    slot_label = profile_name or str(manifest.get("profile_name", "")).strip() or "exvius-custom"
    safe_label = re.sub(r"[^a-zA-Z0-9._-]+", "-", slot_label).strip("-") or "exvius-custom"
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    return out_buf.getvalue(), f"{safe_label}-{ts}.zip", summary


# ---- Optional ADB Helpers (only active when USB tablet is connected) ----

def find_adb_optional() -> str | None:
    adb_local = ROOT / ".tools" / "platform-tools" / "adb"
    if adb_local.exists():
        return str(adb_local)
    return shutil.which("adb")


def get_adb_status() -> dict:
    adb = find_adb_optional()
    if not adb:
        return {"connected": False, "device": ""}
    try:
        proc = subprocess.run([adb, "devices", "-l"], capture_output=True, text=True, timeout=2.5)
        for line in proc.stdout.splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1] == "device":
                model = next((p.split(":", 1)[1] for p in parts[2:] if p.startswith("model:")), parts[0])
                return {"connected": True, "device": model}
    except Exception:
        pass
    return {"connected": False, "device": ""}


def adb_pull_latest_save() -> tuple[str, bytes]:
    adb = find_adb_optional()
    if not adb:
        raise RuntimeError("adb not found")
    list_cmd = [adb, "shell", f'ls -t "{REMOTE_SAVES_DIR}"/*.zip 2>/dev/null | head -n 1']
    proc = subprocess.run(list_cmd, capture_output=True, text=True, timeout=6)
    remote = proc.stdout.strip()
    if not remote or not remote.endswith(".zip"):
        raise RuntimeError(f"No .zip saves found in {REMOTE_SAVES_DIR} on tablet.")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    fname = Path(remote).name
    local_tmp = BACKUP_DIR / f"_adb_pull_{fname}"
    try:
        subprocess.run([adb, "pull", remote, str(local_tmp)], check=True, capture_output=True, timeout=15)
        return fname, local_tmp.read_bytes()
    finally:
        local_tmp.unlink(missing_ok=True)


def adb_push_bytes(out_bytes: bytes, out_name: str) -> str:
    adb = find_adb_optional()
    if not adb:
        raise RuntimeError("adb not found")
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    local_path = BACKUP_DIR / out_name
    local_path.write_bytes(out_bytes)
    remote_path = f"{REMOTE_SAVES_DIR}/{out_name}"
    subprocess.run([adb, "shell", "mkdir", "-p", f'"{REMOTE_SAVES_DIR}"'], check=True, capture_output=True, timeout=6)
    subprocess.run([adb, "push", str(local_path), remote_path], check=True, capture_output=True, timeout=15)
    return remote_path


HTML_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="theme-color" content="#070b1c">
<link rel="icon" type="image/png" href="/brand/editor_crest.png">
<link rel="apple-touch-icon" href="/brand/editor_icon_192.png">
<link rel="manifest" href="/manifest.webmanifest">
<title>Exvius Custom — Save Editor</title>
<style>
  @font-face { font-family: "Cinzel"; src: url("/assets/fonts/cinzel-var.woff2") format("woff2"); font-weight: 400 900; font-display: swap; }
  @font-face { font-family: "Barlow SC"; src: url("/assets/fonts/barlow-sc-500.woff2") format("woff2"); font-weight: 500; font-display: swap; }
  @font-face { font-family: "Barlow SC"; src: url("/assets/fonts/barlow-sc-600.woff2") format("woff2"); font-weight: 600; font-display: swap; }
  @font-face { font-family: "Barlow SC"; src: url("/assets/fonts/barlow-sc-700.woff2") format("woff2"); font-weight: 700; font-display: swap; }

  :root {
    --f-display: "Cinzel", "Trajan Pro", Georgia, serif;
    --f-ui: "Barlow SC", "Arial Narrow", "Segoe UI", sans-serif;
    --f-body: system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif;
    --bg: #070b1c;
    --win-1: #213275;
    --win-2: #131e4f;
    --win-3: #0a1234;
    --steel-hi: #f6f8ff;
    --steel: #c4cbe0;
    --steel-2: #7f88a3;
    --gold-hi: #fff1c4;
    --gold: #f3c85f;
    --gold-2: #c38f2e;
    --gold-3: #5d3f0e;
    --cyan-hi: #dcf7ff;
    --cyan: #74d6ff;
    --cyan-2: #2b8fd8;
    --cyan-3: #0c3866;
    --nv: #ff9b3e;
    --nv-2: #d2611b;
    --green: #6fdc8c;
    --red: #ff6b6b;
    --text: #f3f1ea;
    --dim: #b3bad6;
    --line: rgba(196, 203, 224, .24);
    --ol: 0 0 2px #000, -1px -1px 0 #04081a, 1px -1px 0 #04081a, -1px 1px 0 #04081a, 1px 1px 0 #04081a, 0 2px 4px rgba(0,0,0,.65);
  }
  * { box-sizing: border-box; }
  html { background: var(--bg); overscroll-behavior-y: contain; }
  body {
    margin: 0; padding: 0 0 68px;
    font-family: var(--f-body);
    color: var(--text);
    background: transparent;
    line-height: 1.45;
    min-height: 100vh;
    overscroll-behavior-y: contain;
  }
  body::before {
    content: ""; position: fixed; inset: 0; z-index: -1; pointer-events: none;
    background:
      linear-gradient(rgba(5, 8, 22, .52), rgba(5, 8, 22, .82) 70%, rgba(5, 8, 22, .94)),
      url("/assets/img/bg-stars.webp") center top / cover no-repeat,
      radial-gradient(120% 70% at 50% -10%, #1b2a6b 0%, transparent 60%),
      linear-gradient(#070b1c, #050816);
  }

  /* Cosmos top banner (Team Lab style) */
  .hero {
    position: relative;
    padding: 16px 18px 14px;
    border-bottom: 1px solid rgba(196, 203, 224, .32);
    background:
      linear-gradient(180deg, rgba(3, 6, 22, .22), rgba(3, 6, 22, .05) 50%, rgba(3, 6, 22, .38)),
      url("/assets/ui/hdr-cosmos.webp") center 32% / cover no-repeat,
      linear-gradient(135deg, #16225a, #090f2b);
  }
  .hero::after {
    content: ""; position: absolute; left: 50%; bottom: -26px; width: min(760px, 86%); height: 26px;
    transform: translateX(-50%); pointer-events: none;
    background: url("/assets/ui/hdr-glow.webp") center top / 100% 100% no-repeat;
  }
  .hero-in {
    max-width: 860px; margin: 0 auto;
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand img {
    width: 54px; height: 54px; object-fit: contain;
    filter: drop-shadow(0 2px 10px rgba(243, 200, 95, .38));
  }
  .brand h1 {
    margin: 0; font-family: var(--f-display); font-size: 1.45rem; letter-spacing: .6px;
    color: var(--steel-hi); text-shadow: var(--ol);
  }
  .brand .sub {
    font-family: var(--f-ui); font-size: .88rem; letter-spacing: .5px;
    color: var(--gold); text-shadow: 0 1px 2px #000;
  }

  /* Sticky Save & Action Bar */
  .sticky-bar {
    position: sticky; top: 0; z-index: 20;
    background: linear-gradient(180deg, rgba(10, 18, 52, .96), rgba(7, 11, 28, .96));
    border-bottom: 1px solid rgba(196, 203, 224, .28);
    backdrop-filter: blur(8px);
    padding: 10px 16px;
    box-shadow: 0 6px 20px rgba(0, 0, 0, .45);
  }
  .sticky-in {
    max-width: 860px; margin: 0 auto;
    display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  }
  .save-pill {
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    font-family: var(--f-ui); font-size: .92rem; color: var(--dim);
  }
  .save-pill .slot { color: var(--steel-hi); font-weight: 700; font-size: 1rem; }
  .curr-badge {
    display: inline-flex; align-items: center; gap: 4px;
    padding: 2px 8px; border-radius: 999px;
    background: rgba(10, 18, 52, .85); border: 1px solid var(--line);
    color: var(--gold); font-weight: 600; font-size: .86rem;
  }
  .curr-badge.lapis { color: var(--cyan); }
  .curr-badge img { width: 16px; height: 16px; object-fit: contain; }
  .action-group { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

  .wrap { max-width: 860px; margin: 16px auto 0; padding: 0 14px; }

  /* FFBE Window Card */
  .win {
    background: linear-gradient(180deg, rgba(33, 50, 117, .76), rgba(19, 30, 79, .86) 45%, rgba(10, 18, 52, .94));
    border: 1px solid rgba(196, 203, 224, .34);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, .1), 0 6px 20px rgba(0, 0, 0, .42);
    border-radius: 12px;
    padding: 15px 16px;
    margin-bottom: 14px;
  }
  .win h2 {
    margin: 0 0 10px; font-family: var(--f-display); font-size: 1.04rem;
    color: var(--gold-hi); letter-spacing: .4px; text-shadow: 0 1px 3px rgba(0,0,0,.7);
    display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
  }

  /* Tab strip (Team Lab nav-in style) */
  .tabs {
    display: flex; gap: 4px; padding: 4px; border-radius: 13px;
    background: linear-gradient(180deg, rgba(10, 16, 46, .88), rgba(4, 7, 24, .92));
    border: 1px solid rgba(196, 203, 224, .32);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, .07), 0 4px 14px rgba(0, 0, 0, .4);
    margin-bottom: 14px; overflow-x: auto;
  }
  .tab-btn {
    flex: 1; min-width: 102px; border: 1px solid transparent; border-radius: 9px;
    background: transparent; color: var(--dim);
    font-family: var(--f-ui); font-size: .92rem; font-weight: 600; letter-spacing: .3px;
    padding: 8px 9px; cursor: pointer; white-space: nowrap;
    display: inline-flex; align-items: center; justify-content: center; gap: 6px;
    transition: background .16s, color .16s, border-color .16s;
  }
  .tab-btn:hover { background: rgba(255, 255, 255, .05); color: var(--steel-hi); }
  .tab-btn.active {
    background: linear-gradient(180deg, rgba(43, 143, 216, .35), rgba(12, 56, 102, .55));
    border-color: rgba(116, 214, 255, .6);
    color: var(--cyan-hi);
    text-shadow: 0 1px 2px rgba(0,0,0,.7);
  }
  .tab-btn img { width: 18px; height: 18px; object-fit: contain; flex-shrink: 0; }
  .tab-badge {
    font-family: var(--f-body); font-size: .72rem; font-weight: 700;
    padding: 1px 6px; border-radius: 999px;
    background: rgba(243, 200, 95, .2); border: 1px solid rgba(243, 200, 95, .6); color: var(--gold-hi);
  }
  .tab-badge.empty { display: none; }
  .tab-panel { display: none; }
  .tab-panel.active { display: block; }

  label { display: block; font-family: var(--f-ui); font-size: .88rem; letter-spacing: .3px; color: var(--dim); margin-bottom: 4px; }
  input[type="text"], input[type="number"], textarea, select {
    padding: 10px 12px; border-radius: 9px;
    border: 1px solid rgba(196, 203, 224, .28);
    background: rgba(6, 10, 28, .85); color: var(--text);
    font-size: .96rem;
  }
  input[type="text"]:focus, input[type="number"]:focus, textarea:focus, select:focus {
    outline: none; border-color: var(--cyan); box-shadow: 0 0 0 2px rgba(116, 214, 255, .2);
  }
  input[type="text"], textarea { width: 100%; }
  textarea { min-height: 98px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .88rem; }

  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); gap: 14px; }
  .stats {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(195px, 1fr));
    gap: 8px; margin-top: 10px;
  }
  .key-mats {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
    gap: 8px; margin-top: 10px;
  }
  .kmat {
    background: rgba(6, 10, 28, .72); border: 1px solid var(--line); border-radius: 9px;
    padding: 8px 10px; display: flex; flex-direction: column; gap: 7px;
  }
  .kmat-top { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .kmat-top img { width: 26px; height: 26px; object-fit: contain; flex-shrink: 0; }
  .kmat .k { font-family: var(--f-ui); font-size: .78rem; color: var(--dim); letter-spacing: .3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .kmat .v { font-size: .98rem; font-weight: 700; color: var(--gold-hi); }
  .kmat .km-bump { width: 100%; text-align: center; padding: 5px 8px; border-radius: 7px; font-size: .8rem; }
  .stat {
    background: rgba(6, 10, 28, .72); border: 1px solid var(--line); border-radius: 9px;
    padding: 7px 10px; display: flex; align-items: center; gap: 8px;
  }
  .stat img { width: 26px; height: 26px; object-fit: contain; flex-shrink: 0; }
  .stat .k { font-family: var(--f-ui); font-size: .76rem; color: var(--dim); letter-spacing: .3px; }
  .stat .v { font-size: .96rem; font-weight: 700; color: var(--gold-hi); }

  .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; align-items: center; }
  .chip {
    background: linear-gradient(180deg, rgba(33, 50, 117, .85), rgba(14, 24, 66, .95));
    color: var(--gold-hi); border: 1px solid rgba(196, 203, 224, .34);
    border-radius: 999px; padding: 5px 11px; font-size: .8rem; font-weight: 600; cursor: pointer;
  }
  .chip:hover { border-color: var(--cyan); color: var(--cyan-hi); }
  .chip:active { transform: scale(.97); }
  .chip.active { background: linear-gradient(180deg, #2b8fd8, #14548a); border-color: var(--cyan); color: #fff; }
  .chip.danger { border-color: rgba(255, 107, 107, .45); color: #fecaca; }
  .max-btn {
    border: 1px solid rgba(196, 203, 224, .34); border-radius: 8px;
    background: rgba(10, 18, 52, .85); color: var(--gold-hi);
    padding: 6px 12px; font-size: .82rem; font-weight: 700; cursor: pointer; flex-shrink: 0;
  }
  .max-btn.queued { background: #166534; border-color: #4ade80; color: #dcfce7; }
  .max-btn.done { background: rgba(22, 101, 52, .25); border-color: rgba(111, 220, 140, .4); color: #86efac; cursor: default; }
  .inv-qty { width: 96px; padding: 6px 8px; text-align: right; font-size: .9rem; }
  .inv-row.dirty { border-color: var(--cyan); background: rgba(12, 56, 102, .32); }
  .inv-group-hdr {
    font-family: var(--f-ui); font-size: .9rem; font-weight: 700; letter-spacing: .5px;
    color: var(--gold); text-transform: uppercase;
    padding: 8px 4px 4px; margin: 8px 0 6px;
    border-bottom: 1px solid rgba(243, 200, 95, .3);
  }
  .inv-group-hdr:first-child { margin-top: 0; }
  .mini-tags { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 3px; }
  .mtag {
    font-size: .72rem; padding: 1px 6px; border-radius: 6px;
    background: rgba(33, 50, 117, .55); border: 1px solid var(--line); color: var(--dim);
  }
  .mtag.gold { border-color: rgba(243, 200, 95, .55); color: var(--gold-hi); }
  .mtag.cyan { border-color: rgba(116, 214, 255, .6); color: var(--cyan-hi); background: rgba(12, 56, 102, .55); }
  .mtag.green { border-color: rgba(111, 220, 140, .5); color: #bbf7d0; }
  .esper-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 9px; }
  .roster-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 9px; }
  .item-card.story-unit {
    border-color: rgba(243, 200, 95, .82);
    box-shadow: inset 0 0 0 1px rgba(243, 200, 95, .28), 0 0 12px rgba(243, 200, 95, .14);
    background: linear-gradient(135deg, rgba(84, 58, 16, .42), rgba(6, 10, 28, .84));
  }
  .item-card.story-unit .sicon { border-color: rgba(243, 200, 95, .8); }

  .btn {
    border: 1px solid rgba(255, 241, 196, .55); border-radius: 10px;
    background: linear-gradient(180deg, #d89b2d, #9b6412);
    color: #fff; font-family: var(--f-ui); font-size: .96rem; font-weight: 700; letter-spacing: .5px;
    padding: 9px 15px; cursor: pointer; text-shadow: 0 1px 2px rgba(0,0,0,.6);
    box-shadow: 0 3px 10px rgba(0,0,0,.35);
  }
  .btn:hover:not(:disabled) { filter: brightness(1.08); }
  .btn.cyan {
    background: linear-gradient(180deg, #2b8fd8, #14548a);
    border-color: rgba(116, 214, 255, .65);
  }
  .btn.ghost {
    background: rgba(10, 18, 52, .85);
    border-color: var(--line); color: var(--dim);
  }
  .btn:disabled { opacity: .4; cursor: not-allowed; }

  .toggle-row { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 12px; padding-top: 10px; border-top: 1px solid var(--line); }
  .toggle { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; color: var(--text); font-family: var(--f-body); font-size: .9rem; margin: 0; }
  .toggle input { width: 18px; height: 18px; accent-color: var(--cyan); }

  /* Clash & Preset cards */
  .item-card {
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    padding: 10px 12px; border-radius: 10px;
    background: rgba(6, 10, 28, .72); border: 1px solid var(--line);
    margin-bottom: 9px;
  }
  .cow-banner {
    width: 152px; height: 52px; object-fit: cover; border-radius: 7px;
    border: 1px solid rgba(243, 200, 95, .4); flex-shrink: 0;
  }
  .pname { font-weight: 700; color: var(--steel-hi); font-size: .96rem; }
  .psub { font-size: .82rem; color: var(--dim); }
  .cow-lv99 {
    display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: 999px;
    background: rgba(243, 200, 95, .18); border: 1px solid var(--gold); color: var(--gold-hi);
    font-family: var(--f-ui); font-size: .74rem; font-weight: 700;
  }
  .cow-seg {
    display: inline-flex; border: 1px solid rgba(196, 203, 224, .32); border-radius: 9px;
    overflow: hidden; background: #080e26; flex-shrink: 0;
  }
  .cow-seg button {
    border: 0; background: transparent; color: var(--dim);
    padding: 7px 11px; font-size: .82rem; font-weight: 600; cursor: pointer;
    border-right: 1px solid rgba(196, 203, 224, .2);
  }
  .cow-seg button:last-child { border-right: 0; }
  .cow-seg button.active[data-act=""] { background: #1e2d6b; color: var(--steel-hi); }
  .cow-seg button.active[data-act="end"] { background: #166534; color: #dcfce7; }
  .cow-seg button.active[data-act="reset"] { background: #9f1239; color: #ffe4e6; }

  .item-card details { margin-top: 4px; }
  .item-card details summary { font-size: .8rem; color: var(--cyan); cursor: pointer; }
  .preset-items {
    margin: 6px 0 0; padding: 0; list-style: none;
    display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 4px 10px;
    font-size: .8rem; color: var(--dim);
  }
  .preset-items li { display: flex; align-items: center; gap: 6px; }
  .preset-items img { width: 22px; height: 22px; object-fit: contain; border-radius: 4px; }

  /* Search results with real FFBE icons */
  .search-results { margin-top: 8px; max-height: 300px; overflow-y: auto; border-radius: 9px; }
  .srow {
    display: flex; justify-content: space-between; align-items: center; gap: 10px;
    padding: 7px 10px; border-bottom: 1px solid var(--line);
    background: rgba(6, 10, 28, .65); font-size: .88rem;
  }
  .srow-left { display: flex; align-items: center; gap: 10px; min-width: 0; }
  .sicon {
    width: 36px; height: 36px; object-fit: contain; border-radius: 6px;
    background: rgba(33, 50, 117, .45); border: 1px solid var(--line); flex-shrink: 0;
  }
  .sicon.frag-pad { object-fit: cover; padding: 0; }
  .sicon-fallback {
    width: 36px; height: 36px; border-radius: 6px; flex-shrink: 0;
    background: rgba(33, 50, 117, .45); border: 1px solid var(--line);
    display: flex; align-items: center; justify-content: center;
    font-family: var(--f-ui); font-size: .72rem; color: var(--dim);
  }
  .owned-badge {
    display: inline-block; margin-left: 6px; padding: 1px 7px; border-radius: 999px;
    background: rgba(22, 101, 52, .35); border: 1px solid rgba(111, 220, 140, .55);
    color: #bbf7d0; font-size: .75rem; font-weight: 600;
  }
  .srow button {
    background: linear-gradient(180deg, #2b8fd8, #14548a); color: #fff;
    border: 1px solid rgba(116, 214, 255, .6);
    border-radius: 8px; padding: 6px 12px; cursor: pointer; font-weight: 700; flex-shrink: 0;
  }

  .adb-bar {
    display: none; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
    background: rgba(18, 52, 34, .75); border: 1px solid rgba(111, 220, 140, .45);
    border-radius: 10px; padding: 8px 12px; margin-bottom: 10px; font-size: .88rem; color: #bbf7d0;
  }
  .review {
    background: rgba(6, 10, 28, .82); border: 1px solid rgba(243, 200, 95, .42);
    border-radius: 10px; padding: 10px 14px; margin-bottom: 12px; font-size: .86rem; color: var(--dim);
  }
  .review strong { color: var(--gold-hi); font-family: var(--f-ui); letter-spacing: .3px; }
  .review ul { margin: 5px 0 0 18px; padding: 0; color: var(--text); }
  .msg { margin-bottom: 12px; padding: 10px 12px; border-radius: 10px; font-size: .9rem; display: none; white-space: pre-line; }
  .msg.ok { display: block; background: rgba(15, 46, 31, .9); border: 1px solid #22c55e; color: #bbf7d0; }
  .msg.err { display: block; background: rgba(59, 13, 23, .92); border: 1px solid #f43f5e; color: #fecdd3; }
  .inline-form { display: flex; gap: 8px; margin-top: 8px; flex-wrap: wrap; align-items: center; }
  input[type="file"] {
    width: 100%; padding: 10px; background: rgba(6, 10, 28, .75);
    border: 1px dashed rgba(116, 214, 255, .45); border-radius: 10px; color: var(--text);
  }
  .count { font-family: var(--f-ui); font-size: .84rem; color: var(--dim); font-weight: 500; }
  .back-top {
    position: fixed; right: 16px; bottom: 18px; z-index: 30;
    border: 1px solid rgba(243, 200, 95, .75); border-radius: 999px;
    background: linear-gradient(180deg, rgba(33, 50, 117, .96), rgba(10, 18, 52, .98));
    color: var(--gold-hi); font-family: var(--f-ui); font-size: .92rem; font-weight: 700; letter-spacing: .4px;
    padding: 10px 16px; cursor: pointer;
    box-shadow: 0 4px 16px rgba(0, 0, 0, .6), 0 0 10px rgba(116, 214, 255, .2);
    opacity: 0; pointer-events: none; transform: translateY(10px);
    transition: opacity .18s, transform .18s;
  }
  .back-top.show { opacity: 1; pointer-events: auto; transform: translateY(0); }
  .back-top:active { transform: scale(.96); }
</style>
</head>
<body>
<header class="hero">
  <div class="hero-in">
    <div class="brand">
      <img src="/brand/editor_crest.png" alt="" onerror="this.style.display='none'">
      <div>
        <h1>Exvius Custom</h1>
        <div class="sub">Save Editor &bull; Local Wi-Fi &amp; USB</div>
      </div>
    </div>
    <span id="indexBadge" class="count"></span>
  </div>
</header>

<div class="sticky-bar">
  <div class="sticky-in">
    <div class="save-pill">
      <span class="slot" id="barSlot">No save loaded</span>
      <span class="curr-badge" id="barGil" style="display:none"><img src="/assets/img/gil.webp" alt="" onerror="this.style.display='none'"><span>0</span></span>
      <span class="curr-badge lapis" id="barLapis" style="display:none"><img src="/assets/img/lapis.webp" alt="" onerror="this.style.display='none'"><span>0</span></span>
    </div>
    <div class="action-group">
      <button type="button" id="toggleLoaderBtn" class="btn ghost" style="display:none">Change Save</button>
      <button type="button" id="clearAllBtn" class="btn ghost" style="display:none">Clear Edits</button>
      <button type="button" id="adbPushBtn" class="btn cyan" style="display:none" disabled>Push USB</button>
      <button type="button" id="downloadBtn" class="btn" disabled>Download Save <span id="pendingBadge" class="tab-badge empty">0</span></button>
    </div>
  </div>
</div>

<div class="wrap">
  <div id="statusMsg" class="msg"></div>
  <div id="reviewBox" class="review" style="display:none"></div>

  <div class="win" id="loaderCard">
    <h2>Load Exported Save (.zip)</h2>
    <div id="adbBar" class="adb-bar">
      <span id="adbLabel">USB tablet detected</span>
      <button type="button" id="adbPullBtn" class="btn cyan" style="padding:7px 12px;font-size:.86rem">Pull Latest from Tablet</button>
    </div>
    <input id="fileInput" type="file" accept=".zip,application/zip">
  </div>

  <nav class="tabs" role="tablist">
    <button type="button" class="tab-btn active" data-tab="currencies"><img src="/assets/img/lapis.webp" alt="" onerror="this.style.display='none'">Currencies <span id="badgeCurr" class="tab-badge empty"></span></button>
    <button type="button" class="tab-btn" data-tab="roster"><img src="/assets/units/icon-100000102.png" alt="" onerror="this.style.display='none'">Roster <span id="badgeRoster" class="tab-badge empty"></span></button>
    <button type="button" class="tab-btn" data-tab="espers"><img src="/assets/espers/face-1-1.webp" alt="" onerror="this.style.display='none'">Espers &amp; VCs <span id="badgeEspers" class="tab-badge empty"></span></button>
    <button type="button" class="tab-btn" data-tab="inventory"><img src="/assets/img/icon-transcension-pearl.webp" alt="" onerror="this.style.display='none'">Inventory <span id="badgeInv" class="tab-badge empty"></span></button>
    <button type="button" class="tab-btn" data-tab="clash"><img src="/assets/icons/i1209001426.webp" alt="" onerror="this.style.display='none'">Clash <span id="badgeCow" class="tab-badge empty"></span></button>
    <button type="button" class="tab-btn" data-tab="grants"><img src="/assets/icons/i235037700.webp" alt="" onerror="this.style.display='none'">Grants <span id="badgeGrants" class="tab-badge empty"></span></button>
  </nav>

  <!-- TAB 1: Currencies & Refills -->
  <section class="tab-panel active" id="tab-currencies">
    <div class="win" id="overviewWin" style="display:none">
      <h2>Save Overview</h2>
      <div id="statsBox" class="stats" style="margin-top:0"></div>
      <div id="keyItemsBox" class="key-mats"></div>
    </div>
    <div class="win">
      <h2>Currencies, Refills &amp; Slot Label <span class="count">Leave blank to keep current</span></h2>
      <div class="grid">
        <div>
          <label for="gil">Gil (max 1,000,000,000)</label>
          <div style="display:flex;gap:6px">
            <select id="gilMode" onchange="updatePreview()" style="padding:10px 8px;color:var(--gold);font-weight:700">
              <option value="add">Add (+)</option>
              <option value="set">Set (=)</option>
            </select>
            <input id="gil" type="text" oninput="updatePreview()" placeholder="e.g. 50,000,000">
          </div>
          <div id="gilPreview" style="font-size:.82rem;color:var(--cyan);margin-top:4px;min-height:1.1em"></div>
          <div class="chips">
            <button type="button" class="chip" onclick="setVal('gil','100,000,000','add')">+100M</button>
            <button type="button" class="chip" onclick="setVal('gil','700,000,000','set')">Set 700M</button>
            <button type="button" class="chip" onclick="setVal('gil','950,000,000','set')">Set 950M</button>
          </div>
        </div>
        <div>
          <label for="lapis">Lapis (max 999,999,999)</label>
          <div style="display:flex;gap:6px">
            <select id="lapisMode" onchange="updatePreview()" style="padding:10px 8px;color:var(--cyan);font-weight:700">
              <option value="add">Add (+)</option>
              <option value="set">Set (=)</option>
            </select>
            <input id="lapis" type="text" oninput="updatePreview()" placeholder="e.g. 50,000">
          </div>
          <div id="lapisPreview" style="font-size:.82rem;color:var(--cyan);margin-top:4px;min-height:1.1em"></div>
          <div class="chips">
            <button type="button" class="chip" onclick="setVal('lapis','50,000','add')">+50k</button>
            <button type="button" class="chip" onclick="setVal('lapis','250,000','add')">+250k</button>
            <button type="button" class="chip" onclick="setVal('lapis','750,000','set')">Set 750k</button>
          </div>
        </div>
        <div>
          <label for="profileName">Save Slot Label</label>
          <input id="profileName" type="text" oninput="updateReview()" placeholder="Keep current">
        </div>
        <div>
          <label for="playerName">In-Game Player Name</label>
          <input id="playerName" type="text" oninput="updateReview()" placeholder="Keep current">
        </div>
        <div>
          <label for="rankLevel">Player Rank (1–500)</label>
          <input id="rankLevel" type="number" min="1" max="500" oninput="updateReview()" placeholder="Keep current" style="width:100%">
        </div>
      </div>
      <div class="toggle-row">
        <label class="toggle"><input type="checkbox" id="refillNrg" onchange="updateReview()"> Top up NRG (min 300)</label>
        <label class="toggle"><input type="checkbox" id="backupOrig" checked> Auto-backup original to MacBook</label>
      </div>
    </div>
  </section>

  <!-- TAB 2: Roster / Unit Maxer -->
  <section class="tab-panel" id="tab-roster">
    <div class="win">
      <h2>Roster &amp; Unit Maxer <span id="rosterCount" class="count">Load a save to manage units</span></h2>
      <div class="chips" style="margin-bottom:10px">
        <button type="button" class="chip rfilter" data-rf="party">In Parties</button>
        <button type="button" class="chip rfilter" data-rf="nvplus">NV+ Only</button>
        <button type="button" class="chip active rfilter" data-rf="nv">NV / NV+</button>
        <button type="button" class="chip rfilter" data-rf="notmax">Not Maxed</button>
        <button type="button" class="chip rfilter" data-rf="active">All Active</button>
        <button type="button" class="chip rfilter" data-rf="reserves">Reserves</button>
        <button type="button" id="rosterGroupBtn" class="chip active">Group dupes</button>
        <button type="button" id="maxAllNvBtn" class="chip" style="margin-left:auto;border-color:var(--gold)">Max All Active NV/NV+</button>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px">
        <input id="rosterSearch" type="text" style="flex:1;min-width:190px" placeholder="Filter owned units by name or ID...">
        <select id="rosterSort" style="padding:10px">
          <option value="default">Sort: Parties + NV+ / Lv</option>
          <option value="level">Sort: Highest Lv</option>
          <option value="ex">Sort: Highest EX</option>
          <option value="name">Sort: Name A–Z</option>
        </select>
      </div>
      <div id="rosterList" class="roster-grid"><div class="psub">Load a save to see your units.</div></div>
      <div id="rosterMoreWrap" style="text-align:center;margin-top:10px;display:none">
        <button type="button" id="rosterMoreBtn" class="chip" style="padding:8px 18px">Show 60 more</button>
      </div>
    </div>
  </section>

  <!-- TAB 3: Espers & Vision Cards -->
  <section class="tab-panel" id="tab-espers">
    <div class="win">
      <h2>Espers <span id="esperCount" class="count">Load a save to manage Espers</span></h2>
      <div class="chips" style="margin-bottom:10px">
        <button type="button" id="maxAllEspersBtn" class="chip" style="border-color:var(--gold)">Max All Espers (3★ Lv.60 + 999 SP)</button>
      </div>
      <div id="esperList" class="esper-grid"><div class="psub">Load a save to see your Espers.</div></div>
    </div>
    <div class="win">
      <h2>Vision Cards <span id="vcCount" class="count">Load a save to manage VCs</span></h2>
      <div class="chips" style="margin-bottom:10px">
        <button type="button" id="vcGroupBtn" class="chip active">Group dupes</button>
        <button type="button" id="maxAllVcsBtn" class="chip" style="margin-left:auto;border-color:var(--gold)">Max All Vision Cards to Lv.10</button>
      </div>
      <input id="vcSearch" type="text" placeholder="Filter owned Vision Cards by name or ID..." style="margin-bottom:10px">
      <div id="vcList" class="roster-grid"><div class="psub">Load a save to see your Vision Cards.</div></div>
      <div id="vcMoreWrap" style="text-align:center;margin-top:10px;display:none">
        <button type="button" id="vcMoreBtn" class="chip" style="padding:8px 18px">Show 60 more</button>
      </div>
    </div>
  </section>

  <!-- TAB 4: Direct Inventory Editor -->
  <section class="tab-panel" id="tab-inventory">
    <div class="win">
      <h2>Direct Inventory Editor <span id="invCount" class="count">Load a save to edit item counts</span></h2>
      <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px">
        <select id="invType" style="padding:10px">
          <option value="">All categories</option>
          <option value="Tickets">Tickets</option>
          <option value="Fragments">Fragments</option>
          <option value="Awakening">Awakening (Pearls / Crowns / Forticite)</option>
          <option value="Supercite &amp; Magicite">Supercite &amp; Magicite</option>
          <option value="Crysts">Crysts (Purecryst / Giancryst...)</option>
          <option value="Event &amp; Currency">Event &amp; Currency</option>
          <option value="Materials">Materials</option>
          <option value="Items">Other Items</option>
          <option value="Equipment">Equipment</option>
          <option value="Abilities / Materia">Abilities / Materia</option>
        </select>
        <select id="invSort" style="padding:10px">
          <option value="smart">Sort: Smart Family</option>
          <option value="series">Sort: Game / Series</option>
          <option value="count">Sort: Highest Count</option>
          <option value="name">Sort: Name A–Z</option>
        </select>
        <input id="invSearch" type="text" style="flex:1;min-width:190px" placeholder="Search owned items, tickets, fragments, pearls, gear...">
      </div>
      <div id="invList"><div class="psub">Load a save to edit existing inventory counts directly.</div></div>
      <div id="invMoreWrap" style="text-align:center;margin-top:10px;display:none">
        <button type="button" id="invMoreBtn" class="chip" style="padding:8px 18px">Show 60 more</button>
      </div>
    </div>
  </section>

  <!-- TAB 5: Clash of Wills -->
  <section class="tab-panel" id="tab-clash">
    <div class="win">
      <h2>Clash of Wills Seasons <span id="cowCount" class="count">Load a save to see seasons</span></h2>
      <div style="font-size:.84rem;color:var(--dim);margin-bottom:10px">
        <strong>End &amp; Claim</strong> pays the boss's original ranking rewards once and resets it to Lv.1. <strong>Reset</strong> resets to Lv.1 with no payout. Don't play between exporting and importing.
      </div>
      <div class="chips" style="margin-bottom:10px">
        <button type="button" id="cowEndAll99" class="chip" hidden>End all Lv.99</button>
        <button type="button" id="cowClearAll" class="chip" hidden>Clear CoW actions</button>
      </div>
      <div id="cowList"><div class="psub">No active Clash of Wills seasons loaded yet.</div></div>
    </div>
  </section>

  <!-- TAB 6: Presets & Custom Grants -->
  <section class="tab-panel" id="tab-grants">
    <details class="win" id="presetsCard">
      <summary style="cursor:pointer;list-style:none">
        <h2 style="margin:0">Grant Presets <span id="presetsCount" class="count"></span></h2>
      </summary>
      <div class="chips" style="margin:10px 0">
        <button type="button" id="presetsClear" class="chip" hidden>Clear preset selection</button>
      </div>
      <div id="presetsList">Loading presets...</div>
    </details>

    <div class="win">
      <h2>Custom Grants &amp; Quick ID Lookup</h2>
      <label for="searchInput">Search Units, Items, Equipment, Abilities/Materia &amp; Vision Cards</label>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <select id="searchType" style="padding:10px 10px;font-size:.94rem">
          <option value="">All types</option>
          <option value="10">Units (10)</option>
          <option value="20">Items (20)</option>
          <option value="21">Equipment (21)</option>
          <option value="22">Abilities / Materia (22)</option>
          <option value="27">Vision Cards (27)</option>
        </select>
        <input id="searchInput" type="text" style="flex:1;min-width:190px" placeholder="Type name or ID, e.g. Transcension Pearl, Rhus...">
        <input id="addQty" type="number" min="1" value="1" title="Quantity" style="width:82px;text-align:center" aria-label="Quantity">
        <input id="addLvl" type="number" min="1" placeholder="Lv" title="Optional level (Units/VCs)" style="width:72px;text-align:center" aria-label="Level">
      </div>
      <div class="chips">
        <span style="font-size:.78rem;color:var(--dim)">Quick qty:</span>
        <button type="button" class="chip" onclick="setQty(1)">x1</button>
        <button type="button" class="chip" onclick="setQty(10)">x10</button>
        <button type="button" class="chip" onclick="setQty(50)">x50</button>
        <button type="button" class="chip" onclick="setQty(100)">x100</button>
        <button type="button" class="chip" onclick="setQty(350)">x350 (EX+3 frags)</button>
      </div>
      <div id="searchResults" class="search-results"></div>
      <label for="customGrants" style="margin-top:12px">Grant Codes — <code>TYPE:ID:COUNT[:LEVEL]</code> (10=Unit, 20=Item, 21=Equip, 22=Ability/Materia, 27=VC)</label>
      <textarea id="customGrants" oninput="updateReview()" placeholder="Example:&#10;10:810004907:1&#10;20:235037700:50&#10;21:302016500:1&#10;22:1500000277:1"></textarea>
      <div class="inline-form">
        <input id="newPresetName" type="text" style="flex:1;min-width:180px" placeholder="Save custom grants as reusable preset...">
        <button type="button" id="savePresetBtn" class="chip" style="padding:10px 14px">Save as Preset</button>
      </div>
    </div>
  </section>
</div>

<button type="button" id="backTopBtn" class="back-top" aria-label="Back to top">&uarr; Top</button>

<script>
let uploadedBase64 = null;
let uploadedName = "exvius-custom-save.zip";
let currentGil = null;
let currentLapis = null;
let ownedMap = {};
let adbConnected = false;
let rosterData = [];
let rosterFilter = "nv";
let rosterGroupDupes = true;
let rosterLimit = 60;
let rosterMaxIds = new Set();
let rosterMaxAllNv = false;
let beastsData = [];
let esperMaxIds = new Set();
let esperMaxAll = false;
let vcsData = [];
let vcGroupDupes = true;
let vcLimit = 60;
let vcMaxIds = new Set();
let vcMaxAll = false;
let keyItemsData = [];
let invData = [];
let invLimit = 60;
let invEdits = {};

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

// Tab switching
document.querySelector(".tabs").addEventListener("click", (e) => {
  const btn = e.target.closest(".tab-btn");
  if (!btn) return;
  document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b === btn));
  document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === "tab-" + btn.dataset.tab));
});

function setQty(n) { document.getElementById("addQty").value = String(n); }

function setVal(id, v, mode) {
  document.getElementById(id).value = v;
  if (mode) document.getElementById(id + "Mode").value = mode;
  updatePreview();
}

function computePreview(raw, cur, maxVal, mode) {
  const s = (raw || "").trim().replace(/[,_]/g, "");
  if (!s || cur === null) return "";
  const n = Number(s);
  if (!Number.isFinite(n)) return "Invalid number";
  const isRel = s.startsWith("+") || s.startsWith("-") || mode === "add";
  const res = isRel ? cur + n : n;
  const warn = (res < 0 || res > maxVal) ? " (out of range!)" : "";
  return cur.toLocaleString() + " → " + res.toLocaleString() + warn;
}

function updatePreview() {
  document.getElementById("gilPreview").textContent = computePreview(
    document.getElementById("gil").value, currentGil, 1000000000, document.getElementById("gilMode").value
  );
  document.getElementById("lapisPreview").textContent = computePreview(
    document.getElementById("lapis").value, currentLapis, 999999999, document.getElementById("lapisMode").value
  );
  updateReview();
}

function setBadge(id, text) {
  const el = document.getElementById(id);
  el.textContent = text;
  el.classList.toggle("empty", !text);
}

function updateReview() {
  const box = document.getElementById("reviewBox");
  const clearBtn = document.getElementById("clearAllBtn");
  const items = [];
  let currCount = 0;

  const gp = document.getElementById("gilPreview").textContent;
  if (gp) { items.push("Gil: " + gp); currCount++; }
  const lp = document.getElementById("lapisPreview").textContent;
  if (lp) { items.push("Lapis: " + lp); currCount++; }
  if (document.getElementById("refillNrg").checked) { items.push("Top up NRG (min 300)"); currCount++; }
  const prof = document.getElementById("profileName").value.trim();
  if (prof) { items.push("Slot label → " + prof); currCount++; }
  const pname = document.getElementById("playerName").value.trim();
  if (pname) { items.push("Player name → " + pname); currCount++; }
  const rlv = document.getElementById("rankLevel").value.trim();
  if (rlv) { items.push("Player Rank → " + rlv); currCount++; }

  let rosterCnt = 0;
  if (rosterMaxAllNv) { items.push("Max ALL active NV/NV+ units (Lv/EX+3/LB/Pots/Doors/TMR+STMR)"); rosterCnt++; }
  else if (rosterMaxIds.size) { items.push(`Max ${rosterMaxIds.size} selected unit(s)`); rosterCnt = rosterMaxIds.size; }

  let evCnt = 0;
  if (esperMaxAll) { items.push("Max ALL Espers (3★ Lv.60 + 999 SP)"); evCnt++; }
  else if (esperMaxIds.size) { items.push(`Max ${esperMaxIds.size} Esper(s)`); evCnt += esperMaxIds.size; }
  if (vcMaxAll) { items.push("Max ALL Vision Cards to Lv.10"); evCnt++; }
  else if (vcMaxIds.size) { items.push(`Max ${vcMaxIds.size} Vision Card(s) to Lv.10`); evCnt += vcMaxIds.size; }

  const invEditCount = Object.keys(invEdits).length;
  if (invEditCount) items.push(`Edit ${invEditCount} inventory stack count(s)`);

  let cowPicked = 0;
  document.querySelectorAll(".cow-seg").forEach(el => {
    const val = el.dataset.value || "";
    if (val) {
      cowPicked++;
      items.push(`Clash (${el.dataset.boss}): ${val === "end" ? "End & claim rewards" : "Reset to Lv.1"}`);
    }
  });

  const pickedPresets = [...document.querySelectorAll('input[name="preset"]:checked')].map(el => el.dataset.name);
  if (pickedPresets.length) items.push("Presets: " + pickedPresets.join(", "));

  const grantLines = document.getElementById("customGrants").value.split(/\r?\n/)
    .map(l => l.split("#")[0].trim()).filter(Boolean);
  if (grantLines.length) items.push(`Custom grants: ${grantLines.length} line(s)`);

  setBadge("badgeCurr", currCount ? String(currCount) : "");
  setBadge("badgeRoster", rosterMaxAllNv ? "ALL" : (rosterCnt ? String(rosterCnt) : ""));
  setBadge("badgeEspers", evCnt ? String(evCnt) : "");
  setBadge("badgeInv", invEditCount ? String(invEditCount) : "");
  setBadge("badgeGrants", (pickedPresets.length + grantLines.length) ? String(pickedPresets.length + grantLines.length) : "");
  setBadge("pendingBadge", items.length ? String(items.length) : "");

  const lv99Count = [...document.querySelectorAll(".cow-seg")].filter(el => Number(el.dataset.cleared) >= 99 && el.dataset.hasRank === "1").length;
  setBadge("badgeCow", cowPicked ? `${cowPicked} set` : (lv99Count ? `${lv99Count} Lv.99` : ""));

  clearBtn.style.display = items.length ? "inline-block" : "none";
  if (!uploadedBase64 || !items.length) {
    box.style.display = "none";
    return;
  }
  box.style.display = "block";
  box.innerHTML = `<strong>Pending changes (${items.length}):</strong><ul>` + items.map(x => `<li>${esc(x)}</li>`).join("") + "</ul>";
}

document.getElementById("clearAllBtn").addEventListener("click", () => {
  ["gil", "lapis", "profileName", "playerName", "rankLevel", "customGrants"].forEach(id => { document.getElementById(id).value = ""; });
  document.getElementById("refillNrg").checked = false;
  rosterMaxIds.clear(); rosterMaxAllNv = false;
  esperMaxIds.clear(); esperMaxAll = false;
  vcMaxIds.clear(); vcMaxAll = false;
  invEdits = {};
  document.querySelectorAll('input[name="preset"]:checked').forEach(el => { el.checked = false; });
  document.querySelectorAll(".cow-seg").forEach(seg => setCowSegValue(seg, ""));
  renderKeyItems();
  renderRoster(); renderEspers(); renderVcs(); renderInventory();
  updatePresetSummary();
  updateCowSummary();
  updatePreview();
});

function showMsg(text, ok) {
  const el = document.getElementById("statusMsg");
  el.textContent = text;
  el.className = "msg " + (ok ? "ok" : "err");
}

function updatePresetSummary() {
  const all = [...document.querySelectorAll('input[name="preset"]')];
  const picked = all.filter(el => el.checked);
  document.getElementById("presetsCount").textContent = `${all.length} available · ${picked.length} selected`;
  document.getElementById("presetsClear").hidden = !picked.length;
  updateReview();
}

document.getElementById("presetsList").addEventListener("change", updatePresetSummary);
document.getElementById("presetsClear").addEventListener("click", () => {
  document.querySelectorAll('input[name="preset"]:checked').forEach(el => { el.checked = false; });
  updatePresetSummary();
});
document.getElementById("presetsList").addEventListener("click", async (e) => {
  const del = e.target.closest(".del-preset-btn");
  if (!del) return;
  const fname = del.dataset.file;
  if (!confirm(`Delete preset "${fname}" from mods/presets/?`)) return;
  try {
    const res = await fetch("/api/presets/delete", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file: fname }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Could not delete preset");
    renderPresets(data.presets);
    showMsg(`Deleted preset ${fname}.`, true);
  } catch (err) {
    showMsg("Delete preset error: " + err.message, false);
  }
});

function renderPresets(presets) {
  const box = document.getElementById("presetsList");
  if (!presets.length) {
    box.innerHTML = '<div class="psub">No presets found in mods/presets/.</div>';
    updatePresetSummary();
    return;
  }
  box.innerHTML = presets.map(p => {
    const detailsHtml = (p.details && p.details.length)
      ? `<details><summary>Preview ${p.details.length} entries</summary><ul class="preset-items">${p.details.map(d => `<li>${d.icon ? `<img src="${esc(d.icon)}" alt="" loading="lazy" onerror="this.style.display='none'">` : ""}<span>${esc(d.text)}</span></li>`).join("")}</ul></details>`
      : "";
    return `
      <div class="item-card" style="align-items:flex-start">
        <label style="display:flex;gap:10px;flex:1;margin:0;cursor:pointer;font-family:var(--f-body)">
          <input type="checkbox" name="preset" value="${esc(p.file)}" data-name="${esc(p.name)}" style="width:20px;height:20px;margin-top:2px;accent-color:var(--cyan);flex-shrink:0">
          <div style="flex:1">
            <div class="pname">${esc(p.name)} <span style="color:var(--dim);font-weight:400;font-size:.82rem">(${esc(p.file)})</span></div>
            <div class="psub">${esc(p.summary)}</div>
            ${detailsHtml}
          </div>
        </label>
        <button type="button" class="chip danger del-preset-btn" data-file="${esc(p.file)}" title="Delete preset">Delete</button>
      </div>`;
  }).join("");
  updatePresetSummary();
}

async function loadPresets() {
  const res = await fetch("/api/presets");
  renderPresets(await res.json());
}

async function loadMeta() {
  try {
    const res = await fetch("/api/meta");
    const m = await res.json();
    const badge = document.getElementById("indexBadge");
    if (m.count > 0) {
      badge.textContent = `${m.count.toLocaleString()} names · ${(m.icons_count || 0).toLocaleString()} icons`;
    } else {
      badge.textContent = "0 names cached — run with --refresh-names <content-pack.zip>";
      badge.style.color = "#fda4af";
    }
  } catch (_) {}
}

async function checkAdb() {
  try {
    const res = await fetch("/api/adb/status");
    const st = await res.json();
    adbConnected = !!st.connected;
    const bar = document.getElementById("adbBar");
    const pushBtn = document.getElementById("adbPushBtn");
    if (adbConnected) {
      bar.style.display = "flex";
      document.getElementById("adbLabel").textContent = `USB tablet connected (${st.device})`;
      pushBtn.style.display = "inline-block";
      pushBtn.disabled = !uploadedBase64;
    } else {
      bar.style.display = "none";
      pushBtn.style.display = "none";
    }
  } catch (_) {}
}

function updateCowSummary() {
  const segs = [...document.querySelectorAll(".cow-seg")];
  const lv99 = segs.filter(el => Number(el.dataset.cleared) >= 99 && el.dataset.hasRank === "1").length;
  const picked = segs.filter(el => el.dataset.value);
  const parts = [`${segs.length} in progress`];
  if (lv99) parts.push(`${lv99} at Lv.99 ready to claim`);
  document.getElementById("cowCount").textContent = segs.length ? parts.join(" · ") : "No active seasons";
  document.getElementById("cowEndAll99").hidden = lv99 === 0;
  document.getElementById("cowClearAll").hidden = picked.length === 0;
  updateReview();
}

function setCowSegValue(seg, val) {
  seg.dataset.value = val;
  seg.querySelectorAll("button").forEach(b => b.classList.toggle("active", b.dataset.act === val));
}

document.getElementById("cowList").addEventListener("click", (e) => {
  const btn = e.target.closest(".cow-seg button");
  if (!btn) return;
  setCowSegValue(btn.closest(".cow-seg"), btn.dataset.act);
  updateCowSummary();
});
document.getElementById("cowEndAll99").addEventListener("click", () => {
  document.querySelectorAll(".cow-seg").forEach(seg => {
    if (Number(seg.dataset.cleared) >= 99 && seg.dataset.hasRank === "1") setCowSegValue(seg, "end");
  });
  updateCowSummary();
});
document.getElementById("cowClearAll").addEventListener("click", () => {
  document.querySelectorAll(".cow-seg").forEach(seg => setCowSegValue(seg, ""));
  updateCowSummary();
});

document.getElementById("toggleLoaderBtn").addEventListener("click", () => {
  const card = document.getElementById("loaderCard");
  card.style.display = card.style.display === "none" ? "block" : "none";
});

function populateInspect(data, label) {
  document.getElementById("loaderCard").style.display = "none";
  document.getElementById("toggleLoaderBtn").style.display = "inline-block";
  document.getElementById("overviewWin").style.display = "block";
  document.getElementById("barSlot").textContent = data.profile_name || label;
  const barGil = document.getElementById("barGil");
  barGil.style.display = "inline-flex";
  barGil.querySelector("span").textContent = Number(data.gil).toLocaleString();
  const barLapis = document.getElementById("barLapis");
  barLapis.style.display = "inline-flex";
  barLapis.querySelector("span").textContent = Number(data.lapis_free).toLocaleString();

  const sb = document.getElementById("statsBox");
  sb.style.display = "grid";
  sb.innerHTML = [
    ["Player", data.player_name || "Rain", ""],
    ["Rank / NRG", `${data.rank} (${data.nrg})`, ""],
    ["Gil", Number(data.gil).toLocaleString(), "/assets/img/gil.webp"],
    ["Lapis", Number(data.lapis_free).toLocaleString(), "/assets/img/lapis.webp"],
    ["Roster", data.roster_count, ""],
    ["Equip / VCs", `${data.equipment_count} / ${data.vision_cards_count}`, ""],
  ].map(([k, v, ic]) => `
    <div class="stat">
      ${ic ? `<img src="${ic}" alt="" onerror="this.style.display='none'">` : ""}
      <div><div class="k">${esc(k)}</div><div class="v">${esc(v)}</div></div>
    </div>`).join("");

  keyItemsData = data.key_items || [];
  renderKeyItems();

  ownedMap = data.owned || {};
  currentGil = Number(data.gil || 0);
  currentLapis = Number(data.lapis_free || 0);
  updatePreview();
  if (!document.getElementById("profileName").value && data.profile_name) {
    document.getElementById("profileName").placeholder = data.profile_name;
  }

  const cowList = document.getElementById("cowList");
  const seasons = data.cow_seasons || [];
  if (seasons.length) {
    cowList.innerHTML = seasons.map(s => {
      const lvBadge = s.cleared_level >= 99 ? '<span class="cow-lv99">Lv.99</span>' : "";
      const activeBadge = s.active ? ' <span style="color:var(--cyan);font-size:.78rem">[Last played]</span>' : "";
      const bannerHtml = s.banner ? `<img class="cow-banner" src="${esc(s.banner)}" alt="" loading="lazy" onerror="this.style.display='none'">` : "";
      const rewardsDetails = s.rank
        ? `<details><summary>Rank ${esc(s.rank)} rewards (${s.rewards.length} items)</summary><div class="psub" style="margin-top:4px">${esc(s.rewards.join(", "))}</div></details>`
        : "";
      return `
        <div class="item-card">
          ${bannerHtml}
          <div style="flex:1;min-width:210px">
            <div class="pname">${esc(s.boss)}${lvBadge}${activeBadge} <span style="color:var(--dim);font-weight:400;font-size:.84rem">${esc(s.name)}</span></div>
            <div class="psub">Lv. <strong>${esc(s.cleared_level)}</strong> cleared &middot; Best score ${Number(s.best_score).toLocaleString()}</div>
            ${rewardsDetails}
          </div>
          <div class="cow-seg" data-dungeon="${esc(s.dungeon_id)}" data-boss="${esc(s.boss)}" data-cleared="${esc(s.cleared_level)}" data-has-rank="${s.rank ? "1" : "0"}" data-value="">
            <button type="button" data-act="" class="active">Keep</button>
            ${s.rank ? '<button type="button" data-act="end">End &amp; Claim</button>' : ""}
            <button type="button" data-act="reset">Reset</button>
          </div>
        </div>`;
    }).join("");
  } else {
    cowList.innerHTML = '<div class="psub">No Clash of Wills seasons in progress in this save.</div>';
  }
  updateCowSummary();

  rosterData = data.roster || [];
  beastsData = data.beasts || [];
  vcsData = data.vision_cards || [];
  invData = data.inventory_list || [];
  rosterMaxIds.clear(); rosterMaxAllNv = false;
  esperMaxIds.clear(); esperMaxAll = false;
  vcMaxIds.clear(); vcMaxAll = false;
  invEdits = {};
  renderRoster();
  renderEspers();
  renderVcs();
  renderInventory();

  document.getElementById("downloadBtn").disabled = false;
  if (adbConnected) document.getElementById("adbPushBtn").disabled = false;
  runSearch();
  showMsg("Loaded " + label + " successfully.", true);
}

// ---- Key Mats Quick Top-Up ----
function renderKeyItems() {
  const kb = document.getElementById("keyItemsBox");
  if (!keyItemsData.length) { kb.style.display = "none"; return; }
  kb.style.display = "grid";
  kb.innerHTML = keyItemsData.map((it, idx) => {
    const edited = Object.prototype.hasOwnProperty.call(invEdits, it.primary_key);
    const delta = edited ? (invEdits[it.primary_key] - it.primary_count) : 0;
    const shown = it.count + delta;
    const btn = it.step > 0
      ? `<button type="button" class="chip km-bump" data-idx="${idx}">+${it.step.toLocaleString()}</button>`
      : "";
    return `
      <div class="kmat" style="${edited ? "border-color:var(--cyan)" : ""}">
        <div class="kmat-top">
          ${it.icon ? `<img src="${esc(it.icon)}" alt="" onerror="this.style.display='none'">` : ""}
          <div style="min-width:0"><div class="k">${esc(it.label)}</div><div class="v" style="${edited ? "color:var(--cyan-hi)" : ""}">${Number(shown).toLocaleString()}</div></div>
        </div>
        ${btn}
      </div>`;
  }).join("");
}

document.getElementById("keyItemsBox").addEventListener("click", (e) => {
  const btn = e.target.closest(".km-bump");
  if (!btn) return;
  const it = keyItemsData[Number(btn.dataset.idx)];
  if (!it || !it.step) return;
  const cur = Object.prototype.hasOwnProperty.call(invEdits, it.primary_key) ? invEdits[it.primary_key] : it.primary_count;
  invEdits[it.primary_key] = cur + it.step;
  renderKeyItems();
  renderInventory();
  updateReview();
});

// ---- Roster / Unit Maxer ----
function renderRoster() {
  const box = document.getElementById("rosterList");
  const moreWrap = document.getElementById("rosterMoreWrap");
  const btnAll = document.getElementById("maxAllNvBtn");
  btnAll.classList.toggle("active", rosterMaxAllNv);
  btnAll.textContent = rosterMaxAllNv ? "✓ Max All Active NV/NV+ (Queued)" : "Max All Active NV/NV+";
  document.getElementById("rosterGroupBtn").classList.toggle("active", rosterGroupDupes);
  if (!rosterData.length) {
    document.getElementById("rosterCount").textContent = "No units loaded";
    box.innerHTML = '<div class="psub">Load a save to see your units.</div>';
    moreWrap.style.display = "none";
    return;
  }
  const q = document.getElementById("rosterSearch").value.trim().toLowerCase();
  const sortMode = document.getElementById("rosterSort").value;
  let filtered = rosterData.filter(u => {
    if (rosterFilter === "party" && !u.in_party) return false;
    if (rosterFilter === "nvplus" && (!u.is_nv_plus || u.storage_state !== 0)) return false;
    if (rosterFilter === "nv" && (!u.is_nv || u.storage_state !== 0)) return false;
    if (rosterFilter === "notmax" && (u.is_maxed || u.storage_state !== 0)) return false;
    if (rosterFilter === "active" && u.storage_state !== 0) return false;
    if (rosterFilter === "reserves" && u.storage_state === 0) return false;
    if (q && !u.name.toLowerCase().includes(q) && !u.master_id.includes(q)) return false;
    return true;
  });

  if (rosterGroupDupes && rosterFilter !== "party") {
    const byMaster = new Map();
    for (const u of filtered) {
      const existing = byMaster.get(u.master_id);
      if (!existing) {
        byMaster.set(u.master_id, { ...u, _copies: 1 });
      } else {
        existing._copies += 1;
        if (u.in_party) existing.in_party = true;
      }
    }
    filtered = [...byMaster.values()];
  } else {
    filtered = filtered.map(u => ({ ...u, _copies: 1 }));
  }

  if (sortMode === "level") {
    filtered.sort((a, b) => (b.level - a.level) || (b.nv_ex_level - a.nv_ex_level) || a.name.localeCompare(b.name));
  } else if (sortMode === "ex") {
    filtered.sort((a, b) => (b.nv_ex_level - a.nv_ex_level) || (b.level - a.level) || a.name.localeCompare(b.name));
  } else if (sortMode === "name") {
    filtered.sort((a, b) => a.name.localeCompare(b.name) || (b.level - a.level));
  }

  document.getElementById("rosterCount").textContent = `${filtered.length.toLocaleString()} shown (${rosterData.length.toLocaleString()} total)`;
  const slice = filtered.slice(0, rosterLimit);
  box.innerHTML = slice.map(u => {
    const queued = rosterMaxIds.has(u.instance_id) || (rosterMaxAllNv && u.is_nv && u.storage_state === 0);
    const iconHtml = u.icon ? `<img class="sicon" src="${esc(u.icon)}" alt="" loading="lazy" onerror="this.style.display='none'">` : `<div class="sicon-fallback">Unit</div>`;
    const btnHtml = u.is_maxed
      ? `<button type="button" class="max-btn done" disabled>Maxed</button>`
      : `<button type="button" class="max-btn rmax-btn ${queued ? "queued" : ""}" data-uid="${esc(u.instance_id)}">${queued ? "✓ Queued" : (u._copies > 1 ? "Max 1" : "Max")}</button>`;
    return `
      <div class="item-card ${u.is_story ? "story-unit" : ""}" style="margin:0;padding:8px 10px">
        <div class="srow-left" style="flex:1">
          ${iconHtml}
          <div style="min-width:0">
            <div class="pname" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(u.name)}${u._copies > 1 ? ` <span class="mtag gold">x${u._copies}</span>` : ""}</div>
            <div class="mini-tags">
              ${u.is_story ? '<span class="mtag gold">Story</span>' : ""}
              ${u.in_party ? '<span class="mtag cyan">Party</span>' : ""}
              ${u.is_nv_plus ? '<span class="mtag gold">NV+</span>' : ""}
              <span class="mtag ${u.level >= u.max_lv ? "green" : ""}">Lv.${u.level}/${u.max_lv}</span>
              ${u.is_nv ? `<span class="mtag ${u.nv_ex_level >= 3 ? "gold" : ""}">EX+${u.nv_ex_level}</span>` : ""}
              <span class="mtag ${u.lb_level >= u.max_lb ? "green" : ""}">LB ${u.lb_level}/${u.max_lb}</span>
              ${u.potted ? '<span class="mtag green">Pots</span>' : ""}
            </div>
          </div>
        </div>
        ${btnHtml}
      </div>`;
  }).join("") || '<div class="psub">No units match this filter.</div>';

  if (filtered.length > rosterLimit) {
    moreWrap.style.display = "block";
    document.getElementById("rosterMoreBtn").textContent = `Show 60 more (${filtered.length - rosterLimit} remaining)`;
  } else {
    moreWrap.style.display = "none";
  }
}

document.querySelectorAll(".rfilter").forEach(b => b.addEventListener("click", () => {
  rosterFilter = b.dataset.rf;
  rosterLimit = 60;
  document.querySelectorAll(".rfilter").forEach(x => x.classList.toggle("active", x === b));
  renderRoster();
}));
document.getElementById("rosterGroupBtn").addEventListener("click", () => {
  rosterGroupDupes = !rosterGroupDupes;
  rosterLimit = 60;
  renderRoster();
});
document.getElementById("rosterSort").addEventListener("change", () => { rosterLimit = 60; renderRoster(); });
document.getElementById("rosterSearch").addEventListener("input", () => { rosterLimit = 60; renderRoster(); });
document.getElementById("rosterMoreBtn").addEventListener("click", () => { rosterLimit += 60; renderRoster(); });
document.getElementById("maxAllNvBtn").addEventListener("click", () => {
  rosterMaxAllNv = !rosterMaxAllNv;
  renderRoster();
  updateReview();
});
document.getElementById("rosterList").addEventListener("click", (e) => {
  const btn = e.target.closest(".rmax-btn");
  if (!btn) return;
  const uid = btn.dataset.uid;
  if (rosterMaxIds.has(uid)) rosterMaxIds.delete(uid); else rosterMaxIds.add(uid);
  renderRoster();
  updateReview();
});

// ---- Espers & Vision Cards ----
function renderEspers() {
  const box = document.getElementById("esperList");
  const btnAll = document.getElementById("maxAllEspersBtn");
  btnAll.classList.toggle("active", esperMaxAll);
  btnAll.textContent = esperMaxAll ? "✓ Max All Espers (Queued)" : "Max All Espers (3★ Lv.60 + 999 SP)";
  if (!beastsData.length) {
    document.getElementById("esperCount").textContent = "0 Espers";
    box.innerHTML = '<div class="psub">No Espers found in this save.</div>';
    return;
  }
  document.getElementById("esperCount").textContent = `${beastsData.length} owned`;
  box.innerHTML = beastsData.map(b => {
    const isMax = b.rarity >= b.max_rarity && b.level >= 60 && b.cp >= 999;
    const queued = esperMaxAll || esperMaxIds.has(b.esper_id);
    const iconHtml = b.icon ? `<img class="sicon" src="${esc(b.icon)}" alt="" loading="lazy" onerror="this.style.display='none'">` : `<div class="sicon-fallback">Esp</div>`;
    return `
      <div class="item-card" style="margin:0;padding:8px 10px">
        <div class="srow-left" style="flex:1">
          ${iconHtml}
          <div>
            <div class="pname">${esc(b.name)}</div>
            <div class="psub">${b.rarity}★ Lv.${b.level} · ${b.cp} SP</div>
          </div>
        </div>
        ${isMax
          ? '<button type="button" class="max-btn done" disabled>Maxed</button>'
          : `<button type="button" class="max-btn emax-btn ${queued ? "queued" : ""}" data-eid="${esc(b.esper_id)}">${queued ? "✓ Queued" : "Max"}</button>`}
      </div>`;
  }).join("");
}

document.getElementById("maxAllEspersBtn").addEventListener("click", () => {
  esperMaxAll = !esperMaxAll;
  renderEspers();
  updateReview();
});
document.getElementById("esperList").addEventListener("click", (e) => {
  const btn = e.target.closest(".emax-btn");
  if (!btn) return;
  const eid = btn.dataset.eid;
  if (esperMaxIds.has(eid)) esperMaxIds.delete(eid); else esperMaxIds.add(eid);
  renderEspers();
  updateReview();
});

function renderVcs() {
  const box = document.getElementById("vcList");
  const moreWrap = document.getElementById("vcMoreWrap");
  const btnAll = document.getElementById("maxAllVcsBtn");
  btnAll.classList.toggle("active", vcMaxAll);
  btnAll.textContent = vcMaxAll ? "✓ Max All Vision Cards (Queued)" : "Max All Vision Cards to Lv.10";
  document.getElementById("vcGroupBtn").classList.toggle("active", vcGroupDupes);
  if (!vcsData.length) {
    document.getElementById("vcCount").textContent = "0 Vision Cards";
    box.innerHTML = '<div class="psub">No Vision Cards found in this save.</div>';
    moreWrap.style.display = "none";
    return;
  }
  const q = document.getElementById("vcSearch").value.trim().toLowerCase();
  let filtered = vcsData.filter(v => !q || v.name.toLowerCase().includes(q) || v.vc_id.includes(q));

  if (vcGroupDupes) {
    const byVc = new Map();
    for (const v of filtered) {
      const ex = byVc.get(v.vc_id);
      if (!ex) {
        byVc.set(v.vc_id, { ...v, _copies: 1, _unmaxed_id: v.level < 10 ? v.user_vc_id : null, _max_lv: v.level });
      } else {
        ex._copies += 1;
        if (v.level > ex._max_lv) ex._max_lv = v.level;
        if (v.level < 10 && !ex._unmaxed_id) ex._unmaxed_id = v.user_vc_id;
      }
    }
    filtered = [...byVc.values()];
  } else {
    filtered = filtered.map(v => ({ ...v, _copies: 1, _unmaxed_id: v.level < 10 ? v.user_vc_id : null, _max_lv: v.level }));
  }

  const unmaxed = vcsData.filter(v => v.level < 10).length;
  document.getElementById("vcCount").textContent = `${filtered.length} shown (${vcsData.length} owned · ${unmaxed} below Lv.10)`;
  box.innerHTML = filtered.slice(0, vcLimit).map(v => {
    const targetId = v._unmaxed_id || v.user_vc_id;
    const allMaxed = !v._unmaxed_id;
    const queued = vcMaxAll || vcMaxIds.has(targetId);
    const iconHtml = v.icon ? `<img class="sicon" src="${esc(v.icon)}" alt="" loading="lazy" onerror="this.style.display='none'">` : `<div class="sicon-fallback">VC</div>`;
    return `
      <div class="item-card" style="margin:0;padding:7px 10px">
        <div class="srow-left" style="flex:1">
          ${iconHtml}
          <div style="min-width:0">
            <div class="pname" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">${esc(v.name)}${v._copies > 1 ? ` <span class="mtag gold">x${v._copies}</span>` : ""}</div>
            <div class="psub">Lv.${v._max_lv} / 10 (${esc(v.vc_id)})</div>
          </div>
        </div>
        ${allMaxed
          ? '<button type="button" class="max-btn done" disabled>Lv.10</button>'
          : `<button type="button" class="max-btn vcmax-btn ${queued ? "queued" : ""}" data-vid="${esc(targetId)}">${queued ? "✓ Lv.10" : (v._copies > 1 ? "Max 1" : "Lv.10")}</button>`}
      </div>`;
  }).join("") || '<div class="psub">No Vision Cards match.</div>';

  if (filtered.length > vcLimit) {
    moreWrap.style.display = "block";
    document.getElementById("vcMoreBtn").textContent = `Show 60 more (${filtered.length - vcLimit} remaining)`;
  } else {
    moreWrap.style.display = "none";
  }
}

document.getElementById("vcGroupBtn").addEventListener("click", () => { vcGroupDupes = !vcGroupDupes; vcLimit = 60; renderVcs(); });
document.getElementById("vcSearch").addEventListener("input", () => { vcLimit = 60; renderVcs(); });
document.getElementById("vcMoreBtn").addEventListener("click", () => { vcLimit += 60; renderVcs(); });
document.getElementById("maxAllVcsBtn").addEventListener("click", () => {
  vcMaxAll = !vcMaxAll;
  renderVcs();
  updateReview();
});
document.getElementById("vcList").addEventListener("click", (e) => {
  const btn = e.target.closest(".vcmax-btn");
  if (!btn) return;
  const vid = btn.dataset.vid;
  if (vcMaxIds.has(vid)) vcMaxIds.delete(vid); else vcMaxIds.add(vid);
  renderVcs();
  updateReview();
});

// ---- Direct Inventory Count Editor ----
function renderInventory() {
  const box = document.getElementById("invList");
  const moreWrap = document.getElementById("invMoreWrap");
  if (!invData.length) {
    document.getElementById("invCount").textContent = "0 stacks";
    box.innerHTML = '<div class="psub">Load a save to edit existing inventory counts directly.</div>';
    moreWrap.style.display = "none";
    return;
  }
  const q = document.getElementById("invSearch").value.trim().toLowerCase();
  const tf = document.getElementById("invType").value;
  const sortMode = document.getElementById("invSort").value;
  let filtered = invData.filter(it => {
    if (tf && it.cat !== tf) return false;
    if (q && !it.name.toLowerCase().includes(q) && !it.id.includes(q) && !(it.series || "").toLowerCase().includes(q) && !(it.sub || "").toLowerCase().includes(q)) return false;
    return true;
  }).slice();

  if (sortMode === "series") {
    filtered.sort((a, b) => (a.cat_ord - b.cat_ord) || (a.series || "zzz").localeCompare(b.series || "zzz") || a.name.localeCompare(b.name));
  } else if (sortMode === "count") {
    filtered.sort((a, b) => (a.cat_ord - b.cat_ord) || (b.count - a.count) || a.name.localeCompare(b.name));
  } else if (sortMode === "name") {
    filtered.sort((a, b) => (a.cat_ord - b.cat_ord) || a.name.localeCompare(b.name));
  }

  document.getElementById("invCount").textContent = `${filtered.length.toLocaleString()} shown (${invData.length.toLocaleString()} stacks)`;
  let lastHdr = null;
  const html = [];
  for (const it of filtered.slice(0, invLimit)) {
    const subTag = (sortMode === "series" && it.series) ? it.series : (sortMode === "smart" ? it.sub : "");
    const hdr = subTag ? `${it.cat} · ${subTag}` : it.cat;
    if (hdr !== lastHdr) {
      lastHdr = hdr;
      html.push(`<div class="inv-group-hdr">${esc(hdr)}</div>`);
    }
    const key = `${it.type}:${it.id}`;
    const hasEdit = Object.prototype.hasOwnProperty.call(invEdits, key);
    const val = hasEdit ? invEdits[key] : it.count;
    const fragStyle = it.cat === "Fragments" ? ' style="border-color:rgba(255,155,62,.75)"' : "";
    const iconHtml = it.icon ? `<img class="sicon"${fragStyle} src="${esc(it.icon)}" alt="" loading="lazy" onerror="this.style.display='none'">` : `<div class="sicon-fallback">${esc(it.kind)}</div>`;
    const seriesBadge = it.series ? ` <span class="mtag">${esc(it.series)}</span>` : "";
    html.push(`
      <div class="item-card inv-row ${hasEdit ? "dirty" : ""}" style="padding:7px 10px" data-key="${esc(key)}" data-orig="${it.count}">
        <div class="srow-left" style="flex:1">
          ${iconHtml}
          <div>
            <div class="pname">${esc(it.name)}${seriesBadge}</div>
            <div class="psub">${esc(it.cat)}${it.sub ? " · " + esc(it.sub) : ""} &middot; ${esc(key)} &middot; Current: ${Number(it.count).toLocaleString()}</div>
          </div>
        </div>
        <div style="display:flex;align-items:center;gap:6px">
          <input type="number" min="0" class="inv-qty" value="${val}" aria-label="Count">
          <button type="button" class="chip inv-bump" data-add="50">+50</button>
          <button type="button" class="chip inv-bump" data-add="100">+100</button>
        </div>
      </div>`);
  }
  box.innerHTML = html.join("") || '<div class="psub">No inventory items match.</div>';

  if (filtered.length > invLimit) {
    moreWrap.style.display = "block";
    document.getElementById("invMoreBtn").textContent = `Show 60 more (${filtered.length - invLimit} remaining)`;
  } else {
    moreWrap.style.display = "none";
  }
}

document.getElementById("invSearch").addEventListener("input", () => { invLimit = 60; renderInventory(); });
document.getElementById("invType").addEventListener("change", () => { invLimit = 60; renderInventory(); });
document.getElementById("invSort").addEventListener("change", () => { invLimit = 60; renderInventory(); });
document.getElementById("invMoreBtn").addEventListener("click", () => { invLimit += 60; renderInventory(); });
document.getElementById("invList").addEventListener("input", (e) => {
  const inp = e.target.closest(".inv-qty");
  if (!inp) return;
  const row = inp.closest(".inv-row");
  const key = row.dataset.key;
  const orig = Number(row.dataset.orig);
  const nv = Math.max(0, parseInt(inp.value, 10) || 0);
  if (nv === orig) { delete invEdits[key]; row.classList.remove("dirty"); }
  else { invEdits[key] = nv; row.classList.add("dirty"); }
  updateReview();
});
document.getElementById("invList").addEventListener("click", (e) => {
  const btn = e.target.closest(".inv-bump");
  if (!btn) return;
  const row = btn.closest(".inv-row");
  const inp = row.querySelector(".inv-qty");
  const nv = (parseInt(inp.value, 10) || 0) + Number(btn.dataset.add);
  inp.value = String(nv);
  const key = row.dataset.key;
  const orig = Number(row.dataset.orig);
  if (nv === orig) { delete invEdits[key]; row.classList.remove("dirty"); }
  else { invEdits[key] = nv; row.classList.add("dirty"); }
  updateReview();
});

document.getElementById("fileInput").addEventListener("change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  uploadedName = file.name;
  const buf = await file.arrayBuffer();
  const bytes = new Uint8Array(buf);
  let bin = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    bin += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  uploadedBase64 = btoa(bin);

  try {
    const res = await fetch("/api/inspect", { method: "POST", body: buf });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Invalid save zip");
    populateInspect(data, file.name);
  } catch (err) {
    uploadedBase64 = null;
    document.getElementById("downloadBtn").disabled = true;
    document.getElementById("adbPushBtn").disabled = true;
    showMsg("Could not read save: " + err.message, false);
  }
});

document.getElementById("adbPullBtn").addEventListener("click", async () => {
  const btn = document.getElementById("adbPullBtn");
  btn.disabled = true;
  btn.textContent = "Pulling...";
  try {
    const res = await fetch("/api/adb/pull", { method: "POST", body: "{}" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Failed to pull save");
    uploadedBase64 = data.zip_base64;
    uploadedName = data.filename;
    populateInspect(data.inspect, `${data.filename} (via USB)`);
  } catch (err) {
    showMsg("USB Pull failed: " + err.message, false);
  } finally {
    btn.disabled = false;
    btn.textContent = "Pull Latest from Tablet";
  }
});

let searchTimer = null;
function runSearch() {
  clearTimeout(searchTimer);
  const q = document.getElementById("searchInput").value.trim();
  const t = document.getElementById("searchType").value;
  const box = document.getElementById("searchResults");
  if (q.length < 2) { box.innerHTML = ""; return; }
  searchTimer = setTimeout(async () => {
    const url = "/api/search?q=" + encodeURIComponent(q) + (t ? "&type=" + encodeURIComponent(t) : "");
    const res = await fetch(url);
    const rows = await res.json();
    box.innerHTML = rows.map(r => {
      const key = `${r.type}:${r.id}`;
      const own = uploadedBase64 ? (ownedMap[key] || 0) : null;
      const badge = own !== null ? `<span class="owned-badge">Own: ${own.toLocaleString()}</span>` : "";
      const iconHtml = r.icon
        ? `<img class="sicon" src="${esc(r.icon)}" alt="" loading="lazy" onerror="this.style.display='none'">`
        : `<div class="sicon-fallback">${esc(r.kind)}</div>`;
      return `
        <div class="srow">
          <div class="srow-left">
            ${iconHtml}
            <div><strong>${esc(r.name)}</strong> <span style="color:var(--dim)">[${esc(r.kind)} ${esc(key)}]</span>${badge}</div>
          </div>
          <button type="button" class="add-grant-btn" data-type="${esc(r.type)}" data-id="${esc(r.id)}" data-name="${esc(r.name)}">+ Add</button>
        </div>`;
    }).join("") || '<div class="srow" style="color:var(--dim)">No matches</div>';
  }, 180);
}
document.getElementById("searchInput").addEventListener("input", runSearch);
document.getElementById("searchType").addEventListener("change", runSearch);

document.getElementById("searchResults").addEventListener("click", (e) => {
  const btn = e.target.closest(".add-grant-btn");
  if (!btn) return;
  const gtype = btn.dataset.type;
  const gid = btn.dataset.id;
  const name = btn.dataset.name;
  const qty = Math.max(1, parseInt(document.getElementById("addQty").value, 10) || 1);
  const lvlRaw = document.getElementById("addLvl").value.trim();
  const lvlPart = (lvlRaw && (gtype === "10" || gtype === "27")) ? `:${Math.max(1, parseInt(lvlRaw, 10) || 1)}` : "";
  const line = `${gtype}:${gid}:${qty}${lvlPart} # ${name}`;
  const ta = document.getElementById("customGrants");
  ta.value = (ta.value.trim() ? ta.value.trim() + "\n" : "") + line;
  updateReview();
});

document.getElementById("savePresetBtn").addEventListener("click", async () => {
  const name = document.getElementById("newPresetName").value.trim();
  const custom_grants = document.getElementById("customGrants").value;
  try {
    const res = await fetch("/api/presets/save", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, custom_grants }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Could not save preset");
    document.getElementById("newPresetName").value = "";
    renderPresets(data.presets);
    showMsg(`Saved preset "${data.name}" (${data.file}).`, true);
  } catch (err) {
    showMsg("Save preset error: " + err.message, false);
  }
});

function buildApplyPayload() {
  const presets = [...document.querySelectorAll('input[name="preset"]:checked')].map(el => el.value);
  const cow_actions = {};
  document.querySelectorAll(".cow-seg").forEach(el => {
    const val = el.dataset.value || "";
    if (val) cow_actions[el.dataset.dungeon] = val;
  });
  return {
    zip_base64: uploadedBase64,
    filename: uploadedName,
    gil: document.getElementById("gil").value,
    gil_mode: document.getElementById("gilMode").value,
    lapis: document.getElementById("lapis").value,
    lapis_mode: document.getElementById("lapisMode").value,
    refill_nrg: document.getElementById("refillNrg").checked,
    rank_level: document.getElementById("rankLevel").value,
    backup_original: document.getElementById("backupOrig").checked,
    profile_name: document.getElementById("profileName").value,
    player_name: document.getElementById("playerName").value,
    roster_max_ids: [...rosterMaxIds],
    roster_max_all_nv: rosterMaxAllNv,
    esper_max_ids: [...esperMaxIds],
    esper_max_all: esperMaxAll,
    vc_max_ids: [...vcMaxIds],
    vc_max_all: vcMaxAll,
    inventory_edits: invEdits,
    presets,
    cow_actions,
    custom_grants: document.getElementById("customGrants").value,
  };
}

document.getElementById("downloadBtn").addEventListener("click", async () => {
  if (!uploadedBase64) return;
  const btn = document.getElementById("downloadBtn");
  btn.disabled = true;
  btn.textContent = "Building...";
  try {
    const res = await fetch("/api/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildApplyPayload()),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || "Failed to apply edits");
    }
    const cd = res.headers.get("Content-Disposition") || "";
    const m = cd.match(/filename="([^"]+)"/);
    const outName = m ? m[1] : "exvius-custom-save.zip";
    let receipt = "";
    const sumHdr = res.headers.get("X-Save-Summary");
    if (sumHdr) {
      try {
        const lines = JSON.parse(decodeURIComponent(sumHdr));
        if (lines.length) receipt = "\n• " + lines.join("\n• ");
      } catch (_) {}
    }
    const blob = await res.blob();
    const objUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = objUrl;
    a.download = outName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(objUrl), 5000);
    showMsg(`Downloaded ${outName}! Open Exvius Custom -> Save management -> Import save.${receipt}`, true);
  } catch (err) {
    showMsg("Error: " + err.message, false);
  } finally {
    btn.disabled = false;
    btn.innerHTML = 'Download Save <span id="pendingBadge" class="tab-badge empty"></span>';
    updateReview();
  }
});

document.getElementById("adbPushBtn").addEventListener("click", async () => {
  if (!uploadedBase64) return;
  const btn = document.getElementById("adbPushBtn");
  btn.disabled = true;
  btn.textContent = "Pushing...";
  try {
    const res = await fetch("/api/adb/push", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(buildApplyPayload()),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "USB push failed");
    const receipt = (data.summary && data.summary.length) ? "\n• " + data.summary.join("\n• ") : "";
    showMsg(`Pushed ${data.filename} to tablet (${data.remote_path})! Import it in Save management.${receipt}`, true);
  } catch (err) {
    showMsg("USB Push error: " + err.message, false);
  } finally {
    btn.disabled = false;
    btn.textContent = "Push USB";
  }
});

// Floating Back-to-Top button
const backTopBtn = document.getElementById("backTopBtn");
window.addEventListener("scroll", () => {
  backTopBtn.classList.toggle("show", window.scrollY > 260);
}, { passive: true });
backTopBtn.addEventListener("click", () => {
  window.scrollTo({ top: 0, behavior: "smooth" });
});

loadPresets();
loadMeta();
checkAdb();
</script>
</body>
</html>
"""


class SaveEditorHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] {self.address_string()} - {fmt % args}")

    def send_json(self, obj, status: int = 200) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def serve_static_file(self, base_dir: Path | None, rel_path: str) -> None:
        if not base_dir or not base_dir.is_dir():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        clean = urllib.parse.unquote(rel_path).lstrip("/")
        try:
            target = (base_dir / clean).resolve()
            if not target.is_relative_to(base_dir.resolve()) or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
        except Exception:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        ctype = MIME_OVERRIDES.get(target.suffix.lower()) or mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        data = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "public, max-age=86400")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path == "/manifest.webmanifest":
            manifest_obj = {
                "name": "Exvius Custom — Save Editor",
                "short_name": "Exvius Save",
                "start_url": "/",
                "display": "standalone",
                "background_color": "#070b1c",
                "theme_color": "#070b1c",
                "icons": [
                    {"src": "/brand/editor_icon_192.png", "sizes": "192x192", "type": "image/png"},
                    {"src": "/brand/editor_crest.png", "sizes": "512x512", "type": "image/png"},
                ],
            }
            raw = json.dumps(manifest_obj).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/manifest+json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path.startswith("/assets/"):
            self.serve_static_file(ASSETS_DIR, parsed.path[len("/assets/"):])
        elif parsed.path.startswith("/cow-banner/"):
            self.serve_static_file(COW_BANNERS_DIR, parsed.path[len("/cow-banner/"):])
        elif parsed.path.startswith("/brand/"):
            self.serve_static_file(BRANDING_DIR, parsed.path[len("/brand/"):])
        elif parsed.path == "/api/meta":
            self.send_json(NAME_META)
        elif parsed.path == "/api/adb/status":
            self.send_json(get_adb_status())
        elif parsed.path == "/api/presets":
            self.send_json(list_presets())
        elif parsed.path == "/api/search":
            qs = urllib.parse.parse_qs(parsed.query)
            q = (qs.get("q", [""])[0]).strip().lower()
            t_filter = (qs.get("type", [""])[0]).strip()
            if len(q) < 2:
                self.send_json([])
                return
            hits = []
            for e in NAME_INDEX:
                if (not t_filter or str(e["type"]) == t_filter) and (q in e["name"].lower() or q == e["id"]):
                    hits.append({**e, "icon": resolve_icon(e["type"], e["id"], e["name"])})
                    if len(hits) >= 30:
                        break
            self.send_json(hits)
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        if length < 0 or length > 50 * 1024 * 1024:
            self.send_json({"error": "Invalid request size"}, status=400)
            return
        body = self.rfile.read(length) if length > 0 else b""

        try:
            if parsed.path == "/api/inspect":
                if not body:
                    raise ValueError("Empty save file")
                self.send_json(inspect_save_bytes(body))
            elif parsed.path == "/api/apply":
                payload = json.loads(body.decode("utf-8"))
                out_bytes, out_name, summary = apply_edits_to_zip(payload)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f'attachment; filename="{out_name}"')
                self.send_header("X-Save-Summary", urllib.parse.quote(json.dumps(summary, ensure_ascii=False)))
                self.send_header("Content-Length", str(len(out_bytes)))
                self.end_headers()
                self.wfile.write(out_bytes)
            elif parsed.path == "/api/presets/save":
                payload = json.loads(body.decode("utf-8"))
                self.send_json(save_custom_preset(str(payload.get("name", "")), str(payload.get("custom_grants", ""))))
            elif parsed.path == "/api/presets/delete":
                payload = json.loads(body.decode("utf-8"))
                self.send_json(delete_preset_file(str(payload.get("file", ""))))
            elif parsed.path == "/api/adb/pull":
                fname, raw = adb_pull_latest_save()
                self.send_json({
                    "filename": fname,
                    "zip_base64": base64.b64encode(raw).decode("ascii"),
                    "inspect": inspect_save_bytes(raw),
                })
            elif parsed.path == "/api/adb/push":
                payload = json.loads(body.decode("utf-8"))
                out_bytes, out_name, summary = apply_edits_to_zip(payload)
                remote_path = adb_push_bytes(out_bytes, out_name)
                self.send_json({"filename": out_name, "remote_path": remote_path, "summary": summary})
            else:
                self.send_error(HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self.send_json({"error": str(exc)}, status=400)


def get_lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"


def main() -> None:
    global TEAM_LAB_DIR, ASSETS_DIR, NAME_INDEX, NAME_LOOKUP, ICON_LOOKUP, UNIT_CAPS, ESPER_META, COW_BANNER_MAP, NAME_META
    parser = argparse.ArgumentParser(description="Local Wi-Fi Web Save Editor for Exvius Custom.")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="Port (default: 8765)")
    parser.add_argument("--assets-dir", type=Path, help="Path to exvius-team-lab/site/games/ffbe folder")
    parser.add_argument("--refresh-names", type=Path, help="Extract F_TEXT_*_NAME.ndjson from a content pack .zip into cache")
    parser.add_argument("--no-qr", action="store_true", help="Do not print the startup QR code")
    args = parser.parse_args()

    if args.refresh_names:
        n = refresh_names_from_pack(args.refresh_names)
        print(f"Refreshed {n} name table(s) into {MST_CACHE_DIR} from {args.refresh_names.name}")

    candidate = args.assets_dir.resolve() if args.assets_dir else DEFAULT_TEAM_LAB_FFBE
    if candidate.is_dir() and (candidate / "assets").is_dir():
        TEAM_LAB_DIR = candidate
        ASSETS_DIR = candidate / "assets"

    ICON_LOOKUP = load_team_lab_icons(TEAM_LAB_DIR)
    UNIT_CAPS = load_unit_caps()
    ESPER_META = load_esper_meta(TEAM_LAB_DIR)
    COW_BANNER_MAP = load_cow_banner_map()
    NAME_INDEX, NAME_LOOKUP, NAME_META = load_name_index()

    lan_ip = get_lan_ip()
    hostname = socket.gethostname()
    url = f"http://{lan_ip}:{args.port}"

    server = ThreadingHTTPServer((args.host, args.port), SaveEditorHandler)
    print("=== Exvius Custom Local Save Editor ===")
    print(f"  Loaded {len(list_presets())} preset(s), {NAME_META['count']:,} names, {len(ICON_LOOKUP):,} icons, {len(COW_BANNER_MAP)} CoW banners.")
    if ASSETS_DIR:
        print(f"  Theme & icons linked from:        {TEAM_LAB_DIR}")
    print(f"  Open on your tablet (same Wi-Fi): {url}")
    if hostname:
        print(f"  Or via Bonjour hostname:          http://{hostname}:{args.port}")
    if not args.no_qr:
        qr = make_qr_ascii(url)
        if qr:
            print("\n" + qr + "\n")
    print("  Press Ctrl+C to stop.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
