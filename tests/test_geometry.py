# this_file: tests/test_geometry.py
from pathlib import Path

import pytest
from PIL import Image

from twat_image import geometry


def _quadrants(size: int = 8) -> Image.Image:
    image = Image.new("RGB", (size, size))
    half = size // 2
    for box, color in zip([(0, 0), (half, 0), (0, half), (half, half)], ["red", "green", "blue", "white"], strict=True):
        image.paste(Image.new("RGB", (half, half), color), box)
    return image


def test_crop_box_when_ratio_then_centered() -> None:
    assert geometry.crop_box((400, 100), ratio="1:1") == (150, 0, 250, 100)


def test_crop_box_when_size_larger_than_image_then_clamped() -> None:
    assert geometry.crop_box((10, 10), size="100x4") == (0, 3, 10, 7)


def test_crop_box_when_nothing_given_then_nearest_standard_ratio() -> None:
    assert geometry.crop_box((1700, 1000)) == (0, 22, 1700, 978)


def test_crop_box_when_bad_ratio_then_error() -> None:
    with pytest.raises(ValueError, match="W:H"):
        geometry.crop_box((10, 10), ratio="wide")


def test_pad_to_ratio_when_square_to_wide_then_centered_fill() -> None:
    result = geometry.pad_to_ratio(Image.new("RGB", (10, 10), "red"), "2:1", fill="00ff00")
    assert result.size == (20, 10)
    assert result.getpixel((0, 0)) == (0, 255, 0, 255)
    assert result.getpixel((10, 5)) == (255, 0, 0, 255)


def test_recanvas_when_expanding_then_transparent_right_and_bottom() -> None:
    result = geometry.recanvas(Image.new("RGB", (2, 2), "red"), width=4, height=3)
    assert result.size == (4, 3)
    assert result.getpixel((3, 2))[3] == 0
    assert result.getpixel((0, 0)) == (255, 0, 0, 255)


def test_recanvas_when_centered_shrink_then_middle_kept() -> None:
    result = geometry.recanvas(_quadrants(), width=2, height=2, center=True)
    assert [result.getpixel(p)[:3] for p in [(0, 0), (1, 1)]] == [(255, 0, 0), (255, 255, 255)]


def test_add_border_then_edges_colored_center_untouched() -> None:
    result = geometry.add_border(Image.new("RGB", (10, 10), "white"), thickness=2, color="000000")
    assert result.size == (10, 10)
    assert result.getpixel((1, 5)) == (0, 0, 0, 255)
    assert result.getpixel((5, 9)) == (0, 0, 0, 255)
    assert result.getpixel((5, 5)) == (255, 255, 255, 255)


def test_quarters_when_odd_size_then_four_parts_cover_image() -> None:
    parts = geometry.quarters(Image.new("RGB", (5, 3)))
    assert [p.size for p in parts] == [(3, 2), (2, 2), (3, 1), (2, 1)]


def test_crop_verb_when_folder_and_ratio_then_cropped_copies(tmp_path: Path) -> None:
    for name in ("a.png", "b.png"):
        Image.new("RGB", (30, 10)).save(tmp_path / name)
    written = geometry.crop(tmp_path, ratio="1:1", output=tmp_path / "out")
    assert [Image.open(p).size for p in written] == [(10, 10), (10, 10)]


def test_crop_verb_when_box_then_exact_region(tmp_path: Path) -> None:
    _quadrants().save(tmp_path / "q.png")
    [written] = geometry.crop(tmp_path / "q.png", box=(4, 4, 8, 8))
    assert Image.open(written).getcolors() == [(16, (255, 255, 255))]


def test_outcrop_verb_when_margins_then_canvas_grows(tmp_path: Path) -> None:
    Image.new("RGB", (2, 2), "red").save(tmp_path / "a.png")
    [written] = geometry.outcrop(tmp_path / "a.png", left=3, bottom=1)
    assert Image.open(written).size == (5, 3)


def test_quart_verb_then_four_numbered_files(tmp_path: Path) -> None:
    _quadrants().save(tmp_path / "q.png")
    written = geometry.quart(tmp_path / "q.png")
    assert [Path(p).name for p in written] == ["q-1.png", "q-2.png", "q-3.png", "q-4.png"]
    assert Image.open(written[1]).getpixel((0, 0)) == (0, 128, 0)
