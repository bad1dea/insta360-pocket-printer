"""Turn a photo into the 640x860 JPEG the printer takes.

The printable area is 53 x 71 mm, about 12 px/mm. Border sizes and the trim were measured
on printed sheets.
"""
from __future__ import annotations

from io import BytesIO

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

WIDTH, HEIGHT = 640, 860
PX_PER_MM = WIDTH / 53

BORDER_MM = 2.5
NOTES_MM = 16.0   # blank strip at the bottom of the notes layout
TRIM_MM = 3.0     # the printer loses about this much at the top of the sheet

LAYOUTS = ("frameless", "border", "notes")
PROFILES = ("original", "gentle", "match")


def mm(value: float) -> int:
    return round(value * PX_PER_MM)


def _gentle(img: Image.Image) -> Image.Image:
    return ImageEnhance.Color(ImageEnhance.Contrast(img).enhance(1.05)).enhance(1.08)


def _match(img: Image.Image) -> Image.Image:
    """The printer renders mid-tones too bright and skin slightly pink. This was the best of
    six corrections on a printed test sheet (tools/test_sheet.py), with one photo and one
    cartridge."""
    curve = []
    for gain in (0.97, 1.0, 1.02):
        for i in range(256):
            v = min(max(((i / 255) ** 1.2 - 0.5) * 1.08 + 0.5, 0), 1)
            curve.append(round(min(v * gain, 1) * 255))
    img = ImageEnhance.Color(img.point(curve)).enhance(0.95)
    return img.filter(ImageFilter.UnsharpMask(radius=1, percent=80, threshold=2))


def _place(img: Image.Image, box: tuple[int, int], fit: bool, zoom: float,
           pan: tuple[float, float]) -> Image.Image:
    """Scale to cover the box and crop, or with fit, to show all of it on white."""
    scale = (min if fit else max)(box[0] / img.width, box[1] / img.height) * max(zoom, 1)
    size = [max(1, round(side * scale)) for side in img.size]
    img = img.resize(size, Image.Resampling.LANCZOS)
    corner = [int(max(0, (have - want) / 2 * (1 + min(max(p, -1), 1))))
              for have, want, p in zip(size, box, pan)]
    return img.crop((*corner, corner[0] + min(size[0], box[0]), corner[1] + min(size[1], box[1])))


def prepare(photo, *, layout: str = "frameless", profile: str = "original", fit: bool = False,
            rotate: float = 0, zoom: float = 1, pan: tuple[float, float] = (0, 0),
            preview: bool = False) -> bytes:
    """Lay out a photo (path or file) and return the JPEG.

    rotate is clockwise in degrees, zoom starts at 1, pan goes from -1 to 1 on each axis.
    preview=True gives the sheet as it should look in your hand: not turned for the printer,
    no allowance for the trim, and without the match profile.
    """
    if layout not in LAYOUTS or profile not in PROFILES:
        raise ValueError(f"layout is one of {LAYOUTS}, profile is one of {PROFILES}")
    with Image.open(photo) as src:
        img = ImageOps.exif_transpose(src).convert("RGB")
    if profile == "gentle":
        img = _gentle(img)
    if rotate:
        img = img.rotate(-rotate, expand=True, fillcolor="white")

    trim = 0 if preview else mm(TRIM_MM)
    side = 0 if layout == "frameless" else mm(BORDER_MM)
    bottom = mm(NOTES_MM) if layout == "notes" else side
    top = side + trim
    if layout == "frameless" and not fit:
        top = 0   # let the photo run into the trim
    box = (WIDTH - 2 * side, HEIGHT - top - bottom)

    img = _place(img, box, fit, zoom, pan)
    if profile == "match" and not preview:
        img = _match(img)
    sheet = Image.new("RGB", (WIDTH, HEIGHT), "white")
    sheet.paste(img, (side + (box[0] - img.width) // 2, top + (box[1] - img.height) // 2))
    if not preview:
        sheet = sheet.rotate(180)   # it prints from the bottom edge up
    out = BytesIO()
    sheet.save(out, "JPEG", quality=92)
    return out.getvalue()
