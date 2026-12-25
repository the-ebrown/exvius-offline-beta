# Chain rules

Two optional changes to how chains work on enemies. Both follow the
[FFBE ReVision guide](https://jeu.ffberevival.fr/guide/combat?lang=en#chains).

| | Original game | With the patch |
|---|---|---|
| Same unit hits twice in a row | The chain resets, unless the unit has a self-chain effect | The chain goes on. The second hit gets the current bonus but doesn't raise the chain |
| Spark | Both hits on the same frame | Same frame, or one frame apart |

Unchanged:

- Time allowed between hits: 20 frames (a third of a second at 60 fps), for normal and elemental chains alike.
- Bonus per hit: +10%, +20% for each element shared with the hit before, +30% for a spark.
- Cap: +300% (4x), plus what passives add.
- One unit alone can't start a chain. Self-chain effects work as before.
- Hits on the player's own units, so bosses gain nothing.

If a unit with a self-chain effect hits twice within one frame, those hits also count as a spark. The original
game already allowed that on the same frame.

## Effect on damage

Simulated turn 3 limit bursts, not measured in the game. Both rules on, perfectly timed taps:

| Party | Before | After |
|---|---|---|
| Two attackers (Daisy and Rhus, NV+) | 158 Qa, chain 4.1x | 276 Qa, chain 7.2x (+75%) |
| Five or six matched attackers | | 0-2% more: their chain is already near its cap |

Nearly all of this comes from the same-unit rule. The spark rule alone adds 0-4%.

## Using the patch

    python3 scripts/patch_chain_rules.py <decoded apk>/lib/arm64-v8a/libgame.so

`--same-unit` or `--spark` applies one rule only. `--check` reports without writing. The script stops without
writing if the chain code isn't what it expects. That code is identical in every beta checked, v0.1.37 to v0.2.13.

## Where it is

The code is in the client's function for a unit taking a hit, right after `BattleUnit::updateFieldHpBar` in
`libgame.so` (addresses are for v0.2.13). Fields on the unit being hit:

| Offset | Meaning |
|---|---|
| `0x94c` / `0x950` | chain count / bonus % |
| `0xf0c` / `0xf30` | frame of the last hit / current frame |
| `0xf10` / `0xf28` | elements of the last hit / unit that made it |

**Same unit**, at `0x1bd0acc`:

    // before
    if (lastAttacker == attacker && !selfChain) resetChain();

    // after
    if (lastAttacker == attacker && !selfChain) {
        if (chainCount >= 1 && target->getType() != 1)   // 1 = player's side
            goto applyBonus;                             // 0x1bd0c90, skips count, spark and elements
        resetChain();
    }

**Spark**, at `0x1bd0b10`:

    // before
    spark = frame <= lastHitFrame;
    // after
    spark = frame <= lastHitFrame + (target->getType() != 1 ? 1 : 0);

The new code (about 40 instructions) goes in the empty space after the last code segment.

## Testing

`scripts/test_chain_rules.py` runs the game's own chain code, original and patched, in a CPU emulator and compares
the results: each rule on its own, the time limit, the cap, self-chain, hits on the player's side, and random
fights. All pass on v0.2.13. **Not yet tested in the running game.**
