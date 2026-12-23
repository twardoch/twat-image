# this_file: tests/test_printing.py
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from twat_image import printing


def _coverage(image: Image.Image) -> float:
    return float(np.asarray(image).mean())


def test_halftone_when_brighter_input_then_thicker_lines() -> None:
    dark = printing.halftone_image(Image.new("L", (64, 64), 40))
    light = printing.halftone_image(Image.new("L", (64, 64), 220))
    assert dark.mode == "L" and dark.size == (64, 64)
    assert _coverage(light) > _coverage(dark) * 2


def test_halftone_when_inverted_then_dark_input_gets_the_ink() -> None:
    dark = Image.new("L", (32, 32), 10)
    assert _coverage(printing.halftone_image(dark, invert=True)) > _coverage(printing.halftone_image(dark))


def test_halftone_when_horizontal_then_rows_are_uniform() -> None:
    result = np.asarray(printing.halftone_image(Image.new("L", (16, 32), 128), angle=0.0))
    assert (result == result[:, :1]).all()
    assert len(np.unique(result[:, 0])) > 1


def test_halftone_when_bad_interval_then_error() -> None:
    with pytest.raises(ValueError, match="interval"):
        printing.halftone_image(Image.new("L", (4, 4)), interval=0)


def test_separations_when_cmyk_red_then_magenta_and_yellow_full() -> None:
    plates = printing.separations(Image.new("RGB", (2, 2), "red"), "cmyk")
    assert list(plates) == ["cyan", "magenta", "yellow", "key"]
    assert plates["cyan"].getpixel((0, 0)) == (255, 255, 255)
    assert plates["magenta"].getpixel((0, 0)) == (255, 0, 255)
    assert plates["key"].getpixel((0, 0)) == (255, 255, 255)


def test_separations_when_rgb_alpha_then_density_in_alpha() -> None:
    plates = printing.separations(Image.new("RGB", (1, 1), (100, 0, 255)), "rgb", alpha=True)
    assert plates["red"].getpixel((0, 0)) == (255, 0, 0, 100)
    negative = printing.separations(Image.new("RGB", (1, 1), (100, 0, 255)), "rgb", alphaneg=True)
    assert negative["red"].getpixel((0, 0))[3] == 155


def test_separations_when_sep_colors_then_closeness_to_each() -> None:
    plates = printing.separations(Image.new("RGB", (1, 1), "white"), "sep", colors=("ffffff", 0), gray=True)
    assert plates["sep_ffffff"].getpixel((0, 0)) == (255, 255, 255)
    assert plates["sep_000000"].getpixel((0, 0)) == (0, 0, 0)


def test_separations_when_dominant_then_largest_cluster_first() -> None:
    image = Image.new("RGB", (10, 10), "blue")
    image.paste(Image.new("RGB", (10, 3), "red"), (0, 0))
    plates = printing.separations(image, "dom", num=2)
    assert plates["dom1"].getpixel((0, 9)) == (0, 0, 255)
    assert plates["dom2"].getpixel((0, 0)) == (255, 0, 0)


@pytest.mark.parametrize("kwargs", [{"mode": "hex"}, {"mode": "sep"}, {"mode": "rgb", "alpha": True, "alphaneg": True}])
def test_separations_when_invalid_then_error(kwargs: dict) -> None:
    with pytest.raises(ValueError, match=r"mode|colors|alpha"):
        printing.separations(Image.new("RGB", (2, 2)), **kwargs)


def test_printing_verbs_write_files(tmp_path: Path) -> None:
    Image.new("RGB", (16, 16), (90, 90, 90)).save(tmp_path / "a.jpg")
    [screen] = printing.halftone(tmp_path / "a.jpg")
    assert Image.open(screen).size == (16, 16)
    plates = printing.colsep(tmp_path / "a.jpg", mode="cmyk", alpha=True, output=tmp_path / "out")
    assert [Path(p).name for p in plates] == ["a_cyan.png", "a_magenta.png", "a_yellow.png", "a_key.png"]
    assert Image.open(plates[3]).mode == "RGBA"


@pytest.mark.filterwarnings("error")
@pytest.mark.parametrize(("num", "distinct"), [(0, 1), (-1, 1), (2, 1), (5, 1), (5, 2), (20, 2)])
def test_separations_when_impossible_dominant_count_then_clear_error(num: int, distinct: int) -> None:
    image = Image.new("RGB", (4, 4), "red")
    if distinct == 2:
        image.putpixel((0, 0), (0, 0, 255))
    with pytest.raises(ValueError, match="num"):
        printing.separations(image, "dom", num=num)


@pytest.mark.filterwarnings("error")
def test_colsep_when_single_pixel_then_no_duplicate_plates(tmp_path: Path) -> None:
    source = tmp_path / "input.png"
    Image.new("RGB", (1, 1), "red").save(source)
    with pytest.raises(ValueError, match="num"):
        printing.colsep(str(source), mode="dom")
    assert list(tmp_path.iterdir()) == [source]
    [target] = printing.colsep(str(source), mode="dom", num=1)
    with Image.open(target) as result:
        assert result.getpixel((0, 0)) == (255, 0, 0)


def test_colsep_when_recursive_then_relative_plates(tmp_path: Path) -> None:
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
        Image.new("RGB", (1, 1), "red").save(tmp_path / folder / "a.png", dpi=(300, 300))
    output = tmp_path / "out"
    paths = printing.colsep(str(tmp_path), mode="rgb", output=output, recursive=True)
    assert len(paths) == 6
    for folder in ("one", "two"):
        with Image.open(output / folder / "a_red.png") as plate:
            assert plate.getpixel((0, 0)) == (255, 0, 0)
            assert plate.info["dpi"] == pytest.approx((300, 300), abs=0.1)
