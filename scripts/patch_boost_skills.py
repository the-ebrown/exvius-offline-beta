#!/usr/bin/env python3
"""Rebuild JP-only Boost Skill passives (effects 109, 110, 111) using Global ver.9.0.0
native battle-start autocast (eff=103) + HP barrier (127) + LB fill (125) + MP restore (64)
+ delayed casts (132), layered cleanly on top of custom-r1 & custom-r2.

Fixes all 10 Boost Skill rows using 109/110/111 across the entire beta:
- 1800030069 (Rain & Lasswell): 10M HP barrier (5T) + LB MAX (turns 1-5)
- 1800015526 (Taivas, Rhus, Destined Lasswell, Ashen King Mont, Papuwa): LB MAX (turns 1-3)
- 1800016583 (Departure Rain, Determined Rain, Cloud & Zack): 10M HP barrier (3T) + LB MAX (turns 1-3)
- 1800018225 (Moon-Guided Paladin Cecil): 10M HP barrier (4T)
- 1800018250 (Power Beyond God Fei): LB MAX (turns 1-3)
- 1800018242 (Noble Dragoon Kain): LB MAX (turns 1-3)
- 1800018388 (Legend of Origin Snovlinka): 10M HP barrier (3T)
- 1800018366 (Light that Weaves Bonds Fina): 100% MP refill (turns 1-4)
- 1800018219 (Nike, Journey Seeker Bartz): 100% MP refill (turns 1-4)
- 1800018244 (Noble Princess Garnet): 100% MP refill (turns 1-4)

Usage:
  python3 scripts/patch_boost_skills.py \\
    --base-r1 mods/custom-r1 \\
    --base-r2 mods/custom-r2 \\
    --out mods/custom-r4
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from patch_ability_awakenings import patch_mst_text_bin  # noqa: E402


def make_cast_row(
    aid: str,
    name: str,
    effs: list[str],
    args: list[str],
    targets: list[str] | None = None,
    areas: list[str] | None = None,
    elem: str = "0,0,0,0,0,0,0,0",
    frames: str = "",
    vfx: str = "",
    icon: str = "700000004",
) -> dict:
    n = len(effs)
    if targets is None:
        targets = ["3"] * n
    if areas is None:
        areas = ["0"] * n
    return {
        "Ga5V42LZ": aid,
        "G4L0YIB2": name,
        "52KBR9qV": "10",
        "Z0EN6jSh": aid,
        "8cY9hejo": "0",
        "6p90IFnC": "",
        "a4hXTIm0": "@".join(targets),
        "oPD4yL58": "@".join(areas),
        "oL6zdpD0": "3",
        "Jn6BbR2P": elem,
        "Isb1GDe2": "4",
        "J35nicFV": "0",
        "z1q8AIXD": "1",
        "yjY4GK3X": "4",
        "aR5i4ewA": "0",
        "KosY4a18": "2",
        "Af2Pc0Jz": "4",
        "2kq0BpnD": "@".join(effs),
        "PI18xnkD": "@".join(["0"] * n),
        "Ha9G5sCS": "@".join(args),
        "H4zD2IQ5": "0",
        "5w1o9DPV": "2",
        "5A8SmwyC": vfx,
        "a9DvZ70c": frames,
        "7irj9hAb": "0,0,1,0",
        "0HUPxDf1": icon,
        "t5Q4wZ7v": "",
        "fwChg17k": "0",
        "iUIxB65H": "0",
        "58bfqWsR": "1",
        "Q9uV5zqc": "",
        "6ZEyK95f": "",
        "n1eAG69i": "",
        "juA0Z4m7": "",
        "5c3dU9nP": "0",
        "U45hAmrX": "0",
        "c8UAx3HX": "0",
    }


def convert_to_autocast_passive(orig: dict, helper_id: str) -> dict:
    """Convert a JP Boost Skill passive into a Global ver.9.0.0 eff=103 battle-start autocast."""
    r = dict(orig)
    r["a4hXTIm0"] = "1"
    r["oPD4yL58"] = "2"
    r["oL6zdpD0"] = "3"
    r["yjY4GK3X"] = "1"
    r["5w1o9DPV"] = "3"
    r["2kq0BpnD"] = "103"
    r["PI18xnkD"] = "0"
    r["Ha9G5sCS"] = f"{helper_id},0,1"
    # Remove JP-only fields if any caused issues in Global
    return r


# follow_up: None or (dmg_type "phys"|"mag", mod_x100, elem_csv, turns, atk_name)
# (boost_id, cast_name, barrier_turns, lb_turns, mp_turns, cd_turns, follow_up, short_desc)
SPECS = [
    ("1800030069", "Boost Skill: Knights' Guard", 5, 5, 0, 0, None, "At the start of battle: grant a 10,000,000 HP barrier to the caster for 5 turns, and fill the caster's LB gauge at the start of turns 1 to 5"),
    ("1800015526", "Boost Skill: LB Max", 0, 3, 0, 0, None, "At the start of battle, fill the caster's LB gauge to max at the start of turns 1 to 3"),
    ("1800016583", "Boost Skill: Guard & LB Max", 3, 3, 0, 0, None, "At the start of battle: grant a 10,000,000 HP barrier to the caster for 3 turns, and fill the caster's LB gauge at the start of turns 1 to 3"),
    ("1800018225", "Boost Skill: HP Barrier", 4, 0, 0, 0, None, "At the start of battle, grant a 10,000,000 HP barrier to the caster for 4 turns"),
    ("1800018250", "Boost Skill: LB Max", 0, 3, 0, 0, None, "At the start of battle, fill the caster's LB gauge to max at the start of turns 1 to 3"),
    ("1800018242", "Boost Skill: Thunder Strike", 0, 3, 0, 0, ("phys", 150000, "0,0,1,0,0,0,0,0", 3, "Boost Skill: Thunder Strike"), "At the start of turns 1 to 3: fill caster's LB gauge to max and deal lightning physical damage (1500x) to all enemies"),
    ("1800018388", "Boost Skill: Crimson Flare", 3, 0, 0, 0, ("phys", 150000, "1,0,0,0,0,0,0,0", 3, "Boost Skill: Crimson Flare"), "At the start of battle: grant a 10,000,000 HP barrier (3T) and deal fire physical damage (1500x) to all enemies at the start of turns 1 to 3"),
    ("1800018366", "Boost Skill: Radiant Surge", 0, 0, 4, 0, ("mag", 150000, "0,0,0,0,0,0,1,0", 3, "Boost Skill: Radiant Surge"), "At the start of turns 1 to 4: restore caster's MP to 100%; at the start of turns 1 to 3: deal light magic damage (1500x) to all enemies"),
    ("1800018219", "Boost Skill: MP Refill", 0, 0, 4, 0, None, "At the start of battle, restore the caster's MP to 100% at the start of turns 1 to 4"),
    ("1800018244", "Boost Skill: MP Refill", 0, 0, 4, 0, None, "At the start of battle, restore the caster's MP to 100% at the start of turns 1 to 4"),
    ("1800018243", "Boost Skill: Cooldown Reset", 0, 0, 0, 4, None, "At the start of battle, reduce cooldown timers of the caster's special abilities by 99 turns at the start of turns 1 to 4"),
    ("1800016587", "Boost Skill: Darkness", 0, 0, 0, 0, ("phys", 150000, "0,0,0,0,0,0,0,1", 3, "Boost Skill: Darkness"), "At the start of turns 1 to 3: deal dark physical damage (1500x) to all enemies"),
    ("1800018321", "Boost Skill: Azure Slash", 0, 0, 0, 0, ("phys", 225000, "0,1,0,0,0,0,0,0", 3, "Boost Skill: Azure Slash"), "At the start of turns 1 to 3: deal ice physical damage (2250x) to all enemies"),
]


def main() -> None:
    ap = argparse.ArgumentParser(description="Build Exvius Custom Boost Skill fix overlay pack.")
    ap.add_argument("--base-r1", type=Path, required=True, help="mods/custom-r1 directory")
    ap.add_argument("--base-r2", type=Path, required=True, help="mods/custom-r2 directory")
    ap.add_argument("--out", type=Path, required=True, help="Staging output directory (e.g. mods/custom-r4)")
    args = ap.parse_args()

    # Load baseline tables from custom-r1 and custom-r2 so we preserve Daisy's fix + JP base-tier remaps
    ab_lines = [json.loads(l) for l in open(args.base_r1 / "static/mst_decoded/F_ABILITY_MST.ndjson") if l.strip()]
    ab_by_id = {r["Ga5V42LZ"]: r for r in ab_lines}
    exp_lines = [json.loads(l) for l in open(args.base_r2 / "static/mst_decoded/F_ABILITY_EXPLAIN_MST.ndjson") if l.strip()]
    ab_name_rows = [json.loads(l) for l in open(args.base_r1 / "static/text_decoded/F_TEXT_ABILITY_NAME.ndjson") if l.strip()]
    ab_short_rows = [json.loads(l) for l in open(args.base_r1 / "static/text_decoded/F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson") if l.strip()]

    # Allocate fresh helper IDs starting at 1899000100 (guaranteed collision-free)
    next_id = 1899000100
    def alloc_id() -> str:
        nonlocal next_id
        while str(next_id) in ab_by_id:
            next_id += 1
        s = str(next_id)
        next_id += 1
        return s

    new_ab_rows = []
    new_exp_rows = []
    new_name_entries = []   # (key, val)
    new_short_entries = []  # (key, val)

    # Shared delayed single-turn LB fill (1..4 turns delay) and MP refill (1..3 turns delay)
    lb_delay_ids = []
    for d in range(1, 5):
        did = alloc_id()
        row = make_cast_row(did, "Boost Skill: Limit Charge", ["125"], ["6000,6000"])
        new_ab_rows.append(row)
        ab_by_id[did] = row
        new_exp_rows.append({"Ga5V42LZ": did, "T7aEx3Mj": "Fill caster's LB gauge to max"})
        new_name_entries.append((f"MST_ABILITY_NAME_{did}", "Boost Skill: Limit Charge"))
        new_short_entries.append((f"MST_ABILITY_SHORTDESCRIPTION_{did}", "Fill caster's LB gauge to max"))
        lb_delay_ids.append(did)

    mp_delay_ids = []
    for d in range(1, 4):
        did = alloc_id()
        row = make_cast_row(did, "Boost Skill: MP Refill", ["64"], ["0,100"])
        new_ab_rows.append(row)
        ab_by_id[did] = row
        new_exp_rows.append({"Ga5V42LZ": did, "T7aEx3Mj": "Restore caster's MP to 100%"})
        new_name_entries.append((f"MST_ABILITY_NAME_{did}", "Boost Skill: MP Refill"))
        new_short_entries.append((f"MST_ABILITY_SHORTDESCRIPTION_{did}", "Restore caster's MP to 100%"))
        mp_delay_ids.append(did)

    cd_delay_ids = []
    for d in range(1, 4):
        did = alloc_id()
        row = make_cast_row(did, "Boost Skill: Cooldown Reset", ["170"], ["99,0"])
        new_ab_rows.append(row)
        ab_by_id[did] = row
        new_exp_rows.append({"Ga5V42LZ": did, "T7aEx3Mj": "Reduce cooldown timers of caster's abilities by 99 turns"})
        new_name_entries.append((f"MST_ABILITY_NAME_{did}", "Boost Skill: Cooldown Reset"))
        new_short_entries.append((f"MST_ABILITY_SHORTDESCRIPTION_{did}", "Reduce cooldown timers of caster's abilities by 99 turns"))
        cd_delay_ids.append(did)

    # Build each Boost Skill's battle-start cast helper and rewrite the passive row in-place
    patched_ids = []
    for boost_id, cast_name, bar_t, lb_t, mp_t, cd_t, follow_up, desc in SPECS:
        assert boost_id in ab_by_id, f"Missing Boost Skill {boost_id}"
        hid = alloc_id()
        effs: list[str] = []
        cargs: list[str] = []
        targets: list[str] = []
        areas: list[str] = []
        elem = "0,0,0,0,0,0,0,0"
        frames = ""
        vfx = ""
        if bar_t > 0:
            effs.append("127")
            cargs.append(f"10000000,{bar_t},1")
            targets.append("3")
            areas.append("0")
        if lb_t > 0:
            effs.append("125")
            cargs.append("6000,6000")
            targets.append("3")
            areas.append("0")
            for delay in range(1, lb_t):
                did = lb_delay_ids[delay - 1]
                effs.append("132")
                cargs.append(f"{did},0,{delay},100,0,{did}")
                targets.append("3")
                areas.append("0")
        if mp_t > 0:
            effs.append("64")
            cargs.append("0,100")
            targets.append("3")
            areas.append("0")
            for delay in range(1, mp_t):
                did = mp_delay_ids[delay - 1]
                effs.append("132")
                cargs.append(f"{did},0,{delay},100,0,{did}")
                targets.append("3")
                areas.append("0")
        if cd_t > 0:
            effs.append("170")
            cargs.append("99,0")
            targets.append("3")
            areas.append("0")
            for delay in range(1, cd_t):
                did = cd_delay_ids[delay - 1]
                effs.append("132")
                cargs.append(f"{did},0,{delay},100,0,{did}")
                targets.append("3")
                areas.append("0")
        if follow_up is not None:
            dmg_type, mod, elem, dmg_turns, atk_name = follow_up
            dmg_eff = "1" if dmg_type == "phys" else "15"
            dmg_arg = f"0,0,0,0,0,0,{mod},0" if dmg_type == "phys" else f"0,0,0,0,0,{mod},0"
            atk_vfx = "40:870001851:1:2:0" if dmg_type == "phys" else "40:870001644:2:1:0&40:870001645:1:1:0"
            atk_frames = "42:100:2:2"
            # Turn 1 direct AoE hit
            effs.append(dmg_eff)
            cargs.append(dmg_arg)
            targets.append("1")
            areas.append("2")
            frames = atk_frames
            vfx = atk_vfx
            # Turns 2..dmg_turns delayed AoE hits
            for delay in range(1, dmg_turns):
                did = alloc_id()
                drow = make_cast_row(
                    did,
                    atk_name,
                    [dmg_eff],
                    [dmg_arg],
                    targets=["1"],
                    areas=["2"],
                    elem=elem,
                    frames=atk_frames,
                    vfx=atk_vfx,
                )
                new_ab_rows.append(drow)
                ab_by_id[did] = drow
                ddesc = f"Deal {mod // 100}x {'physical' if dmg_type == 'phys' else 'magic'} damage to all enemies"
                new_exp_rows.append({"Ga5V42LZ": did, "T7aEx3Mj": ddesc})
                new_name_entries.append((f"MST_ABILITY_NAME_{did}", atk_name))
                new_short_entries.append((f"MST_ABILITY_SHORTDESCRIPTION_{did}", ddesc))
                effs.append("132")
                cargs.append(f"{did},0,{delay},100,0,{did}")
                targets.append("3")
                areas.append("0")

        hrow = make_cast_row(hid, cast_name, effs, cargs, targets=targets, areas=areas, elem=elem, frames=frames, vfx=vfx)
        new_ab_rows.append(hrow)
        ab_by_id[hid] = hrow
        new_exp_rows.append({"Ga5V42LZ": hid, "T7aEx3Mj": desc})
        new_name_entries.append((f"MST_ABILITY_NAME_{hid}", cast_name))
        new_short_entries.append((f"MST_ABILITY_SHORTDESCRIPTION_{hid}", desc))

        # Replace passive row in ab_lines
        for i, row in enumerate(ab_lines):
            if row["Ga5V42LZ"] == boost_id:
                ab_lines[i] = convert_to_autocast_passive(row, hid)
                patched_ids.append(boost_id)
                break

    ab_lines.extend(new_ab_rows)
    exp_lines.extend(new_exp_rows)
    for k, v in new_name_entries:
        ab_name_rows.append({"key": k, "v": [v, v]})
    for k, v in new_short_entries:
        ab_short_rows.append({"key": k, "v": [v, v]})

    # Write output files
    for sub in ("static/mst_decoded", "static/text_decoded", "native/mst", "native/localized_texts/en"):
        (args.out / sub).mkdir(parents=True, exist_ok=True)

    ab_ndjson = ("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ab_lines) + "\n").encode("utf-8")
    exp_ndjson = ("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in exp_lines) + "\n").encode("utf-8")
    name_ndjson = ("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ab_name_rows) + "\n").encode("utf-8")
    short_ndjson = ("\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in ab_short_rows) + "\n").encode("utf-8")

    (args.out / "static/mst_decoded/F_ABILITY_MST.ndjson").write_bytes(ab_ndjson)
    (args.out / "static/mst_decoded/F_ABILITY_EXPLAIN_MST.ndjson").write_bytes(exp_ndjson)
    (args.out / "static/text_decoded/F_TEXT_ABILITY_NAME.ndjson").write_bytes(name_ndjson)
    (args.out / "static/text_decoded/F_TEXT_ABILITY_EXPLAIN_SHORT.ndjson").write_bytes(short_ndjson)

    (args.out / "native/mst/Ver669_TK61DudV.dat").write_bytes(ab_ndjson)
    (args.out / "native/mst/Ver404_7FGj2bCh.dat").write_bytes(exp_ndjson)

    # Append new text lines to custom-r1's Ver252 / Ver269 and patch custom-r1's mst_text.bin
    ver252 = (args.base_r1 / "native/localized_texts/en/Ver252_eSB5Ry3E.dat").read_bytes()
    ver269 = (args.base_r1 / "native/localized_texts/en/Ver269_8GJBzdQV.dat").read_bytes()
    if not ver252.endswith(b"\n"): ver252 += b"\n"
    if not ver269.endswith(b"\n"): ver269 += b"\n"
    for k, v in new_name_entries:
        ver252 += f"{k}^{v}^{v}\n".encode("utf-8")
    for k, v in new_short_entries:
        ver269 += f"{k}^{v}^{v}\n".encode("utf-8")

    (args.out / "native/localized_texts/en/Ver252_eSB5Ry3E.dat").write_bytes(ver252)
    (args.out / "native/localized_texts/en/Ver269_8GJBzdQV.dat").write_bytes(ver269)

    mt_base = (args.base_r1 / "native/localized_texts/en/mst_text.bin").read_bytes()
    mt_entries = [(1, k, v) for k, v in new_name_entries] + [(0, k, v) for k, v in new_short_entries]
    mt_patched = patch_mst_text_bin(mt_base, mt_entries, {0: len(ver269), 1: len(ver252)})
    (args.out / "native/localized_texts/en/mst_text.bin").write_bytes(mt_patched)

    print(f"Patched {len(patched_ids)} Boost Skills + added {len(new_ab_rows)} helper abilities (with explain + mst_text.bin) -> {args.out}")


if __name__ == "__main__":
    main()
