#!/usr/bin/env python3
"""Draw the Clash of Wills help pages (the Help button on the event screen) for the offline house rules.

Three pages replace the four original ones, which were about fortuna rewards, the pass and rankings against other
players. The original pages (global_tfa_tuto*.png from en/sd/tuto/tuto.cpk) supply the background, title and pictures.
Usage: draw_clash_help.py ORIGINAL_PAGES_DIR OUT_DIR
"""
import sys
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

BANNERS = Path(__file__).resolve().parent.parent / "mods" / "cow_banners"
LEFT, RIGHT, LINE = 61, 590, 28
WHITE, GOLD, PALE = (255, 255, 255), (255, 214, 120), (190, 226, 244)
NARROW = .83                    # Hiragino W6, a little narrowed, is nearly the font of the original pages


def font_file() -> str:
    for f in Path("/System/Library/Fonts").iterdir():
        if unicodedata.normalize("NFC", f.name) == "ヒラギノ角ゴシック W6.ttc":
            return str(f)
    sys.exit("Hiragino Sans W6 not found (it comes with macOS)")


FONT = font_file()


def width(text: str, size: float) -> float:
    return ImageFont.truetype(FONT, 96).getlength(text) * size / 96 * NARROW


def write(page: Image.Image, x: float, y: int, text: str, size: float = 23.5, color=WHITE, align: str = "left") -> None:
    """One line with its baseline at y, drawn large and scaled down, with the soft shadow of the original."""
    k, w = 4, width(text, size)
    x -= {"left": 0, "center": w / 2, "right": w}[align]
    big = Image.new("L", (page.width * k, 40 * k))
    f = ImageFont.truetype(FONT, size * k)
    line = Image.new("L", (round(w * k / NARROW) + 8 * k, 40 * k))
    ImageDraw.Draw(line).text((0, 30 * k), text, font=f, fill=255, anchor="ls", stroke_width=1)
    line = line.resize((round(line.width * NARROW), line.height), Image.LANCZOS)
    big.paste(line, (round(x * k), 0))
    mask = big.resize((page.width, 40), Image.LANCZOS)
    page.paste((0, 0, 0), (2, y - 28), mask.filter(ImageFilter.GaussianBlur(1.2)).point(lambda v: v * 3 // 4))
    page.paste(color, (0, y - 30), mask)


def paragraph(page: Image.Image, y: int, text: str, size: float = 23.5) -> int:
    """Wrapped text from baseline y; returns the baseline of the line after it."""
    line = ""
    for word in text.split():
        if line and width(f"{line} {word}", size) > RIGHT - LEFT:
            write(page, LEFT, y, line, size)
            y, line = y + LINE, word
        else:
            line = f"{line} {word}".strip()
    write(page, LEFT, y, line, size)
    return y + LINE


def blank(pages: Path, number: str) -> Image.Image:
    """The last original page without its text: every body row is a blend of the clean rows above and below the text."""
    page = Image.open(pages / "global_tfa_tuto1000_4.png").convert("RGB")
    top, bottom = page.crop((0, 196, 640, 206)), page.crop((0, 655, 640, 690))
    top, bottom = (s.resize((640, 1), Image.BOX) for s in (top, bottom))
    for y in range(196, 692):
        page.paste(Image.blend(top, bottom, (y - 196) / 496), (0, y))
    plate = page.crop((262, 698, 272, 726)).resize((108, 28))
    page.paste(plate, (268, 698))
    write(page, 320, 721, number, 23, align="center")
    return page


def picture(page: Image.Image, im: Image.Image, x: int, y: int) -> None:
    """A picture with the blue glow the original pages have."""
    glow = Image.new("L", page.size)
    ImageDraw.Draw(glow).rectangle((x - 4, y - 4, x + im.width + 3, y + im.height + 3), fill=170)
    page.paste((20, 140, 200), (0, 0), glow.filter(ImageFilter.GaussianBlur(9)))
    page.paste(im.convert("RGB"), (x, y))


def table(page: Image.Image, y: int, columns: list, rows: list, pitch: int, size: float) -> int:
    """columns: [(x, align, title)]. Returns the lower edge."""
    x0, x1, head = LEFT - 6, RIGHT, 30
    height = head + pitch * len(rows) + 4
    glow = Image.new("L", page.size)
    ImageDraw.Draw(glow).rectangle((x0 - 3, y - 3, x1 + 3, y + height + 3), fill=130)
    page.paste((20, 140, 200), (0, 0), glow.filter(ImageFilter.GaussianBlur(7)))
    draw = ImageDraw.Draw(page)
    draw.rectangle((x0, y, x1, y + height), fill=(4, 20, 44), outline=(96, 176, 214))
    draw.rectangle((x0 + 1, y + 1, x1 - 1, y + head), fill=(10, 74, 112))
    for x, align, title in columns:
        write(page, x, y + 22, title, 18.5, PALE, align)
    for n, row in enumerate(rows):
        top = y + head + 2 + n * pitch
        if n % 2:
            draw.rectangle((x0 + 1, top, x1 - 1, top + pitch - 1), fill=(8, 34, 64))
        for (x, align, _), cell in zip(columns, row):
            color, text = (GOLD, cell[1:]) if cell.startswith("*") else (WHITE, cell)
            write(page, x, top + pitch // 2 + 8, text, size, color, align)
    return y + height


def main() -> None:
    pages, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    second = Image.open(pages / "global_tfa_tuto1000_2.png").convert("RGB")

    page = blank(pages, "1 / 3")
    paragraph(page, 219, '"Clash of Wills" is a series of battles against 35 challenging bosses. Each boss has 99 levels '
                         "of difficulty, divided into several echelons.")
    shown = Image.open(BANNERS / "event_cow_02_7101.png").convert("RGBA").resize((453, 170), Image.LANCZOS)
    page.paste(shown, (94, 308), shown)
    y = paragraph(page, 520, "You start at level 1. Each victory unlocks higher levels and more dangerous enemy forms.")
    paragraph(page, y + 14, "Each battle uses one clash orb. Clash orbs recover at a rate of 1 per hour, and you can store "
                            "up to 10 at one time.")
    page.save(out / "clash_help_1.png", optimize=True)

    page = blank(pages, "2 / 3")
    paragraph(page, 219, "Clearing a new level gives you its completion rewards. Tap the Rewards button inside Clash of "
                         "Wills to see what each level pays.")
    icon = second.crop((203, 280, 322, 387))
    soft = Image.new("L", icon.size)
    ImageDraw.Draw(soft).rectangle((6, 6, icon.width - 7, icon.height - 7), fill=255)
    page.paste(icon, (100, 294), soft.filter(ImageFilter.GaussianBlur(3)))
    picture(page, second.crop((162, 489, 362, 600)), 290, 292)
    y = paragraph(page, 452, "A good grade lets you skip levels. The rewards for the levels you skip are yours right away: "
                             "jump from level 1 to 11, and you get everything from levels 1 to 10.")
    y = paragraph(page, y + 14, "Each level pays its rewards once.")
    paragraph(page, y + 14, "Ranking rewards are not given out for winning battles.")
    page.save(out / "clash_help_2.png", optimize=True)

    page = blank(pages, "3 / 3")
    paragraph(page, 212, "Every victory is scored and graded. The better your grade, the more levels you move up!")
    y = table(page, 256, [(125, "center", "Grade"), (320, "center", "Score"), (515, "center", "Levels up")],
              [("*S+", "90% or more", "*+10"), ("*S", "80%", "*+7"), ("*A", "65%", "*+4"), ("B", "50%", "+1"),
               ("C", "Below 50%", "+1")], 27, 21)
    y = table(page, y + 16, [(66, "left", "What earns points"), (405, "center", "Full points at"), (580, "right", "Max")],
              [("Best damage in one turn", "2.147 billion", "60,000"), ("Total morale gained", "9,000", "30,000"),
               ("Best chain in one turn", "100 hits", "10,000"), ("Final morale", "195%", "10,000"),
               ("Turns taken", "10 or fewer", "10,000")], 26, 19.5)
    paragraph(page, y + 32, "Your score also grows with the boss level and with the challenge options you choose.", 21)
    page.save(out / "clash_help_3.png", optimize=True)

    # "Manage Difficulty" said 3 to 10 levels; a B or C moves you up by 1
    page = Image.open(pages / "global_tfa_tuto3000_1.png").convert("RGB")
    one = page.crop((103, 548, 113, 573))
    page.paste(page.crop((56, 577, 76, 579)).resize((20, 25)), (56, 548))
    page.paste(WHITE, (62, 548), one.convert("L").point(lambda v: max(0, min(255, (v - 60) * 255 // 170))))
    page.save(out / "clash_help_difficulty.png", optimize=True)


if __name__ == "__main__":
    main()
