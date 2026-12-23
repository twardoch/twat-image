# this_file: tests/test_background.py
import io
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image

from twat_image import background


def _scene() -> Image.Image:
    image = Image.new("RGB", (10, 10), (200, 210, 220))
    image.paste(Image.new("RGB", (4, 4), "red"), (3, 3))
    return image


def _mask() -> Image.Image:
    mask = Image.new("L", (10, 10), 0)
    mask.paste(255, (3, 3, 7, 7))
    return mask


@pytest.fixture
def fake_vision(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(background, "vision_mask", lambda _: _mask())


@pytest.mark.parametrize(("grow", "expected"), [(0, 16), (1, 36), (-1, 4)])
def test_adjust_mask_when_grow_or_shrink_then_area_changes(grow: int, expected: int) -> None:
    result = background.adjust_mask(_mask(), grow=grow)
    assert result.histogram()[255] == expected


def test_cut_out_then_background_transparent() -> None:
    result = background.cut_out(_scene(), _mask())
    assert result.getpixel((0, 0))[3] == 0
    assert result.getpixel((4, 4)) == (255, 0, 0, 255)


def test_unify_background_when_white_then_background_white_subject_kept() -> None:
    result = background.unify_background(_scene(), _mask(), color="white", strength=100)
    assert result.getpixel((0, 0)) == (255, 255, 255)
    assert result.getpixel((4, 4)) == (255, 0, 0)


def test_unify_background_when_no_color_then_mean_of_background() -> None:
    scene = _scene()
    scene.putpixel((0, 0), (100, 100, 100))
    result = background.unify_background(scene, _mask(), strength=100)
    assert result.getpixel((0, 0)) == result.getpixel((9, 9))


def test_background_verbs_write_expected_files(tmp_path: Path, fake_vision: None) -> None:
    _scene().save(tmp_path / "a.jpg")
    [cut] = background.rmbg(tmp_path / "a.jpg")
    assert Path(cut).name == "a_rmbg.png"
    assert Image.open(cut).getpixel((0, 0))[3] == 0
    [mask] = background.mask(tmp_path / "a.jpg")
    with Image.open(mask) as result:
        assert result.mode == "L"
    [flat] = background.unibg(tmp_path / "a.jpg", color="black", strength=100)
    assert max(Image.open(flat).getpixel((0, 0))) < 10


def test_vision_mask_when_not_installed_then_names_extra(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "Vision", None)
    _scene().save(tmp_path / "a.png")
    with pytest.raises(ImportError, match=r"twat-image\[macos\]"):
        background.rmbg(tmp_path / "a.png")


def test_vision_mask_passes_no_options_and_resizes_mask(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real framework rejects an empty options dict, so the handler must get None."""
    encoded = io.BytesIO()
    Image.new("L", (5, 5), 255).save(encoded, format="PNG")
    fakes = {name: MagicMock() for name in ("Vision", "AppKit", "Quartz", "Foundation")}
    for name, module in fakes.items():
        monkeypatch.setitem(sys.modules, name, module)
    handler = fakes["Vision"].VNImageRequestHandler.alloc.return_value.initWithData_options_
    handler.return_value.performRequests_error_.return_value = (True, None)
    bitmap = fakes["AppKit"].NSBitmapImageRep.alloc.return_value.initWithCGImage_.return_value
    bitmap.representationUsingType_properties_.return_value = encoded.getvalue()
    mask = background.vision_mask(_scene())
    assert mask.size == (10, 10) and mask.getextrema() == (255, 255)
    assert handler.call_args.args[1] is None


def test_cut_out_when_existing_alpha_then_multiplies_coverage() -> None:
    image = Image.new("RGBA", (2, 1), (0, 0, 255, 0))
    image.putpixel((1, 0), (255, 0, 0, 128))
    mask = Image.new("L", (2, 1), 255)
    mask.putpixel((1, 0), 128)
    result = background.cut_out(image, mask)
    assert result.getchannel("A").tobytes() == bytes([0, 64])


@pytest.mark.parametrize("color", ["white", "black"])
def test_unibg_when_preset_options_then_keeps_subject(tmp_path: Path, fake_vision: None, color: str) -> None:
    source = tmp_path / "scene.png"
    _scene().save(source)
    [written] = background.unibg(str(source), color=color, strength=100, blur=30, grow=-20, keep_foreground=True)
    with Image.open(written) as result:
        assert result.getpixel((0, 0)) == (255 if color == "white" else 0,) * 3
        assert result.getpixel((4, 4)) == (255, 0, 0)
