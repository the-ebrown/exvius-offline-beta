#!/usr/bin/env python3
"""
Survey eligible FFBE units and mathematically audit NV+/NV BiS builds against
this repo's live data/latest.json tables (upstream + custom-r* packs).
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import shutil
import struct
import sys
import urllib.request
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
DATA_DIR = ROOT / ".build" / "cache" / "bis_data"
MANIFEST_PATH = ROOT / "data" / "latest.json"

STAT = ["ATK", "DEF", "MAG", "SPR", "HP", "MP"]
COW_TENETS = ("Ruler's", "Emperor's", "Magister's", "Nomad's", "Craftsman's", "Conductor's", "Hermit's", "Champion's")

REQUIRED_TABLES: list[tuple[str, str]] = [
    ("mst_decoded", "F_UNIT_MST.ndjson"),
    ("mst_decoded", "F_ABILITY_MST.ndjson"),
    ("mst_decoded", "F_EQUIP_ITEM_MST.ndjson"),
    ("mst_decoded", "F_MATERIA_MST.ndjson"),
    ("mst_decoded", "F_LEADER_SKILL_MST.ndjson"),
    ("mst_decoded", "F_VISION_CARD_LV_ACQUIRE_MST.ndjson"),
    ("mst_decoded", "F_VISION_CARD_ABILITY_ACT_COND_MST.ndjson"),
    ("mst_decoded", "F_UNIT_SERIES_LV_ACQUIRE_MST.ndjson"),
    ("mst_decoded", "F_SUBLIMATION_RECIPE_MST.ndjson"),
    ("text_decoded", "F_TEXT_UNITS_NAME.ndjson"),
    ("text_decoded", "F_TEXT_ITEM_EQUIP_NAME.ndjson"),
    ("text_decoded", "F_TEXT_ABILITY_NAME.ndjson"),
    ("text_decoded", "F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson"),
    ("text_decoded", "F_TEXT_VISION_CARD_ABILITY_ACT_COND.ndjson"),
]


def _read_zip_cd(url: str, size: int) -> dict[str, tuple[int, int, int, int]]:
    tail_len = min(size, 65536)
    req = urllib.request.Request(url, headers={"Range": f"bytes={size - tail_len}-{size - 1}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        tail = r.read()
    eocd = tail.rfind(b"PK\x05\x06")
    if eocd < 0:
        return {}
    cd_size, cd_off = struct.unpack_from("<II", tail, eocd + 12)
    req2 = urllib.request.Request(url, headers={"Range": f"bytes={cd_off}-{cd_off + cd_size - 1}"})
    with urllib.request.urlopen(req2, timeout=30) as r:
        cd = r.read()
    pos, entries = 0, {}
    while pos < len(cd):
        if cd[pos : pos + 4] != b"PK\x01\x02":
            break
        comp_method = struct.unpack_from("<H", cd, pos + 10)[0]
        comp_size, uncomp_size = struct.unpack_from("<II", cd, pos + 20)
        nlen, elen, clen = struct.unpack_from("<HHH", cd, pos + 28)
        lh_off = struct.unpack_from("<I", cd, pos + 42)[0]
        name = cd[pos + 46 : pos + 46 + nlen].decode("utf-8", "replace")
        entries[name] = (comp_method, comp_size, uncomp_size, lh_off)
        pos += 46 + nlen + elen + clen
    return entries


def _download_zip_entry(url: str, name: str, meta: tuple[int, int, int, int]) -> bytes:
    method, csize, _usize, lhoff = meta
    end_byte = lhoff + 30 + len(name) + 1024 + csize - 1
    req = urllib.request.Request(url, headers={"Range": f"bytes={lhoff}-{end_byte}"})
    with urllib.request.urlopen(req, timeout=120) as r:
        blob = r.read()
    nlen, elen = struct.unpack_from("<HH", blob, 26)
    start = 30 + nlen + elen
    raw = blob[start : start + csize]
    return zlib.decompress(raw, -15) if method == 8 else raw


def sync_data() -> None:
    """Fetch the newest version of all 14 required .ndjson tables directly from data/latest.json."""
    if not MANIFEST_PATH.exists():
        sys.exit(f"Manifest not found: {MANIFEST_PATH}")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    wanted = {f"static/{kind}/{fname}": (kind, fname) for kind, fname in REQUIRED_TABLES}
    resolved: dict[str, tuple[str, str, str, tuple[int, int, int, int] | None]] = {}

    # Walk packs newest -> oldest; check local mods/<pack_id>/ first if present, else HTTP range CD
    for pack in reversed(manifest["packs"]):
        if len(resolved) == len(wanted):
            break
        pid = pack["id"]
        local_pack_dir = ROOT / "mods" / pid
        if local_pack_dir.is_dir():
            for rel_zip, (kind, fname) in list(wanted.items()):
                if rel_zip in resolved:
                    continue
                candidate = local_pack_dir / rel_zip
                if candidate.is_file():
                    resolved[rel_zip] = (pid, "local", str(candidate), None)
                    print(f"  [local ] {kind}/{fname} <- mods/{pid}")
            if len(resolved) == len(wanted):
                break
            # Only skip remote CD if local staging dir existed for this custom pack
            if pid.startswith("custom-"):
                continue

        entries = _read_zip_cd(pack["url"], int(pack["size"]))
        for rel_zip, (kind, fname) in list(wanted.items()):
            if rel_zip in resolved:
                continue
            if rel_zip in entries:
                resolved[rel_zip] = (pid, "remote", pack["url"], entries[rel_zip])
                print(f"  [remote] {kind}/{fname} <- {pid} ({entries[rel_zip][1]:,} B compressed)")

    missing = set(wanted) - set(resolved)
    if missing:
        sys.exit(f"Could not locate {len(missing)} required table(s) in data/latest.json: {sorted(missing)}")

    for rel_zip, (pid, mode, src, meta) in resolved.items():
        kind, fname = wanted[rel_zip]
        dest = DATA_DIR / kind / fname
        dest.parent.mkdir(parents=True, exist_ok=True)
        if mode == "local":
            shutil.copy2(src, dest)
        else:
            assert meta is not None
            dest.write_bytes(_download_zip_entry(src, rel_zip, meta))

    meta_out = {
        "revision": manifest.get("revision"),
        "version": manifest.get("version"),
        "sources": {wanted[k][1]: v[0] for k, v in resolved.items()},
    }
    (DATA_DIR / "sync_meta.json").write_text(json.dumps(meta_out, indent=2) + "\n", encoding="utf-8")
    print(f"\nSynced {len(resolved)} tables into {DATA_DIR} (manifest revision {manifest.get('revision')}).")


def nd(name: str, kind: str = "mst_decoded") -> list[dict]:
    path = DATA_DIR / kind / f"{name}.ndjson"
    if not path.exists():
        sys.exit(
            f"Missing cached table: {path}\n"
            "Run: python3 .agents/skills/ffbe-bis-team-guide/scripts/audit_build.py --sync-data"
        )
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


class GameData:
    def __init__(self) -> None:
        meta_path = DATA_DIR / "sync_meta.json"
        if meta_path.exists() and MANIFEST_PATH.exists():
            cached_rev = json.loads(meta_path.read_text(encoding="utf-8")).get("revision")
            live_rev = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("revision")
            if cached_rev != live_rev:
                print(
                    f"[note] Cached bis_data is revision {cached_rev}, while data/latest.json is revision {live_rev}. "
                    "Run with --sync-data to refresh.",
                    file=sys.stderr,
                )

        self.U = {r["3HriTp6B"]: r for r in nd("F_UNIT_MST")}
        self.AB = {r["Ga5V42LZ"]: r for r in nd("F_ABILITY_MST")}
        self.EQ = {r["J1YX9kmM"]: r for r in nd("F_EQUIP_ITEM_MST")}
        self.MAT = {r["H5jBL0Vf"]: r for r in nd("F_MATERIA_MST")}
        self.LS = {r["Uv6Rj1b0"]: r for r in nd("F_LEADER_SKILL_MST")}
        self.UN = {r["key"]: r["v"][0] for r in nd("F_TEXT_UNITS_NAME", "text_decoded")}
        self.EN = {r["key"]: r["v"][0] for r in nd("F_TEXT_ITEM_EQUIP_NAME", "text_decoded")}
        self.AN = {r["key"]: r["v"][0] for r in nd("F_TEXT_ABILITY_NAME", "text_decoded")}
        self.AD = {r["key"]: r["v"][0] for r in nd("F_TEXT_ABILITY_EXPLAIN_SHORT", "text_decoded")}

        self.VCL: dict[str, list[dict]] = collections.defaultdict(list)
        for r in nd("F_VISION_CARD_LV_ACQUIRE_MST"):
            self.VCL[r["5giCMUd2"]].append(r)

        ctxt = {r["key"]: r["v"][0] for r in nd("F_TEXT_VISION_CARD_ABILITY_ACT_COND", "text_decoded")}
        self.VC_COND = {
            (r["5giCMUd2"], r["a4hXTIm0"]): ctxt.get(r["6uvHX2JG"], r["6uvHX2JG"])
            for r in nd("F_VISION_CARD_ABILITY_ACT_COND_MST")
        }

        self.LV: dict[str, list[dict]] = collections.defaultdict(list)
        for r in nd("F_UNIT_SERIES_LV_ACQUIRE_MST"):
            self.LV[r["woghJa61"]].append(r)

        self.SUB_BY_UNIT: dict[tuple[str, str], str] = {}
        self.SUB_ANY: dict[str, str] = {}
        for r in nd("F_SUBLIMATION_RECIPE_MST"):
            old_a, new_a = r.get("hxu12ZFS", ""), r.get("Q1n9iYgz", "")
            if not old_a or not new_a:
                continue
            units = [x for x in (r.get("25oxcKwN") or "").split(",") if x]
            if units:
                for uid in units:
                    self.SUB_BY_UNIT[(uid, old_a)] = new_a
            else:
                self.SUB_ANY[old_a] = new_a

    def max_sublimation(self, uid: str, series_id: str, ab_id: str) -> str:
        seen = {ab_id}
        cur = ab_id
        while True:
            nxt = self.SUB_BY_UNIT.get((uid, cur)) or self.SUB_BY_UNIT.get((series_id, cur)) or self.SUB_ANY.get(cur)
            if not nxt or nxt in seen:
                break
            seen.add(nxt)
            cur = nxt
        return cur

    def unit_kit(self, uid: str) -> list[str]:
        form = self.U[uid]
        rar = int(form["9fW0TePj"])
        nv = int(form.get("5Mgpv8hJ") or 0)
        out = []
        for r in self.LV[form["woghJa61"]]:
            if int(r["2EusAP6T"] or 0) > rar:
                continue
            if r["5Mgpv8hJ"] == "1" and nv < 1:
                continue
            if r["59kRbpKz"] == "1" and nv < 2:
                continue
            if int(r["7wV3QZ80"] or 0) <= 130 and int(r["f8vk4JrD"] or 0) <= 3:
                for a in r["1Zsh27mS"].split(","):
                    if a:
                        out.append(self.max_sublimation(uid, form["woghJa61"], a))
        return out

    def eval_ability(self, ab_id: str, ctx: dict) -> collections.Counter:
        r = self.AB.get(ab_id)
        if not r or r.get("Isb1GDe2") != "4":
            return collections.Counter()
        units = r.get("6p90IFnC", "")
        if units and ctx["unit"] not in units.split(","):
            return collections.Counter()

        cond = r.get("t5Q4wZ7v", "")
        if cond:
            tokens = [x for x in cond.split(",") if x]
            eq_conds = [re.match(r"6@(\d+):(\d+)@", c) for c in tokens]
            if all(eq_conds):
                if not any(
                    m.group(2) in {"21": ctx["equips"], "22": ctx["materia"], "27": {ctx.get("vc")}}.get(m.group(1), set())
                    for m in eq_conds
                ):
                    return collections.Counter()
            else:
                for c in tokens:
                    m = re.match(r"6@(\d+):(\d+)@", c)
                    if m and m.group(2) not in {"21": ctx["equips"], "22": ctx["materia"], "27": {ctx.get("vc")}}.get(m.group(1), set()):
                        return collections.Counter()

        out: collections.Counter = collections.Counter()
        for t, p in zip(r.get("2kq0BpnD", "").split("@"), r.get("Ha9G5sCS", "").split("@")):
            if not t:
                continue
            v = p.split(",")
            try:
                if t == "1":
                    for s, x in zip(STAT, v[:6]):
                        out[s + "%"] += int(x)
                elif t == "6" and v[0] in ctx["wtypes"]:
                    for s, x in zip(["ATK", "DEF", "MAG", "SPR"], v[1:5]):
                        out[s + "%"] += int(x)
                elif t == "89":
                    for s, x in zip(STAT, v[:6]):
                        out[s + "_flat"] += int(x)
                elif t == "13" and not ctx["dw"] and ctx["has_weapon"]:
                    if v[2] == "2" or not ctx["twohand"]:
                        out["TDH_ATK"] += int(v[0])
                elif t == "70" and not ctx["dw"] and ctx["has_weapon"]:
                    if len(v) < 3 or v[2] == "2" or not ctx["twohand"]:
                        out["TDH_MAG"] += int(v[0])
                elif t == "69" and ctx["dw"]:
                    key = {"1": "TDW_ATK", "2": "TDW_DEF", "3": "TDW_MAG", "4": "TDW_SPR"}.get(v[0])
                    if key:
                        out[key] += int(v[1])
                elif t == "68":
                    out["LB%"] += int(v[0])
                elif t == "98":
                    out["CHAIN%"] += int(v[1])
                elif t == "74" and (set(v[0].split("&")) & ctx["equips"]):
                    for s, x in zip(["ATK", "DEF", "MAG", "SPR", "HP", "MP"], v[1:7]):
                        out[s + "%"] += int(x)
            except Exception:
                pass
        return out

    def audit_build(self, spec: dict) -> None:
        name = spec["name"]
        uid = str(spec["unit_id"])
        primary = spec.get("primary", "ATK")
        weapons = [str(x) for x in spec.get("weapons", []) if x]
        armors = [str(x) for x in spec.get("armors", []) if x]
        materias = [str(x) for x in spec.get("materias", []) if x]
        ex_mat = str(spec["ex_materia"]) if spec.get("ex_materia") else None
        vc_id = str(spec["vision_card"]) if spec.get("vision_card") else None

        form = self.U[uid]
        nv = int(form.get("5Mgpv8hJ") or 0)
        stat_cap = 600 if nv >= 2 else 400
        eqs = weapons + armors
        mats = materias + ([ex_mat] if ex_mat else [])
        dw = len(weapons) == 2
        twohand = len(weapons) == 1 and self.EQ[weapons[0]].get("fUnkv59o") == "1"

        ctx = dict(
            unit=uid,
            wtypes={self.EQ[w]["8DZGF4Nn"] for w in weapons},
            equips=set(eqs),
            materia=set(mats),
            vc=vc_id,
            twohand=twohand,
            dw=dw,
            has_weapon=bool(weapons),
        )

        innate = collections.Counter()
        for a in self.unit_kit(uid):
            innate += self.eval_ability(a, ctx)

        gear = collections.Counter()
        for e in eqs:
            for a in self.EQ[e].get("t42Xb3jV", "").split(","):
                if a:
                    gear += self.eval_ability(a, ctx)
        for m in mats:
            for a in self.MAT[m].get("t42Xb3jV", "").split(","):
                if a:
                    gear += self.eval_ability(a, ctx)
        if vc_id:
            for r in self.VCL[vc_id]:
                if int(r["7wV3QZ80"]) <= 10:
                    for a in r["1Zsh27mS"].split(","):
                        if not a:
                            continue
                        cond = self.VC_COND.get((vc_id, a), "")
                        if cond and "FFBE" in cond and form.get("taQ69cIx") != "11001":
                            continue
                        gear += self.eval_ability(a, ctx)

        tot = innate + gear
        td_key = ("TDW_" if dw else "TDH_") + primary
        flags = []
        if tot[primary + "%"] < stat_cap:
            flags.append(f"SHORT {primary}%({tot[primary+'%']}/{stat_cap})")
        if tot[td_key] < 400:
            flags.append(f"SHORT {td_key}({tot[td_key]}/400)")
        if tot["LB%"] < 300:
            flags.append(f"SHORT LB({tot['LB%']}/300)")
        if tot["CHAIN%"] < 200:
            flags.append(f"SHORT CHAIN({tot['CHAIN%']}/200)")

        tenets = []
        for e in eqs:
            en = self.EN.get("MST_EQUIP_ITEM_NAME_" + e, "")
            if "Celestite" in en:
                for t in COW_TENETS:
                    if en.startswith(t):
                        tenets.append(t)
        dups = [t for t, c in collections.Counter(tenets).items() if c > 1]
        if dups:
            flags.append(f"DUP_COW_TENET({','.join(dups)})")

        status = "  OK" if not flags else "  <-- " + ", ".join(flags)
        print(
            f"{name:30s} [NV{'+' if nv >= 2 else ' '} {primary}] "
            f"| {primary}%:{tot[primary+'%']:4d}/{stat_cap} "
            f"| {td_key}:{tot[td_key]:3d}/400 "
            f"| LB:{tot['LB%']:3d}/300 | Ch:+{tot['CHAIN%']:3d}/200{status}"
        )

    def survey(self, series: str | None, category: str | None, limit: int = 25) -> None:
        hits = []
        for uid, r in self.U.items():
            if int(r.get("5Mgpv8hJ") or 0) < 1 or r.get("I3SKJ4q0") == "1":
                continue
            if series and r.get("taQ69cIx") != series:
                continue
            if category and category not in r.get("GPUkhv72", "").split(","):
                continue
            atk = int(r["o7Ynu1XP"].split(",")[1])
            mag = int(r["Y9H6TWnv"].split(",")[1])
            spr = int(r["sa8Ewx3H"].split(",")[1])
            nv = int(r.get("5Mgpv8hJ") or 0)
            ls = self.LS.get(r.get("Uv6Rj1b0", ""), {})
            ls_ab = ls.get("Ga5V42LZ", "")
            ls_txt = self.AD.get("MST_ABILITY_SHORTDESCRIPTION_" + ls_ab, "") if ls_ab else ""
            hits.append((nv, max(atk, mag, spr), uid, self.UN.get("MST_UNIT_NAME_" + uid, uid), atk, mag, spr, ls_txt))
        hits.sort(reverse=True)
        print(f"Found {len(hits)} NV/NV+ units (showing top {min(limit, len(hits))}):")
        for x in hits[:limit]:
            print(f"  NV{'+' if x[0] >= 2 else ' '} {x[2]} {x[3]:40s} ATK={x[4]:3d} MAG={x[5]:3d} SPR={x[6]:3d} | LS: {x[7][:90]}")


    def export_web_bundle(self, out_dir: Path) -> None:
        """Export compact plain-English catalogs for NotebookLM/Gemini + raw zip for Gem code execution."""
        out_dir.mkdir(parents=True, exist_ok=True)

        # 1. Plain-English NV / NV+ Unit Catalog
        unit_rows = []
        for uid, r in self.U.items():
            nv = int(r.get("5Mgpv8hJ") or 0)
            if nv < 1 or r.get("I3SKJ4q0") == "1":
                continue
            name = self.UN.get("MST_UNIT_NAME_" + uid, uid)
            atk = int(r["o7Ynu1XP"].split(",")[1])
            mag = int(r["Y9H6TWnv"].split(",")[1])
            dfs = int(r["6tyb58Kc"].split(",")[1])
            spr = int(r["sa8Ewx3H"].split(",")[1])
            series = r.get("taQ69cIx", "")
            cats = r.get("GPUkhv72", "")
            ls = self.LS.get(r.get("Uv6Rj1b0", ""), {})
            ls_ab = ls.get("Ga5V42LZ", "")
            ls_txt = self.AD.get("MST_ABILITY_SHORTDESCRIPTION_" + ls_ab, "").replace("<br>", " / ") if ls_ab else ""

            # Evaluate unconditional innate passives (both TDH and TDW contexts so reader sees kit style)
            kit = self.unit_kit(uid)
            ctx_tdh = dict(unit=uid, wtypes=set(), equips=set(), materia=set(), vc=None, twohand=True, dw=False, has_weapon=True)
            ctx_tdw = dict(unit=uid, wtypes=set(), equips=set(), materia=set(), vc=None, twohand=False, dw=True, has_weapon=True)
            inn_tdh, inn_tdw = collections.Counter(), collections.Counter()
            actives = []
            for a in kit:
                ab = self.AB.get(a)
                if not ab:
                    continue
                if ab.get("Isb1GDe2") == "4":
                    inn_tdh += self.eval_ability(a, ctx_tdh)
                    inn_tdw += self.eval_ability(a, ctx_tdw)
                else:
                    an = self.AN.get("MST_ABILITY_NAME_" + a, "")
                    if an and an not in actives:
                        actives.append(an)

            td_parts = []
            for k in ("TDH_ATK", "TDH_MAG"):
                if inn_tdh[k]:
                    td_parts.append(f"{k}:{inn_tdh[k]}%")
            for k in ("TDW_ATK", "TDW_MAG"):
                if inn_tdw[k]:
                    td_parts.append(f"{k}:{inn_tdw[k]}%")
            td_str = ",".join(td_parts) or "-"

            tmr = r.get("m5f9xN1q", "") or r.get("uR25aX0k", "")
            stmr = r.get("7q3y9W2v", "")
            unit_rows.append((
                nv, max(atk, mag, spr), uid, name, series, cats,
                atk, mag, dfs, spr,
                inn_tdh["ATK%"], inn_tdh["MAG%"], inn_tdh["LB%"], inn_tdh["CHAIN%"],
                td_str, ls_txt[:140], ", ".join(actives[:12]),
            ))

        unit_rows.sort(reverse=True)
        lines = [
            "# FFBE Exvius Custom — NV & NV+ Unit Catalog (Pre-Decoded)\n",
            f"Total NV/NV+ base units: {len(unit_rows)}\n",
            "| Tier | ID | Name | Series | Categories | Base A/M/D/S | Innate A%/M%/LB%/Ch% | Innate TD | Leader Skill | Key Active Skills |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for x in unit_rows:
            tier = "NV+" if x[0] >= 2 else "NV"
            lines.append(
                f"| {tier} | `{x[2]}` | {x[3]} | `{x[4]}` | `{x[5]}` | "
                f"{x[6]}/{x[7]}/{x[8]}/{x[9]} | {x[10]}/{x[11]}/{x[12]}/+{x[13]} | "
                f"{x[14]} | {x[15]} | {x[16]} |"
            )
        units_md = out_dir / "nv_units_catalog.md"
        units_md.write_text("\n".join(lines) + "\n", encoding="utf-8")

        # 2. Plain-English Top Gear, Materia & Vision Cards Catalog
        g_lines = ["# FFBE Exvius Custom — Top Equipment, Materia & Vision Cards (Pre-Decoded)\n"]

        # Equipment: include high-stat weapons/armor (>= 150 ATK/MAG/DEF/SPR or Celestite/Dark/STMR-tier >= 100)
        eq_rows = []
        ctx_any = dict(unit="", wtypes=set(), equips=set(), materia=set(), vc=None, twohand=True, dw=False, has_weapon=True)
        for eid, r in self.EQ.items():
            en = self.EN.get("MST_EQUIP_ITEM_NAME_" + eid, "")
            if not en:
                continue
            atk = int(r.get("o7Ynu1XP") or 0)
            dfs = int(r.get("6tyb58Kc") or 0)
            mag = int(r.get("Y9H6TWnv") or 0)
            spr = int(r.get("sa8Ewx3H") or 0)
            top_stat = max(atk, dfs, mag, spr)
            if top_stat < 100 and "Celestite" not in en:
                continue
            twoh = "2H" if r.get("fUnkv59o") == "1" else "1H"
            etype = r.get("8DZGF4Nn", "")
            ab_names = [self.AN.get("MST_ABILITY_NAME_" + a, a) for a in r.get("t42Xb3jV", "").split(",") if a]
            eq_rows.append((top_stat, eid, en, etype, twoh, atk, mag, dfs, spr, ", ".join(ab_names[:4])))
        eq_rows.sort(reverse=True)
        g_lines.append(f"## High-Tier Equipment ({len(eq_rows)} items)\n")
        g_lines.append("| ID | Name | Type | Hand | A/M/D/S | Passives |")
        g_lines.append("|---|---|---|---|---|---|")
        for x in eq_rows[:450]:
            g_lines.append(f"| `21:{x[1]}` | {x[2]} | `{x[3]}` | {x[4]} | {x[5]}/{x[6]}/{x[7]}/{x[8]} | {x[9]} |")

        # Materia: include any materia granting >= 50% stat, TDH/TDW, LB, Chain, flat stats, or EX slot
        mat_rows = []
        for mid, r in self.MAT.items():
            ab_ids = [a for a in r.get("t42Xb3jV", "").split(",") if a]
            if not ab_ids:
                continue
            c_tdh, c_tdw = collections.Counter(), collections.Counter()
            for a in ab_ids:
                c_tdh += self.eval_ability(a, ctx_any)
                c_tdw += self.eval_ability(a, {**ctx_any, "dw": True, "twohand": False})
            score = max(c_tdh["ATK%"], c_tdh["MAG%"], c_tdh["LB%"], c_tdh["TDH_ATK"], c_tdh["TDH_MAG"], c_tdw["TDW_ATK"], c_tdw["TDW_MAG"], c_tdh["ATK_flat"], c_tdh["CHAIN%"])
            is_ex = r.get("g5bs7Y4j") == "1"
            if score < 60 and not is_ex:
                continue
            mname = self.AN.get("MST_ABILITY_NAME_" + ab_ids[0], mid)
            parts = []
            for k in ("ATK%", "MAG%", "DEF%", "SPR%", "LB%", "CHAIN%", "TDH_ATK", "TDH_MAG", "ATK_flat", "MAG_flat"):
                if c_tdh[k]:
                    parts.append(f"{k}:{c_tdh[k]}")
            for k in ("TDW_ATK", "TDW_MAG"):
                if c_tdw[k]:
                    parts.append(f"{k}:{c_tdw[k]}")
            mat_rows.append((1 if is_ex else 0, score, mid, mname, "EX" if is_ex else "Mat", ", ".join(parts)))
        mat_rows.sort(reverse=True)
        g_lines.append(f"\n## Top Materia & EX Abilities ({min(len(mat_rows), 350)} shown)\n")
        g_lines.append("| ID | Name | Slot | Effects |")
        g_lines.append("|---|---|---|---|")
        for x in mat_rows[:350]:
            g_lines.append(f"| `22:{x[2]}` | {x[3]} | {x[4]} | {x[5]} |")

        # Vision Cards
        vc_rows = []
        for vc_id, rows in sorted(self.VCL.items()):
            ab_parts = []
            for r in rows:
                for a in r.get("1Zsh27mS", "").split(","):
                    if not a:
                        continue
                    an = self.AN.get("MST_ABILITY_NAME_" + a, a)
                    cond = self.VC_COND.get((vc_id, a), "")
                    ab_parts.append(f"{an} ({cond})" if cond else an)
            if ab_parts:
                vc_rows.append((vc_id, " · ".join(ab_parts[:4])))
        g_lines.append(f"\n## Vision Cards ({len(vc_rows)} cards)\n")
        g_lines.append("| ID | Passives & Conditions |")
        g_lines.append("|---|---|")
        for vc_id, desc in vc_rows:
            g_lines.append(f"| `27:{vc_id}` | {desc} |")

        gear_md = out_dir / "top_gear_materia_vc.md"
        gear_md.write_text("\n".join(g_lines) + "\n", encoding="utf-8")

        # 3. Single compressed zip of the 14 raw .ndjson tables (for Web Gemini Gem Python sandbox)
        raw_zip = out_dir / "bis_data_raw.zip"
        with zipfile.ZipFile(raw_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for kind, fname in REQUIRED_TABLES:
                src = DATA_DIR / kind / fname
                if src.exists():
                    zf.write(src, f"{kind}/{fname}")
            meta = DATA_DIR / "sync_meta.json"
            if meta.exists():
                zf.write(meta, "sync_meta.json")

        print(f"Exported Web Gemini / NotebookLM bundle into {out_dir}:")
        for f in (units_md, gear_md, raw_zip):
            print(f"  {f.name:28s} {f.stat().st_size / 1024:,.1f} KB")


def main() -> None:
    p = argparse.ArgumentParser(description="FFBE BiS Guide Survey & Audit Tool (Exvius Custom)")
    p.add_argument("--sync-data", action="store_true", help="Sync the 14 required .ndjson tables from data/latest.json into .build/cache/bis_data/")
    p.add_argument("--export-web-bundle", metavar="DIR", nargs="?", const="dist/web-bis-bundle", help="Export compact NotebookLM/Gemini catalogs + raw zip (default: dist/web-bis-bundle)")
    p.add_argument("--series", help="Game series ID (e.g. 10008 for FFVIII, 10015 for FFXV)")
    p.add_argument("--category", help="Sub-category ID (e.g. 40000012 for Anniversary (JP), 40000026 for The Guardians)")
    p.add_argument("--audit", help="Path to JSON file containing a list of build specs to audit")
    args = p.parse_args()

    if args.sync_data:
        sync_data()
    if args.series or args.category or args.audit or args.export_web_bundle:
        gd = GameData()
        if args.series or args.category:
            gd.survey(args.series, args.category)
        if args.audit:
            builds = json.loads(Path(args.audit).read_text(encoding="utf-8"))
            for b in builds:
                gd.audit_build(b)
        if args.export_web_bundle:
            gd.export_web_bundle(ROOT / args.export_web_bundle)


if __name__ == "__main__":
    main()
