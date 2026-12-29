#!/usr/bin/env python3
"""
Local Wi-Fi Web Save Editor for Exvius Custom (zero external dependencies).

Run on your MacBook:
  python3 scripts/save_server.py

Then open the printed http://<your-mac-ip>:8765 URL in Chrome on your Android tablet:
  1. Export save in Exvius Custom -> Save management -> Export save
  2. Upload the .zip on the web page, tweak Gil/Lapis, check presets, or add custom grants
  3. Tap Download Edited Save -> Import save in Exvius Custom (Auto Blocker stays ON!)
"""

import argparse
import base64
import hashlib
import io
import json
import re
import socket
import sys
import time
import urllib.parse
import zipfile
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PRESETS_DIR = ROOT / "mods" / "presets"
MST_CACHE_DIR = ROOT / ".build" / "cache" / "mst"

# Reuse save preset logic from scripts/edit_save.py
sys.path.insert(0, str(Path(__file__).resolve().parent))
import clash_seasons  # noqa: E402
import edit_save  # noqa: E402


def load_name_index() -> list[dict]:
    """Load optional cached unit, item, equipment, ability/materia, and VC names from .build/cache/mst/."""
    sources = [
        ("F_TEXT_UNITS_NAME.ndjson", "MST_UNIT_NAME_", 10, "Unit"),
        ("F_TEXT_ITEM_NAME.ndjson", "MST_ITEM_NAME_", 20, "Item"),
        ("F_TEXT_ITEM_EQUIP_NAME.ndjson", "MST_EQUIP_ITEM_NAME_", 21, "Equip"),
        ("F_TEXT_MATERIA_NAME.ndjson", "MST_MATERIA_NAME_", 22, "Ability"),
        ("F_TEXT_VISION_CARD_NAME.ndjson", "MST_VISION_CARD_NAME_", 27, "VC"),
    ]
    entries: list[dict] = []
    for filename, prefix, gtype, kind in sources:
        fpath = MST_CACHE_DIR / filename
        if not fpath.exists():
            continue
        for line in fpath.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(line)
                gid = r["key"].replace(prefix, "")
                name = r["v"][0]
                if name and gid.isdigit():
                    entries.append({"type": gtype, "id": gid, "name": name, "kind": kind})
            except Exception:
                continue
    return entries


NAME_INDEX: list[dict] = []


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
                }
            )
        except Exception as exc:
            result.append({"file": p.name, "name": p.stem, "summary": f"Error reading preset: {exc}"})
    return result


