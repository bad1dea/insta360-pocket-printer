import asyncio
import os

import pytest
from PIL import Image, UnidentifiedImageError

from openpocketprint.cli import PrintError, parser


def preview(photo, output):
    args = parser().parse_args(["preview", str(photo), str(output)])
    asyncio.run(args.run(args))


@pytest.mark.parametrize("alias", ["same", "symlink", "hardlink"])
def test_preview_preserves_input(tmp_path, alias):
    photo = tmp_path / "photo.jpg"
    Image.new("RGB", (8, 8)).save(photo)
    original = photo.read_bytes()
    output = tmp_path / "preview.jpg"
    if alias == "same":
        output = photo
    elif alias == "symlink":
        output.symlink_to(photo)
    else:
        os.link(photo, output)
    with pytest.raises(PrintError, match="different"):
        preview(photo, output)
    assert photo.read_bytes() == original


def test_preview_replaces_output_only_after_rendering(tmp_path):
    photo = tmp_path / "photo.jpg"
    output = tmp_path / "preview.jpg"
    photo.write_bytes(b"invalid image")
    output.write_bytes(b"previous preview")
    with pytest.raises(UnidentifiedImageError):
        preview(photo, output)
    assert output.read_bytes() == b"previous preview"
    Image.new("RGB", (8, 8)).save(photo)
    preview(photo, output)
    with Image.open(output) as result:
        assert result.format == "JPEG"
