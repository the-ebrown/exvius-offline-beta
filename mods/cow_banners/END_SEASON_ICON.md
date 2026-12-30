# End Season button: picture spec

The button on each Clash of Wills boss screen, right of "Individual Points" and "Ranking", where Help is now.
Help moves to the top row, next to Rewards and Home.

## 1. Size and format

| | |
| :--- | :--- |
| Size in the game | 126 x 102 pixels, the exact place of `tfa_ranking_details_btn` |
| **Please deliver** | **504 x 408 pixels** (4 times that size); the script scales it down |
| Format | PNG, RGBA, 8 bits per channel, really transparent background (no checkerboard, no solid color) |
| Margin | Keep 12 pixels free on every side, glow and shadow included. Nothing may be cut off |
| Position | Centered. The button sits on the dark blue screen background |

It must still be clear at 126 x 102, so: one big shape, strong outline, no fine detail.

## 2. Files

Save both in `mods/cow_banners/end_season/`:

1. `end_season_icon.png`: the finished button, with text
2. `end_season_icon_notext.png`: the same picture without text, so the words can be redone without a new drawing

## 3. Text

**Painted into the picture**, like Help, Rewards and Home. The game draws nothing on top.

- Exactly `End Season`, on two lines: `End` above `Season`
- In the lower half, over the bottom of the art, like the game's own buttons
- Bold italic sans serif, pale cream to light yellow, thick black outline
- `Season` about 330 to 400 pixels wide, letters at least 90 pixels high (22 in the game)

## 4. Look

- Antique gold and crimson, like the Clash banners
- Same build as the game's round buttons: an object in the middle, a gold filigree wreath around the bottom, the text
  over it. A free shape, not a rectangular plate
- Object: a gold trophy cup or laurel crown with a crimson gem or ribbon
- **Not a treasure chest**: Available Rewards is right below it and uses one
- No other words, numbers or logos

Reference: `mods/cow_banners/refs/end_season_buttons.png` (the game's own Help, Rewards, Home, Available Rewards, the old
Ranking Details, and Help while pressed). Match their style, don't copy the art.

## 5. Other versions: none needed

- **Pressed:** the script makes it (the same picture, whitened, like the game's own).
- **Dimmed, for bosses with 0 clears:** not needed. The button always looks the same and can always be tapped. For a boss
  with nothing cleared, the window says so and its End Season choice is switched off.
