#!/usr/bin/env python3
"""Check that the app's End Season (java/src ClashRules) changes a save exactly like the save tool (clash_seasons.py).

Works on copies; the save itself is only read. Needs the org.json library, which Android has built in:
  scripts/test_clash_season.py --save campaign.json --json-jar json.jar
"""
import argparse
import copy
import json
import subprocess
import tempfile
import time
from pathlib import Path

import clash_seasons
import edit_save
from build_java import ROOT, tool

NOW = 1_900_000_000_000                                 # later than any unit number in the save


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--save", type=Path, required=True)
    ap.add_argument("--json-jar", type=Path, required=True)
    args = ap.parse_args()
    campaign = json.loads(args.save.read_text(encoding="utf-8"))
    seasons, rewards = campaign["exvius_tfa"]["seasons"], clash_seasons.load_rewards()
    time.time = lambda: NOW / 1000
    done = 0
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "classes"
        subprocess.run([tool("jdk/**/bin/javac"), "-cp", str(args.json_jar), "-d", str(out),
                        str(ROOT / "java/src/com/exvius/local/ClashRules.java"),
                        str(ROOT / "java/test/ClashRulesTest.java")], check=True)
        # every boss at its own level, and three of them at every kind of level, on screen and not
        cases = [(d, None) for d in seasons] + [(d, n) for d in list(seasons)[:3] for n in (1, 2, 34, 50, 97, 98, 99)]
        for n, (dungeon, level) in enumerate(cases):
            save = copy.deepcopy(campaign)
            tfa = save["exvius_tfa"]
            if level is not None:
                tfa["seasons"][dungeon]["groups"]["L6XRZb0z"][0]["RdD05iaE"] = str(level)
            if n % 2 == 0:
                tfa.update(copy.deepcopy(tfa["seasons"][dungeon]))
            start, end = Path(tmp) / "in.json", Path(tmp) / "out.json"
            start.write_text(json.dumps(save, ensure_ascii=False), encoding="utf-8")
            end.unlink(missing_ok=True)
            said = subprocess.run([tool("jdk/**/bin/java"), "-cp", f"{out}:{args.json_jar}",
                                   "com.exvius.local.ClashRulesTest", str(start), str(ROOT / clash_seasons.REWARDS),
                                   dungeon, str(NOW), str(end)], check=True, capture_output=True, text=True).stdout.strip()
            cleared = clash_seasons.cleared_level(save["exvius_tfa"]["seasons"][dungeon])
            if cleared <= 0:
                assert said == "no reward" and not end.exists(), (dungeon, said)
                continue
            edit_save.grant(save, clash_seasons.apply_actions(save, {dungeon: "end"}))
            java = json.loads(end.read_text(encoding="utf-8"))
            if java != save:
                raise SystemExit(f"{dungeon} level {cleared}: different in "
                                 + ", ".join(k for k in save.keys() | java.keys() if save.get(k) != java.get(k)))
            done += 1
            print(f"  same: {rewards[dungeon]['boss']}, level {cleared}, rank {said}")
    print(f"{done} ended seasons are identical, {len(cases) - done} without a cleared level pay nothing")


if __name__ == "__main__":
    main()
