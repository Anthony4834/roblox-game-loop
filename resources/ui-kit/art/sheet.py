"""Packs a folder of icons into one sheet for Ui.sheet, so a game uploads one picture. python sheet.py <folder> <out.png>
Prints the names in the order that Ui.sheet needs. Logos and textures stay separate."""
import sys
from pathlib import Path
from PIL import Image, ImageChops, ImageFilter

CELL, COLUMNS, ALONE = 170, 6, {"logo", "studs", "rays"}

def clean(im):
    """Drops the faint specks that image tools leave around an object."""
    alpha = im.getchannel("A")
    solid = alpha.point(lambda v: 255 if v > 90 else 0).filter(ImageFilter.MinFilter(9)).filter(ImageFilter.MaxFilter(15))
    im.putalpha(ImageChops.multiply(alpha.point(lambda v: 0 if v < 24 else v), solid))
    return im

def pack(files, out):
    files = [p for p in files if p.stem not in ALONE]
    rows = -(-len(files)//COLUMNS)
    if rows > 6:
        raise SystemExit("A sheet holds 36 icons. Start another one.")
    sheet = Image.new("RGBA", (CELL*COLUMNS, CELL*rows), (38, 24, 74, 0))
    for i, path in enumerate(files):
        im = clean(Image.open(path).convert("RGBA"))
        im = im.crop(im.getchannel("A").getbbox())
        scale = (CELL-8)/max(im.size)
        im = im.resize([max(1, round(v*scale)) for v in im.size], Image.LANCZOS)
        sheet.alpha_composite(im, (i%COLUMNS*CELL+(CELL-im.width)//2, i//COLUMNS*CELL+(CELL-im.height)//2))
    sheet.save(out, "PNG", optimize=True)
    return [p.stem for p in files]

if __name__ == "__main__":
    print("{"+", ".join('"%s"' % n for n in pack(sorted(Path(sys.argv[1]).glob("*.png")), sys.argv[2]))+"}")
