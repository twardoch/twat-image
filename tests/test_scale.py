# this_file: tests/test_scale.py
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from twat_image import scale


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({"factor": 0.5}, (100, 50)),
        ({"width": 50}, (50, 25)),
        ({"height": 50}, (100, 50)),
        ({"fit": 40}, (40, 20)),
        ({"width": 7, "height": 9}, (7, 9)),
    ],
)
def test_target_size_when_one_dimension_then_ratio_kept(kwargs: dict[str, Any], expected: tuple[int, int]) -> None:
    assert scale.target_size((200, 100), **kwargs) == expected


@pytest.mark.parametrize("kwargs", [{}, {"factor": 0}, {"width": -1}, {"fit": 0}])
def test_target_size_when_invalid_then_error(kwargs: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match=r"positive|provide"):
        scale.target_size((10, 10), **kwargs)


@pytest.mark.parametrize("quality", ["fast", "balanced", "best"])
def test_scale_image_when_pillow_then_size_and_color_kept(quality: str) -> None:
    result = scale.scale_image(Image.new("RGB", (40, 20), "red"), width=10, quality=quality)
    assert result.size == (10, 5)
    assert result.getpixel((5, 2)) == (255, 0, 0)


def test_scale_image_when_opencv_then_rgba_channels_kept() -> None:
    result = scale.scale_image(Image.new("RGBA", (8, 8), (10, 20, 30, 40)), factor=2, engine="opencv")
    assert result.size == (16, 16)
    assert result.getpixel((3, 3)) == (10, 20, 30, 40)


def test_scale_image_when_sips_then_runs_sips(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        assert cmd[:4] == ["sips", "-z", "3", "6"]
        Image.new("RGB", (6, 3), "blue").save(cmd[-1])
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(shutil, "which", lambda _: "/usr/bin/sips")
    monkeypatch.setattr(subprocess, "run", fake_run)
    assert scale.scale_image(Image.new("RGB", (12, 6)), factor=0.5, engine="sips").size == (6, 3)


def test_scale_image_when_wand_missing_then_names_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "wand.image", None)
    with pytest.raises(ImportError, match=r"twat-image\[scale\]"):
        scale.scale_image(Image.new("RGB", (4, 4)), factor=2, engine="wand")


def test_scale_verb_when_folder_then_scaled_copies(tmp_path: Path) -> None:
    Image.new("RGB", (20, 10)).save(tmp_path / "a.png")
    [written] = scale.scale(tmp_path, factor=0.5)
    assert Path(written).name == "a-scaled.png"
    with Image.open(written) as result:
        assert result.size == (10, 5)


def test_target_size_when_odd_then_rounds_nearest() -> None:
    assert scale.target_size((5, 3), width=3) == (3, 2)


@pytest.mark.parametrize("engine", ["pillow", "opencv"])
@pytest.mark.parametrize("ext", ["png", "tiff"])
def test_scale_when_16bit_then_retains_intermediate_samples(tmp_path: Path, ext: str, engine: str) -> None:
    source = tmp_path / f"ramp.{ext}"
    ramp = Image.new("I;16", (4, 1))
    ramp.putdata([0, 256, 32768, 65535])
    ramp.save(source)
    [written] = scale.scale(str(source), width=4, height=2, engine=engine)
    with Image.open(written) as result:
        assert result.mode == "I;16"
        assert [result.getpixel((x, 1)) for x in range(4)] == [0, 256, 32768, 65535]


@pytest.mark.parametrize("engine", ["pillow", "opencv"])
def test_scale_when_cmyk_then_retains_inks_and_icc(tmp_path: Path, engine: str) -> None:
    source = tmp_path / "cmyk.tiff"
    Image.new("CMYK", (6, 4), (5, 27, 128, 200)).save(source, icc_profile=b"ink profile", dpi=(300, 300))
    [written] = scale.scale(str(source), width=3, engine=engine)
    with Image.open(written) as result:
        assert result.mode == "CMYK" and result.getpixel((1, 1)) == (5, 27, 128, 200)
        assert result.info["icc_profile"] == b"ink profile"
        assert result.info["dpi"] == (300, 300)


@pytest.mark.parametrize("mode", ["RGBA", "LA", "La"])
def test_opencv_when_transparency_then_matches_pillow(mode: str) -> None:
    image = Image.new("RGBA", (2, 1), "red")
    image.putpixel((1, 0), (0, 0, 255, 0))
    if mode != "RGBA":
        image = image.convert("LA")
        if mode == "La":
            image = image.convert("La")
    result = scale.scale_image(image, width=1, quality="fast", engine="opencv")
    expected = image.convert("LA") if mode == "La" else image
    assert result.mode == expected.mode
    reference = expected.resize((1, 1), Image.Resampling.BILINEAR)
    assert result.getpixel((0, 0)) == pytest.approx(reference.getpixel((0, 0)), abs=1)


def test_scale_when_16bit_transparent_then_never_clips_samples(tmp_path: Path) -> None:
    source = tmp_path / "key.png"
    ramp = Image.new("I;16", (2, 1))
    ramp.putdata([256, 32768])
    ramp.save(source, transparency=256, icc_profile=b"gray profile")
    [written] = scale.scale(str(source), width=2)
    with Image.open(written) as result:
        assert result.mode == "I;16" and result.info["transparency"] == 256
        assert result.getpixel((1, 0)) == 32768
    with pytest.raises(ValueError, match="transparency"):
        scale.scale(str(source), width=1, output=tmp_path / "smaller.png")
    [tiff] = scale.scale(str(source), width=2, output=tmp_path / "key.tif")
    with Image.open(tiff) as result:
        assert result.convert("RGBA").getchannel("A").tobytes() == bytes([0, 255])
        assert result.info["icc_profile"] == b"gray profile"


@pytest.mark.parametrize("ext", ["jpg", "webp"])
def test_scale_when_keyed_gray_becomes_rgb_then_drop_gray_profile(tmp_path: Path, ext: str) -> None:
    source = tmp_path / "key.png"
    Image.new("I;16", (2, 1)).save(source, transparency=0, icc_profile=b"gray profile")
    [written] = scale.scale(str(source), width=2, output=tmp_path / f"scaled.{ext}")
    with Image.open(written) as result:
        assert result.mode in ("RGB", "RGBA")
        assert not result.info.get("icc_profile"), "a grayscale profile cannot describe RGB channels"
