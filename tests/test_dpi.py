# this_file: tests/test_dpi.py
from pathlib import Path

import pytest
from PIL import Image

from twat_image import dpi


@pytest.mark.parametrize("ext", ["png", "jpg", "tif"])
def test_dpi_verb_when_set_then_metadata_changes_pixels_do_not(tmp_path: Path, ext: str) -> None:
    src = tmp_path / f"a.{ext}"
    Image.new("RGB", (8, 8), "red").save(src)
    [written] = dpi.dpi(src, set=300)
    with Image.open(written) as result, Image.open(src) as original:
        assert result.info["dpi"] == pytest.approx((300, 300), abs=0.1)
        assert result.tobytes() == original.tobytes() or ext == "jpg"
        assert result.getpixel((4, 4)) == pytest.approx(original.getpixel((4, 4)), abs=1)


def test_dpi_verb_when_no_value_then_reports(tmp_path: Path) -> None:
    Image.new("RGB", (4, 4)).save(tmp_path / "a.png")
    assert dpi.dpi(tmp_path / "a.png") == [f"{tmp_path / 'a.png'}: 72 x 72 (unset)"]


def test_set_dpi_when_gif_then_error(tmp_path: Path) -> None:
    Image.new("P", (4, 4)).save(tmp_path / "a.gif")
    with pytest.raises(ValueError, match="DPI"):
        dpi.dpi(tmp_path / "a.gif", set=300)


def test_set_dpi_when_not_positive_then_error(tmp_path: Path) -> None:
    Image.new("RGB", (4, 4)).save(tmp_path / "a.png")
    with pytest.raises(ValueError, match="positive"):
        dpi.dpi(tmp_path / "a.png", set=0)
