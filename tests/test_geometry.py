# this_file: tests/test_geometry.py
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from twat_image import geometry
from twat_image.__main__ import main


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


def test_recanvas_when_transparent_fill_then_transparent_right_and_bottom() -> None:
    result = geometry.recanvas(Image.new("RGB", (2, 2), "red"), width=4, height=3, fill="transparent")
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


def test_crop_box_when_zero_axis_then_keep_original_dimension() -> None:
    assert geometry.crop_box((200, 200), size="0x100") == (0, 50, 200, 150)
    assert geometry.crop_box((200, 200), size="100x0") == (50, 0, 150, 200)
    with pytest.raises(ValueError, match="positive"):
        geometry.crop_box((200, 200), ratio="0:1")


@pytest.mark.parametrize("size", [0, -1])
def test_recanvas_when_dimension_nonpositive_then_error(size: int) -> None:
    with pytest.raises(ValueError, match="positive"):
        geometry.recanvas(_quadrants(), width=size)


def test_resize_canvas_when_centered_through_fire_then_crop_and_pad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, result = tmp_path / "row.png", tmp_path / "canvas.png"
    row = Image.new("L", (5, 1))
    row.putdata([10, 20, 30, 40, 50])
    row.save(source)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            *("twat-image", "recanvas", str(source), "--width=4", "--height=3", "--center"),
            *("--fill=transparent", "--output", str(result)),
        ],
    )
    main()
    with Image.open(result) as image:
        assert image.size == (4, 3)
        assert [image.getpixel((x, 1)) for x in range(4)] == [(v, v, v, 255) for v in (10, 20, 30, 40)]
        assert image.getchannel("A").crop((0, 0, 4, 1)).getextrema() == (0, 0)
        assert image.getchannel("A").crop((0, 2, 4, 3)).getextrema() == (0, 0)


def test_crop_recursive_when_nested_output_then_relative_sources_only(tmp_path: Path) -> None:
    out = tmp_path / "out"
    for folder in ("one", "two", "out"):
        (tmp_path / folder).mkdir()
        _quadrants().save(tmp_path / folder / "a.png")
    written = geometry.crop(str(tmp_path), ratio="1:2", output=out, recursive=True)
    assert [Path(path).relative_to(out).as_posix() for path in written] == ["one/a.png", "two/a.png"]
    for path in written:
        with Image.open(path) as result:
            assert result.size == (4, 8)


def test_outcrop_when_no_margins_then_square_unchanged(tmp_path: Path) -> None:
    source = tmp_path / "a.png"
    _quadrants().save(source)
    [result] = geometry.outcrop(str(source))
    with Image.open(result) as image:
        assert image.size == (8, 8)


@pytest.mark.parametrize("options", [{}, {"fill": "ns"}, {"fill": "NS"}, {"fill": "telea"}])
def test_recanvas_when_inpainting_then_colors_continue_and_original_kept(options: dict[str, str]) -> None:
    source = _quadrants(16)
    result = geometry.recanvas(source, width=24, height=20, center=True, **options)
    assert result.size == (24, 20)
    assert result.getchannel("A").getextrema() == (255, 255), "opaque images stay opaque"
    assert result.crop((4, 2, 20, 18)).convert("RGB").tobytes() == source.tobytes()
    corners = [result.getpixel(p)[:3] for p in [(0, 0), (23, 0), (0, 19), (23, 19)]]
    for corner, color in zip(corners, [(255, 0, 0), (0, 128, 0), (0, 0, 255), (255, 255, 255)], strict=True):
        assert corner == pytest.approx(color, abs=40), "the nearest quadrant dominates"


def test_recanvas_when_methods_differ_then_each_calls_its_own_algorithm() -> None:
    source = Image.linear_gradient("L").resize((16, 16)).rotate(30)
    results = [geometry.recanvas(source, width=32, fill=fill) for fill in ("ns", "telea")]
    assert results[0].tobytes() == geometry.recanvas(source, width=32).tobytes(), "ns is the default"
    assert results[0].tobytes() != results[1].tobytes()


@pytest.mark.parametrize("fill", ["ns", "telea"])
def test_recanvas_when_inpainting_transparency_then_hidden_color_stays_hidden(fill: str) -> None:
    source = Image.new("RGBA", (32, 32), (0, 255, 0, 0))
    source.paste((255, 0, 0, 255), (0, 0, 32, 16))
    result = geometry.recanvas(source, width=64, fill=fill)
    assert result.crop((0, 0, 32, 32)).convert("RGBa").tobytes() == source.convert("RGBa").tobytes()
    assert result.getpixel((32, 0)) == pytest.approx((255, 0, 0, 255), abs=12), "opaque rows continue"
    assert result.getpixel((32, 31))[3] <= 12, "transparent rows continue"
    seam = [result.getpixel((x, y)) for x in range(32, 64) for y in range(32)]
    assert max(pixel[1] for pixel in seam if pixel[3] > 40) <= 25, "hidden green must not leak"


