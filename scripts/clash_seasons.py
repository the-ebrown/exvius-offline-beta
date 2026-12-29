#!/usr/bin/env python3
"""End or reset Clash of Wills seasons inside a save's campaign.json (used by save_server.py).

Ending a season pays the original ranking rewards for that boss once, then puts the boss back to the state the
game itself writes for a boss never fought: level 1, no score. The rank paid depends on the highest level cleared:
level 99 is the top rank, and lower levels are spread evenly over the ranks below it.
"""
import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REWARDS = ROOT / "mods" / "clash" / "season_rewards.json"
MAX_LEVEL = 99


def load_rewards() -> dict:
    return json.loads(REWARDS.read_text(encoding="utf-8"))


def _first(season: dict, group: str) -> dict:
    rows = (season.get("groups") or {}).get(group) or []
    return rows[0] if rows else {}


def cleared_level(season: dict) -> int:
    return int(_first(season, "L6XRZb0z").get("RdD05iaE") or 0)


def unlocked_level(season: dict) -> int:
    return int(_first(season, "L6XRZb0z").get("CTnSr2yb") or 1)


def best_score(season: dict) -> int:
    return int(season.get("best_score") or _first(season, "AJb8pF71").get("7HSK9eBV") or 0)


def rank_index(cleared: int, ranks: int) -> int | None:
    """0 is the top rank. None when nothing was cleared: no result, no reward."""
    if cleared <= 0:
        return None
    if cleared >= MAX_LEVEL:
        return 0
    return min(ranks - 1, 1 + (MAX_LEVEL - 1 - cleared) * (ranks - 1) // (MAX_LEVEL - 1))


def season_payout(rewards: dict, dungeon: str, cleared: int) -> dict | None:
    ranks = rewards[dungeon]["ranks"]
    i = rank_index(cleared, len(ranks))
    return None if i is None else ranks[i]


def fresh_season(season: dict) -> dict:
    """The season as the game writes it for a boss not fought yet."""
    head = copy.deepcopy(_first(season, "L6XRZb0z"))
    if not head:
        raise ValueError("This Clash season has no boss data in the save.")
    head.update({"CTnSr2yb": "1", "RdD05iaE": "0", "SM7fdQe1": "1"})
    lots = season.get("pass") or f"0:{head['pvS5A4kE']}:4"
    return {
        "dungeon": str(season["dungeon"]),
        "groups": {
            "L6XRZb0z": [head],
            "x51bb135": copy.deepcopy(season["groups"].get("x51bb135") or [{"dc10ae96": "0", "cEVau7d8": "1"}]),
            "Fs0sexp7": [{"mXQWZ5Ql": "", "IX1hKI6g": "0", "bcd49985": lots}],
            "AJb8pF71": [],
            "cBHNnXQZ": [{"3HbFrqo5": "1", "8s9wNSpd": "1", "52ibRBqw": "0", "23qt9g1x": "0:0", "UbQ26oH4": "0"}],
        },
        "pending": False,
        "claimed": False,
        "slots": "",
        "pass": lots,
        "selection": False,
    }


def to_preset(rank: dict) -> dict:
    preset = {"items": [], "units": [], "emblems": []}
    for r in rank["rewards"]:
        if "emblem" in r:
            preset["emblems"].append(r["emblem"])
        elif "item" in r:
            preset["items"].append({**r["item"], "count": r["count"]})
        else:
            preset["units"].append({**r["unit"], "count": r["count"]})
    return preset


def apply_actions(campaign: dict, actions: dict[str, str]) -> dict:
    """Apply {"952801": "end" | "reset"}. Returns the preset with everything the ended seasons pay."""
    total = {"name": "Clash of Wills season rewards", "items": [], "units": [], "emblems": []}
    actions = {str(k): v for k, v in actions.items() if v}
    if not actions:
        return total
    tfa = campaign.get("exvius_tfa") or {}
    seasons = tfa.get("seasons") or {}
    rewards = load_rewards()

    # Check everything first, so a refused action changes nothing.
    for dungeon, action in actions.items():
        if action not in ("end", "reset"):
            raise ValueError(f"Unknown Clash season action: {action}")
        if dungeon not in seasons or dungeon not in rewards:
            raise ValueError(f"Clash season {dungeon} is not in this save.")
        name = rewards[dungeon]["boss"]
        if str(tfa.get("dungeon") or "") == dungeon and tfa.get("active"):
            raise ValueError(f"A battle against {name} is still open. Finish or leave it in the game, then export again.")
        if action == "end" and cleared_level(seasons[dungeon]) <= 0:
            raise ValueError(f"No level of {name} is cleared yet, so its season has no reward.")

    for dungeon, action in actions.items():
        if action == "end":
            part = to_preset(season_payout(rewards, dungeon, cleared_level(seasons[dungeon])))
            for key in ("items", "units", "emblems"):
                total[key] += part[key]
        seasons[dungeon] = fresh_season(seasons[dungeon])
        if str(tfa.get("dungeon") or "") == dungeon:
            # The boss entered last is also kept at the top level. The game writes only these fields there for a
            # new boss, with no score, level or ranking left over.
            queue = tfa.get("seasons")
            tfa.clear()
            tfa.update(copy.deepcopy(seasons[dungeon]))
            tfa["seasons"] = queue
    return total
