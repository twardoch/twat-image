# this_file: tests/test_color.py
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from twat_image import color

PALETTE = "ff0000-00ff00-0000ff"


def test_parse_palette_when_two_colors_then_error() -> None:
    with pytest.raises(ValueError, match="three"):
        color.parse_palette("ff0000-00ff00")


@pytest.mark.parametrize("method", ["fast", "dither"])
def test_repalette_when_flat_methods_then_only_palette_colors(method: str) -> None:
    image = Image.new("RGB", (4, 4), (200, 30, 20))
    result = color.repalette(image, color.parse_palette(PALETTE), method=method)
    assert {c for _, c in result.getcolors()} <= {(255, 0, 0), (0, 255, 0), (0, 0, 255)}
    assert result.getpixel((0, 0)) == (255, 0, 0)


@pytest.mark.parametrize("method", ["interp", "smooth", "lum_fast", "lum_interp"])
def test_repalette_when_ramp_methods_then_hue_near_palette(method: str) -> None:
    image = Image.new("RGB", (2, 2), (100, 10, 10))
    r, g, b = color.repalette(image, color.parse_palette(PALETTE), method=method).getpixel((0, 0))
    assert r > g and r > b


def test_repalette_when_lum_fast_then_brightness_and_gray_kept() -> None:
    image = Image.new("RGB", (2, 1), (120, 12, 12))
    image.putpixel((1, 0), (90, 90, 90))
    result = color.repalette(image, color.parse_palette(PALETTE), method="lum_fast")
    assert result.getpixel((0, 0)) == (120, 0, 0)
    assert result.getpixel((1, 0)) == (90, 90, 90)


def test_repalette_when_rgba_then_alpha_kept() -> None:
    result = color.repalette(Image.new("RGBA", (2, 2), (250, 0, 0, 7)), color.parse_palette(PALETTE))
    assert result.getpixel((0, 0)) == (255, 0, 0, 7)


@pytest.mark.parametrize("level", [1, 2, 3])
def test_normalize_image_when_level_then_range_stretched(level: int) -> None:
    ramp = Image.fromarray(np.tile(np.linspace(80, 170, 100).astype(np.uint8), (10, 1))).convert("RGB")
    result = color.normalize_image(ramp, level=level)
    assert result.getextrema()[0][0] < 10
    assert result.getextrema()[0][1] > 245


def test_normalize_image_when_rgba_then_alpha_untouched() -> None:
    image = Image.new("RGBA", (4, 4), (50, 60, 70, 33))
    assert color.normalize_image(image).getpixel((0, 0))[3] == 33


def test_match_colors_when_reference_is_red_then_source_turns_reddish() -> None:
    rng = np.random.default_rng(0)
    source = Image.fromarray(rng.integers(60, 180, (16, 16, 3), dtype=np.uint8))
    reference = Image.fromarray((rng.integers(0, 60, (16, 16, 3)) + np.array([180, 40, 40])).astype(np.uint8))
    mean = np.asarray(color.match_colors(source, reference)).reshape(-1, 3).mean(axis=0)
    assert mean[0] > mean[1] + 80


def test_match_colors_when_extra_missing_then_names_it(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "skimage.color", None)
    with pytest.raises(ImportError, match=r"twat-image\[color\]"):
        color.match_colors(Image.new("RGB", (2, 2)), Image.new("RGB", (2, 2)))


def test_repalette_and_colormatch_verbs_write_files(tmp_path: Path) -> None:
    Image.new("RGB", (4, 4), (200, 10, 10)).save(tmp_path / "a.png")
    Image.new("RGB", (4, 4), (10, 200, 10)).save(tmp_path / "ref.png")
    [remapped] = color.repalette_files(tmp_path / "a.png", colors=PALETTE)
    assert Image.open(remapped).getpixel((0, 0)) == (255, 0, 0)
    [matched] = color.colormatch(tmp_path / "a.png", reference=tmp_path / "ref.png")
    r, g, _ = Image.open(matched).getpixel((0, 0))
    assert g > r


def test_normalize_verb_writes_stretched_copy(tmp_path: Path) -> None:
    image = Image.new("L", (2, 1), 100)
    image.putpixel((1, 0), 150)
    image.save(tmp_path / "a.png")
    [written] = color.normalize(tmp_path / "a.png")
    assert Image.open(written).getextrema() == (0, 255)


def test_normalize_image_when_palette_alpha_then_table_preserved() -> None:
    image = Image.new("P", (2, 1))
    image.putpalette([255, 0, 0, 0, 0, 255])
    image.putpixel((1, 0), 1)
    image.info["transparency"] = bytes([0, 120])
    result = color.normalize_image(image, autocontrast=False)
    assert result.tobytes() == image.convert("RGBA").tobytes()


@pytest.mark.parametrize("mode", ["LA", "La"])
def test_normalize_image_when_gray_alpha_then_alpha_preserved(mode: str) -> None:
    image = Image.new("LA", (1, 1), (255, 128)).convert(mode)
    result = color.normalize_image(image, autocontrast=False)
    assert result.convert("RGBA").getpixel((0, 0)) == (255, 255, 255, 128)


def test_normalize_image_when_16bit_then_scaled_samples() -> None:
    image = Image.fromarray(np.array([[0, 256, 32768, 65535]], dtype=np.uint16))
    assert color.normalize_image(image, autocontrast=False).tobytes() == bytes([0, 1, 128, 255])


def test_normalize_when_recursive_then_excludes_nested_output(tmp_path: Path) -> None:
    out = tmp_path / "out"
    for folder in ("one", "two", "out"):
        (tmp_path / folder).mkdir()
        Image.new("L", (2, 2), 50).save(tmp_path / folder / "a.png")
    written = color.normalize(str(tmp_path), recursive=True, output=out)
    assert sorted(Path(path).relative_to(out).as_posix() for path in written) == ["one/a.png", "two/a.png"]
    assert all(Image.open(path).getpixel((0, 0)) == 50 for path in written)


def test_normalize_image_when_16bit_keyed_then_alpha_uses_original_samples() -> None:
    image = Image.fromarray(np.array([[256, 257, 32768]], dtype=np.uint16))
    image.info["transparency"] = 256
    result = color.normalize_image(image, autocontrast=False)
    assert result.getchannel("A").tobytes() == bytes([0, 255, 255])
    assert result.getchannel("R").tobytes() == bytes([1, 1, 128])