def test_recanvas_when_one_axis_grows_and_other_shrinks_then_requested_size() -> None:
    for center in (False, True):
        result = geometry.recanvas(Image.new("RGB", (8, 8), "red"), width=12, height=4, center=center)
        assert result.size == (12, 4)
        assert result.getpixel((11, 3)) == (255, 0, 0, 255)


def test_recanvas_when_opencv_missing_then_only_inpainting_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "cv2", None)
    source = tmp_path / "a.png"
    Image.new("RGB", (4, 4), "red").save(source)
    with pytest.raises(ImportError, match=r"twat-image\[scale\]"):
        geometry.resize_canvas(str(source), width=8)
    assert list(tmp_path.iterdir()) == [source]
    assert geometry.recanvas(Image.open(source), width=2).size == (2, 4), "cropping needs no fill"
    assert geometry.recanvas(Image.open(source), width=8, fill="transparent").getpixel((7, 0)) == (0, 0, 0, 0)
    assert geometry.recanvas(Image.open(source), width=8, fill="blue").getpixel((7, 0)) == (0, 0, 255, 255)


def test_resize_canvas_when_inpainting_then_jpeg_allowed_and_transparent_refused(tmp_path: Path) -> None:
    source = tmp_path / "a.png"
    Image.new("RGB", (4, 4), "red").save(source)
    [written] = geometry.resize_canvas(str(source), width=8, output=tmp_path / "wide.jpg")
    with Image.open(written) as image:
        assert (image.format, image.size) == ("JPEG", (8, 4))
    with pytest.raises(ValueError, match="alpha output"):
        geometry.resize_canvas(str(source), width=8, fill="transparent", output=tmp_path / "clear.jpg")
    with pytest.raises(FileExistsError):
        geometry.resize_canvas(str(source), width=6, output=tmp_path / "wide.jpg")


@pytest.mark.parametrize("ext", ["jpg", "bmp", "gif"])
@pytest.mark.parametrize("width", [4, 12])
def test_resize_canvas_when_result_transparent_then_opaque_format_refused(tmp_path: Path, ext: str, width: int) -> None:
    source = tmp_path / "a.png"
    Image.new("RGBA", (8, 8), (255, 0, 0, 100)).save(source)
    with pytest.raises(ValueError, match="alpha output requires"):
        geometry.resize_canvas(str(source), width=width, output=tmp_path / f"grow.{ext}")
    assert list(tmp_path.iterdir()) == [source]


def test_resize_canvas_when_crop_removes_transparency_then_jpeg_allowed(tmp_path: Path) -> None:
    image = Image.new("RGBA", (8, 8), "red")
    image.paste((0, 0, 0, 0), (4, 0, 8, 8))
    image.save(tmp_path / "a.png")
    [written] = geometry.resize_canvas(str(tmp_path / "a.png"), width=4, output=tmp_path / "a.jpg")
    with Image.open(written) as result:
        assert result.size == (4, 8)


def test_resize_canvas_when_opencv_missing_and_later_image_grows_then_nothing_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "cv2", None)
    Image.new("RGB", (16, 8)).save(tmp_path / "a.png")
    # Stored 16x8 but displayed 8x16, so a width of 12 adds space.
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (16, 8)).save(tmp_path / "b.jpg", exif=exif)
    out = tmp_path / "out"
    with pytest.raises(ImportError, match=r"twat-image\[scale\]"):
        geometry.resize_canvas(str(tmp_path), width=12, output=out)
    assert not out.exists()
    assert len(geometry.resize_canvas(str(tmp_path), width=8, output=out)) == 2, "cropping needs no OpenCV"


@pytest.mark.parametrize("fill", ["ns", "telea"])
def test_recanvas_when_partly_transparent_then_color_neither_shifts_nor_darkens(fill: str) -> None:
    even = geometry.recanvas(Image.new("RGBA", (16, 16), (100, 50, 20, 128)), width=24, fill=fill)
    assert even.getpixel((20, 8)) == pytest.approx((100, 50, 20, 128), abs=12)
    half = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    half.paste((255, 0, 0, 255), (0, 0, 32, 16))
    grown = np.asarray(geometry.recanvas(half, width=64, fill=fill))[:, 32:]
    assert grown[grown[..., 3] > 40][:, 0].min() >= 240, "transparent pixels must not darken the edge"


def test_recanvas_when_inpainted_pixel_transparent_then_no_hidden_color() -> None:
    half = Image.new("RGBA", (11, 11), (0, 0, 0, 0))
    half.paste((255, 200, 90, 255), (0, 0, 11, 5))
    grown = np.asarray(geometry.recanvas(half, width=33, height=22, fill="telea"))
    clear = grown[grown[..., 3] == 0]
    assert len(clear) and not clear.any()