def inspect_save_bytes(raw_zip: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(raw_zip), "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        campaign = json.loads(zf.read("campaign.json").decode("utf-8"))
    inv = campaign.get("inventory", {})
    curr = campaign.get("currencies", {})
    return {
        "profile_name": manifest.get("profile_name", ""),
        "player_name": campaign.get("identity", {}).get("handle_name", ""),
        "rank": campaign.get("rank", {}).get("level", 1),
        "gil": curr.get("gil", 0),
        "lapis_free": curr.get("lapis_free", 0),
        "lapis_paid": curr.get("lapis_paid", 0),
        "roster_count": len(campaign.get("roster", [])),
        "equipment_count": len(inv.get("equipment", [])),
        "items_count": len(inv.get("items", [])),
        "vision_cards_count": len(campaign.get("vision_cards", [])),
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
            if not gid.isdigit() or cnt < 1:
                raise ValueError(f"Invalid grant '{token}': ID must be numeric and count >= 1.")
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


def apply_edits_to_zip(payload: dict) -> tuple[bytes, str]:
    raw_zip = base64.b64decode(payload["zip_base64"])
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
        gil_mode = str(payload.get("gil_mode", "set")).strip().lower()
        currencies["gil"] = edit_save.resolve_currency(
            gil_str, int(currencies.get("gil", 0)), 1_000_000_000, "Gil", mode=gil_mode
        )

    lapis_str = str(payload.get("lapis", "")).strip()
    if lapis_str:
        lapis_mode = str(payload.get("lapis_mode", "set")).strip().lower()
        currencies["lapis_free"] = edit_save.resolve_currency(
            lapis_str, int(currencies.get("lapis_free", 0)), 999_999_999, "Lapis", mode=lapis_mode
        )
        currencies["lapis_paid"] = 0

    player_name = str(payload.get("player_name", "")).strip()
    if player_name:
        campaign.setdefault("identity", {})["handle_name"] = player_name

    profile_name = str(payload.get("profile_name", "")).strip()
    if profile_name:
        manifest["profile_name"] = profile_name
        manifest["source_slot"] = profile_name

    # Apply selected presets from mods/presets/
    for fname in payload.get("presets", []):
        p_path = (PRESETS_DIR / Path(fname).name).resolve()
        if p_path.parent != PRESETS_DIR.resolve() or not p_path.exists():
            raise ValueError(f"Unknown preset: {fname}")
        edit_save.apply_preset(campaign, p_path)

    # Apply Clash of Wills season actions (end / reset)
    cow_actions = payload.get("cow_actions") or {}
    if isinstance(cow_actions, dict) and cow_actions:
        edit_save.grant(campaign, clash_seasons.apply_actions(campaign, cow_actions))

    # Apply ad-hoc custom grants
    custom_text = str(payload.get("custom_grants", "")).strip()
    if custom_text:
        custom_preset = parse_custom_grants(custom_text)
        # Apply via temporary in-memory helper matching edit_save.apply_preset
        tmp_path = ROOT / ".build" / f"custom_grant_{int(time.time() * 1000)}.json"
        tmp_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            tmp_path.write_text(json.dumps(custom_preset), encoding="utf-8")
            edit_save.apply_preset(campaign, tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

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

    safe_label = re.sub(r"[^a-zA-Z0-9._-]+", "-", profile_name or "exvius-custom").strip("-") or "exvius-custom"
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    return out_buf.getvalue(), f"{safe_label}-{ts}.zip"


HTML_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Exvius Custom — Save Editor</title>
<style>
  :root {
    --bg: #130710;
    --card: #1f0d1b;
    --border: #4a1c3c;
    --accent: #e11d48;
    --gold: #f5c249;
    --text: #f7edf4;
    --muted: #b89cb0;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0; padding: 18px;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    background: radial-gradient(circle at top, #2a0c22, var(--bg) 60%);
    color: var(--text);
    line-height: 1.45;
  }
  .wrap { max-width: 780px; margin: 0 auto; }
  h1 { margin: 0 0 4px; font-size: 1.65rem; color: var(--gold); letter-spacing: .5px; }
  .sub { margin: 0 0 18px; color: var(--muted); font-size: .95rem; }
  .card {
    background: var(--card);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px 18px;
    margin-bottom: 16px;
  }
  .card h2 { margin: 0 0 12px; font-size: 1.05rem; color: var(--gold); }
  label { display: block; font-size: .9rem; color: var(--muted); margin-bottom: 5px; }
  input[type="text"], textarea {
    width: 100%; padding: 11px 12px; border-radius: 10px;
    border: 1px solid var(--border); background: #140711; color: var(--text);
    font-size: 1rem;
  }
  textarea { min-height: 92px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .9rem; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
  .stats {
    display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
    gap: 8px; margin-top: 12px;
  }
  .stat {
    background: #140711; border: 1px solid var(--border); border-radius: 10px;
    padding: 8px 10px;
  }
  .stat .k { font-size: .75rem; color: var(--muted); }
  .stat .v { font-size: 1rem; font-weight: 600; color: var(--text); }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
  .chip {
    background: #2b1024; color: var(--gold); border: 1px solid var(--border);
    border-radius: 999px; padding: 5px 10px; font-size: .8rem; cursor: pointer;
  }
  .chip:active { transform: scale(.97); }
  .preset {
    display: flex; align-items: flex-start; gap: 10px;
    padding: 10px; border-radius: 10px; border: 1px solid var(--border);
    background: #140711; margin-bottom: 8px; cursor: pointer;
  }
  details.card > summary { cursor: pointer; list-style: none; }
  details.card > summary::-webkit-details-marker { display: none; }
  details.card > summary h2 { display: inline; }
  details.card > summary h2::before { content: "\25B8"; display: inline-block; width: 1.1em; }
  details.card[open] > summary h2::before { content: "\25BE"; }
  .count { font-size: .85rem; color: var(--muted); margin-left: 6px; }
  .picked { font-size: .85rem; color: var(--gold); margin-top: 6px; }
  .picked:empty { display: none; }
  .preset input { width: 20px; height: 20px; margin-top: 2px; accent-color: var(--accent); }
  .preset .pname { font-weight: 600; color: var(--text); }
  .preset .psub { font-size: .82rem; color: var(--muted); }
  .btn {
    width: 100%; padding: 14px 18px; border: 0; border-radius: 12px;
    background: linear-gradient(135deg, #e11d48, #9f1239);
    color: #fff; font-size: 1.05rem; font-weight: 700; cursor: pointer;
  }
  .btn:disabled { opacity: .45; cursor: not-allowed; }
  .msg { margin-top: 10px; padding: 10px 12px; border-radius: 10px; font-size: .92rem; display: none; }
  .msg.ok { display: block; background: #0f2e1f; border: 1px solid #166534; color: #bbf7d0; }
  .msg.err { display: block; background: #3b0d17; border: 1px solid #9f1239; color: #fecdd3; }
  .search-results { margin-top: 8px; max-height: 210px; overflow-y: auto; }
  .srow {
    display: flex; justify-content: space-between; align-items: center; gap: 8px;
    padding: 7px 10px; border-bottom: 1px solid #2e1227; font-size: .88rem;
  }
  .srow button {
    background: #3b1330; color: var(--gold); border: 1px solid var(--border);
    border-radius: 8px; padding: 5px 10px; cursor: pointer; font-weight: 600;
  }
  input[type="file"] { width: 100%; padding: 10px; background: #140711; border: 1px dashed var(--border); border-radius: 10px; color: var(--text); }
</style>
</head>
<body>
<div class="wrap">
  <h1>Exvius Custom — Save Editor</h1>
  <p class="sub">Local Wi-Fi editor &bull; Zero USB cables &bull; Auto Blocker stays ON</p>

  <div class="card">
    <h2>1. Upload Exported Save (.zip)</h2>
    <input id="fileInput" type="file" accept=".zip,application/zip">
    <div id="statsBox" class="stats" style="display:none"></div>
  </div>

  <div class="card">
    <h2>2. Currencies &amp; Slot Label <span style="font-weight:400;color:var(--muted);font-size:.85rem">(leave blank to keep current; supports + / - or Set / Add)</span></h2>
    <div class="grid">
      <div>
        <label for="gil">Gil (max 1,000,000,000)</label>
        <div style="display:flex;gap:6px">
          <select id="gilMode" onchange="updatePreview()" style="padding:10px 8px;border-radius:10px;border:1px solid var(--border);background:#140711;color:var(--gold);font-weight:600">
            <option value="add">Add (+)</option>
            <option value="set">Set (=)</option>
          </select>
          <input id="gil" type="text" oninput="updatePreview()" placeholder="e.g. 50,000,000 or +50,000">
        </div>
        <div id="gilPreview" style="font-size:.8rem;color:var(--muted);margin-top:4px;min-height:1.1em"></div>
        <div class="chips">
          <button type="button" class="chip" onclick="setVal('gil','100,000,000','add')">+100M</button>
          <button type="button" class="chip" onclick="setVal('gil','700,000,000','set')">Set 700M</button>
          <button type="button" class="chip" onclick="setVal('gil','950,000,000','set')">Set 950M</button>
        </div>
      </div>
      <div>
        <label for="lapis">Lapis (max 999,999,999)</label>
        <div style="display:flex;gap:6px">
          <select id="lapisMode" onchange="updatePreview()" style="padding:10px 8px;border-radius:10px;border:1px solid var(--border);background:#140711;color:var(--gold);font-weight:600">
            <option value="add">Add (+)</option>
            <option value="set">Set (=)</option>
          </select>
          <input id="lapis" type="text" oninput="updatePreview()" placeholder="e.g. 200 or 750,000">
        </div>
        <div id="lapisPreview" style="font-size:.8rem;color:var(--muted);margin-top:4px;min-height:1.1em"></div>
        <div class="chips">
          <button type="button" class="chip" onclick="setVal('lapis','50,000','add')">+50k</button>
          <button type="button" class="chip" onclick="setVal('lapis','250,000','add')">+250k</button>
          <button type="button" class="chip" onclick="setVal('lapis','750,000','set')">Set 750k</button>
        </div>
      </div>
      <div>
        <label for="profileName">Save Slot Label</label>
        <input id="profileName" type="text" placeholder="e.g. Exvius Custom">
      </div>
      <div>
        <label for="playerName">In-Game Player Name</label>
        <input id="playerName" type="text" placeholder="Keep current">
      </div>
    </div>
  </div>

  <div class="card" id="cowCard" style="display:none">
    <h2>3. Clash of Wills Seasons (In Progress)</h2>
    <div style="font-size:.85rem;color:var(--muted);margin-bottom:10px">
      <strong>End season</strong> pays the boss's original ranking rewards once and puts the boss back to Lv.1. Lv.99 pays the top rank; lower levels pay lower ranks. <strong>Reset only</strong> pays nothing. Don't play between exporting and importing: anything done in between is lost.
    </div>
    <div id="cowList"></div>
  </div>

  <details class="card" id="presetsCard">
    <summary>
      <h2>4. Grant Presets</h2>
      <span id="presetsCount" class="count"></span>
      <div id="presetsPicked" class="picked"></div>
    </summary>
    <div id="presetsList" style="margin-top:12px">Loading presets...</div>
    <button type="button" id="presetsClear" class="chip" hidden>Clear selection</button>
  </details>

  <div class="card">
    <h2>5. Custom Grants (Optional)</h2>
    <label for="searchInput">Quick ID Lookup (Units, Items, Equipment, Abilities/Materia &amp; Vision Cards)</label>
    <div style="display:flex;gap:8px;flex-wrap:wrap">
      <select id="searchType" style="padding:11px 10px;border-radius:10px;border:1px solid var(--border);background:#140711;color:var(--text);font-size:.95rem">
        <option value="">All types</option>
        <option value="10">Units (10)</option>
        <option value="20">Items (20)</option>
        <option value="21">Equipment (21)</option>
        <option value="22">Abilities / Materia (22)</option>
        <option value="27">Vision Cards (27)</option>
      </select>
      <input id="searchInput" type="text" style="flex:1;min-width:200px" placeholder="Type name or ID, e.g. Eye of the Storm, Sword of Fate, Rhus...">
    </div>
    <div id="searchResults" class="search-results"></div>
    <label for="customGrants" style="margin-top:12px">Grant Codes — <code>TYPE:ID:COUNT[:LEVEL]</code> (10=Unit, 20=Item, 21=Equip, 22=Ability/Materia, 27=VC)</label>
    <textarea id="customGrants" placeholder="Example:&#10;10:810004907:1&#10;20:235037700:50&#10;21:302016500:1&#10;22:1500000277:1"></textarea>
  </div>

  <button id="downloadBtn" class="btn" disabled>Download Edited Save (.zip)</button>
  <div id="statusMsg" class="msg"></div>
</div>

<script>
let uploadedBase64 = null;
let uploadedName = "exvius-custom-save.zip";
let currentGil = null;
let currentLapis = null;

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
}
function showMsg(text, ok) {
  const el = document.getElementById("statusMsg");
  el.textContent = text;
  el.className = "msg " + (ok ? "ok" : "err");
}

// Shown while the list is closed too, so a ticked preset is never applied unseen.
function updatePresetSummary() {
  const all = [...document.querySelectorAll('input[name="preset"]')];
  const picked = all.filter(el => el.checked);
  document.getElementById("presetsCount").textContent = `${all.length} available, ${picked.length} selected`;
  document.getElementById("presetsPicked").textContent = picked.map(el => el.dataset.name).join(", ");
  document.getElementById("presetsClear").hidden = !picked.length;
}
document.getElementById("presetsList").addEventListener("change", updatePresetSummary);
document.getElementById("presetsClear").addEventListener("click", () => {
  document.querySelectorAll('input[name="preset"]:checked').forEach(el => { el.checked = false; });
  updatePresetSummary();
});

async function loadPresets() {
  const res = await fetch("/api/presets");
  const presets = await res.json();
  const box = document.getElementById("presetsList");
  if (!presets.length) {
    box.innerHTML = '<div style="color:var(--muted)">No presets found in mods/presets/.</div>';
    return;
  }
  box.innerHTML = presets.map(p => `
    <label class="preset">
      <input type="checkbox" name="preset" value="${p.file}" data-name="${p.name.replaceAll('"', "&quot;")}">
      <div>
        <div class="pname">${p.name} <span style="color:var(--muted);font-weight:400">(${p.file})</span></div>
        <div class="psub">${p.summary}</div>
      </div>
    </label>
  `).join("");
  updatePresetSummary();
}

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
    const sb = document.getElementById("statsBox");
    sb.style.display = "grid";
    sb.innerHTML = [
      ["Slot", data.profile_name || "(none)"],
      ["Player", data.player_name || "Rain"],
      ["Rank", data.rank],
      ["Gil", Number(data.gil).toLocaleString()],
      ["Lapis", Number(data.lapis_free).toLocaleString()],
      ["Roster", data.roster_count],
      ["Equipment", data.equipment_count],
      ["Vision Cards", data.vision_cards_count],
    ].map(([k, v]) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`).join("");
    currentGil = Number(data.gil || 0);
    currentLapis = Number(data.lapis_free || 0);
    updatePreview();
    if (!document.getElementById("profileName").value && data.profile_name) {
      document.getElementById("profileName").placeholder = data.profile_name;
    }
    const cowCard = document.getElementById("cowCard");
    const cowList = document.getElementById("cowList");
    const seasons = data.cow_seasons || [];
    if (seasons.length) {
      cowCard.style.display = "block";
      cowList.innerHTML = seasons.map(s => `
        <div class="preset" style="justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap">
          <div>
            <div class="pname">${s.boss} <span style="color:var(--muted);font-weight:normal">${s.name}</span> ${s.active ? '<span style="color:var(--gold);font-size:.8rem">[Last played]</span>' : ''}</div>
            <div class="psub">Lv. <strong>${s.cleared_level}</strong> cleared · Best score ${Number(s.best_score).toLocaleString()}</div>
            ${s.rank ? `<div class="psub">Pays rank ${s.rank}: ${s.rewards.join(", ")}</div>` : ""}
          </div>
          <select class="cow-action" data-dungeon="${s.dungeon_id}" style="padding:8px 10px;border-radius:8px;border:1px solid var(--border);background:#140711;color:var(--text);font-size:.85rem">
            <option value="">Keep as-is</option>
            ${s.rank ? '<option value="end">End season and claim rewards</option>' : ""}
            <option value="reset">Reset to Lv.1 only</option>
          </select>
        </div>
      `).join("");
    } else {
      cowCard.style.display = "none";
      cowList.innerHTML = "";
    }
    document.getElementById("downloadBtn").disabled = false;
    showMsg("Loaded " + file.name + " successfully.", true);
  } catch (err) {
    uploadedBase64 = null;
    document.getElementById("downloadBtn").disabled = true;
    showMsg("Could not read save: " + err.message, false);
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
    box.innerHTML = rows.map(r => `
      <div class="srow">
        <div><strong>${r.name}</strong> <span style="color:var(--muted)">[${r.kind} ${r.type}:${r.id}]</span></div>
        <button type="button" onclick="addGrant('${r.type}:${r.id}:1 # ${r.name.replace(/'/g, '')}')">+ Add</button>
      </div>
    `).join("") || '<div class="srow" style="color:var(--muted)">No matches</div>';
  }, 180);
}
document.getElementById("searchInput").addEventListener("input", runSearch);
document.getElementById("searchType").addEventListener("change", runSearch);

function addGrant(line) {
  const ta = document.getElementById("customGrants");
  ta.value = (ta.value.trim() ? ta.value.trim() + "\n" : "") + line;
}

document.getElementById("downloadBtn").addEventListener("click", async () => {
  if (!uploadedBase64) return;
  const btn = document.getElementById("downloadBtn");
  btn.disabled = true;
  btn.textContent = "Building edited save...";
  try {
    const presets = [...document.querySelectorAll('input[name="preset"]:checked')].map(el => el.value);
    const cow_actions = {};
    document.querySelectorAll('select.cow-action').forEach(el => {
      if (el.value) cow_actions[el.dataset.dungeon] = el.value;
    });
    const body = {
      zip_base64: uploadedBase64,
      filename: uploadedName,
      gil: document.getElementById("gil").value,
      gil_mode: document.getElementById("gilMode").value,
      lapis: document.getElementById("lapis").value,
      lapis_mode: document.getElementById("lapisMode").value,
      profile_name: document.getElementById("profileName").value,
      player_name: document.getElementById("playerName").value,
      presets,
      cow_actions,
      custom_grants: document.getElementById("customGrants").value,
    };
    const res = await fetch("/api/apply", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.error || "Failed to apply edits");
    }
    const cd = res.headers.get("Content-Disposition") || "";
    const m = cd.match(/filename="([^"]+)"/);
    const outName = m ? m[1] : "exvius-custom-save.zip";
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = outName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    showMsg("Downloaded " + outName + "! Open Exvius Custom -> Save management -> Import save.", true);
  } catch (err) {
    showMsg("Error: " + err.message, false);
  } finally {
    btn.disabled = false;
    btn.textContent = "Download Edited Save (.zip)";
  }
});

loadPresets();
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

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            raw = HTML_PAGE.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        elif parsed.path == "/api/presets":
            self.send_json(list_presets())
        elif parsed.path == "/api/search":
            qs = urllib.parse.parse_qs(parsed.query)
            q = (qs.get("q", [""])[0]).strip().lower()
            t_filter = (qs.get("type", [""])[0]).strip()
            if len(q) < 2:
                self.send_json([])
                return
            hits = [
                e for e in NAME_INDEX
                if (not t_filter or str(e["type"]) == t_filter)
                and (q in e["name"].lower() or q == e["id"])
            ][:30]
            self.send_json(hits)
        else:
            self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > 50 * 1024 * 1024:
            self.send_json({"error": "Invalid request size"}, status=400)
            return
        body = self.rfile.read(length)

        try:
            if parsed.path == "/api/inspect":
                self.send_json(inspect_save_bytes(body))
            elif parsed.path == "/api/apply":
                payload = json.loads(body.decode("utf-8"))
                out_bytes, out_name = apply_edits_to_zip(payload)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Disposition", f'attachment; filename="{out_name}"')
                self.send_header("Content-Length", str(len(out_bytes)))
                self.end_headers()
                self.wfile.write(out_bytes)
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
    global NAME_INDEX
    parser = argparse.ArgumentParser(description="Local Wi-Fi Web Save Editor for Exvius Custom.")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8765, help="Port (default: 8765)")
    args = parser.parse_args()

    NAME_INDEX = load_name_index()
    lan_ip = get_lan_ip()
    hostname = socket.gethostname()

    server = ThreadingHTTPServer((args.host, args.port), SaveEditorHandler)
    print("=== Exvius Custom Local Save Editor ===")
    print(f"  Loaded {len(list_presets())} preset(s) and {len(NAME_INDEX):,} searchable unit/item names.")
    print(f"  Open on your tablet (same Wi-Fi): http://{lan_ip}:{args.port}")
    if hostname:
        print(f"  Or via Bonjour hostname:          http://{hostname}:{args.port}")
    print("  Press Ctrl+C to stop.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
