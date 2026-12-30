# Morturrim, second version (not in use)

Made 2026-12-30 from agy's art without text (`art.png`, same file as `../../art/art_04.png`). The first version stays in the
game; this one is for later, for example if a name changes: the first is a finished picture, so its text can't be edited.

- List banner: `scripts/draw_clash_banners.py mods/cow_banners/alternates/04_morturrim/art.png 4 Morturrim "Tower of Unknown Origin" OUT --over 3.5 --scale 0.96`
- `header_04.png` (inside the event) uses the art cut from 8 pixels below its top, or the spire is cut off. The script itself cuts from the middle.
- To use it: copy `list_04.png` to `../../event_cow_04_7103.png` and `header_04.png` to `../../headers/`, then run `scripts/patch_clash_banners.py`.
