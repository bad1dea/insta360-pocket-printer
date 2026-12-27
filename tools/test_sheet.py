"""Make a sheet for judging print colour: known patches above six versions of one photo.

    python tools/test_sheet.py photo.jpg left,top,right,bottom sheet.png

The four numbers pick the part of the photo to use. Print the sheet frameless with the
original profile. Version 5 is what the match profile does.
"""
import sys

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROWS = [
    [(g, g, g) for g in (0, 28, 57, 85, 113, 142, 170, 198, 227, 255)],
    [(g, g, g) for g in (8, 16, 24, 36, 48, 64, 80, 96, 128, 192)],
    [(255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 255, 255), (255, 0, 255), (255, 255, 0),
     (128, 0, 0), (0, 128, 0), (0, 0, 128), (128, 128, 0)],
    [(244, 208, 177), (224, 172, 138), (194, 138, 108), (141, 95, 70), (87, 56, 40),
     (195, 72, 92), (105, 92, 76), (90, 130, 170), (110, 140, 80), (230, 170, 60)],
]
COOLER = dict(saturation=0.95, balance=(0.97, 1, 1.02))
VERSIONS = [
    {},
    dict(contrast=1.05, saturation=1.08),
    dict(gamma=1.2),
    dict(gamma=1.2, contrast=1.08, sharpen=80),
    dict(gamma=1.2, contrast=1.08, sharpen=80, **COOLER),
    dict(gamma=1.4, contrast=1.10, sharpen=130, **COOLER),
]


def version(img, gamma=1, contrast=1, saturation=1, sharpen=0, balance=(1, 1, 1)):
    curve = []
    for gain in balance:
        for i in range(256):
            v = min(max(((i / 255) ** gamma - 0.5) * contrast + 0.5, 0), 1)
            curve.append(round(min(v * gain, 1) * 255))
    img = ImageEnhance.Color(img.point(curve)).enhance(saturation)
    return img.filter(ImageFilter.UnsharpMask(1, sharpen, 2)) if sharpen else img


def main(photo, box, out):
    sheet = Image.new("RGB", (640, 860), "white")
    draw = ImageDraw.Draw(sheet)
    for r, row in enumerate(ROWS):
        for c, color in enumerate(row):
            x, y = 20 + c * 60, 60 + r * 60    # the printer trims the top 36 px
            draw.rectangle((x, y, x + 55, y + 55), fill=color)
    crop = Image.open(photo).convert("RGB").crop([int(n) for n in box.split(",")])
    crop = crop.resize((190, 218), Image.Resampling.LANCZOS)
    for n, options in enumerate(VERSIONS):
        x, y = 20 + n % 3 * 205, 310 + n // 3 * 255
        sheet.paste(version(crop, **options), (x, y))
        draw.text((x + 88, y + 221), str(n + 1), fill="black", font=ImageFont.load_default(20))
    sheet.save(out)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
