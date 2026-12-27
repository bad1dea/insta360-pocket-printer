from io import BytesIO

import pytest
from PIL import Image, ImageChops, ImageStat

from openpocketprint import imaging as I

RED, BLUE = (200, 40, 40), (0, 0, 255)


def photo(size=(1200, 1600), color=RED):
    out = BytesIO()
    Image.new("RGB", size, color).save(out, "PNG")
    out.seek(0)
    return out


def sheet(source, **options):
    img = Image.open(BytesIO(I.prepare(source, **options)))
    assert img.format == "JPEG" and img.size == (640, 860) and "progressive" not in img.info
    return img.convert("RGB")


def white(img, x, y):
    return min(img.getpixel((x, y))) > 235


def margins(img):
    """White on the left, top, right and bottom, measured along the centre lines."""
    row = [white(img, x, 430) for x in range(640)]
    column = [white(img, 320, y) for y in range(860)]
    return [line.index(False) for line in (row, column, row[::-1], column[::-1])]


@pytest.mark.parametrize("layout, expected", [
    ("frameless", [0, 0, 0, 0]),
    ("border", [30, 30, 30, 30]),
    ("notes", [30, 30, 30, 193]),
])
def test_layouts(layout, expected):
    got = margins(sheet(photo(), layout=layout, preview=True))
    assert all(abs(a - b) <= 2 for a, b in zip(got, expected)), got


def test_the_printer_gets_it_upside_down_with_room_for_the_trim():
    left, top, right, bottom = margins(sheet(photo(), layout="border").rotate(180))
    assert abs(top - (30 + 36)) <= 2 and abs(bottom - 30) <= 2


@pytest.mark.parametrize("layout", I.LAYOUTS)
def test_fit_shows_the_whole_photo(layout):
    img = Image.new("RGB", (1200, 400), BLUE)
    img.paste(RED, (40, 40, 1160, 360))
    source = BytesIO()
    img.save(source, "PNG")
    out = sheet(source, layout=layout, fit=True, preview=True)
    left, top, right, bottom = margins(out)
    assert abs((640 - left - right) / (860 - top - bottom) - 3) < 0.1
    for x, y in ((left + 4, 430), (639 - right - 4, 430), (320, top + 4), (320, 859 - bottom - 4)):
        r, _, b = out.getpixel((x, y))
        assert b > r


def test_rotate_zoom_and_pan():
    img = Image.new("RGB", (1200, 1600), RED)
    img.paste(BLUE, (0, 0, 1200, 800))    # blue on top
    source = BytesIO()
    img.save(source, "PNG")
    turned = sheet(source, rotate=90, preview=True)
    assert turned.getpixel((600, 430))[2] > 200 and turned.getpixel((40, 430))[0] > 150
    up = sheet(source, zoom=2, pan=(0, -1), preview=True)
    down = sheet(source, zoom=2, pan=(0, 1), preview=True)
    assert up.getpixel((320, 800))[2] > 200 and down.getpixel((320, 60))[0] > 150


def test_exif_orientation():
    img = Image.new("RGB", (1200, 800), RED)
    img.paste(BLUE, (0, 0, 600, 800))     # blue on the left
    exif = img.getexif()
    exif[274] = 6                         # show it turned 90 degrees clockwise
    source = BytesIO()
    img.save(source, "JPEG", exif=exif)
    out = sheet(source, preview=True)
    assert out.getpixel((320, 60))[2] > 200 and out.getpixel((320, 800))[0] > 150


def test_match_darkens_the_photo_and_leaves_the_paper():
    grey = (140, 140, 140)
    plain = sheet(photo(color=grey), layout="border")
    match = sheet(photo(color=grey), layout="border", profile="match")
    assert match.getpixel((320, 430))[1] < plain.getpixel((320, 430))[1] - 8
    assert min(match.getpixel((5, 430))) > 252
    previews = [sheet(photo(color=grey), profile=p, preview=True) for p in ("original", "match")]
    assert sum(ImageStat.Stat(ImageChops.difference(*previews)).sum) == 0


def test_bad_options():
    with pytest.raises(ValueError):
        I.prepare(photo(), layout="polaroid")
