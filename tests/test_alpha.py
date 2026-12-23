# this_file: tests/test_alpha.py
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from twat_image import alpha
from twat_image.gray2alpha import gray2alpha


def test_matte_when_half_transparent_then_alpha_and_color_recovered() -> None:
    # 50% opaque red over white and over black
    white = Image.new("RGB", (2, 2), (255, 127, 127))
    black = Image.new("RGB", (2, 2), (128, 0, 0))
    r, g, b, a = alpha.matte_from_backgrounds(white, black).getpixel((0, 0))
    assert a == pytest.approx(128, abs=2)
    assert (r, g, b) == pytest.approx((255, 0, 0), abs=3)


def test_matte_when_sizes_differ_then_error() -> None:
    with pytest.raises(ValueError, match="size"):
        alpha.matte_from_backgrounds(Image.new("RGB", (2, 2)), Image.new("RGB", (3, 2)))


def test_flatten_when_transparent_then_background_color(tmp_path: Path) -> None:
    Image.new("RGBA", (2, 2), (0, 0, 0, 0)).save(tmp_path / "a.png")
    [written] = alpha.flatten(tmp_path / "a.png", color="00ff00")
    with Image.open(written) as result:
        assert result.mode == "RGB"
        assert result.getpixel((0, 0)) == (0, 255, 0)


@pytest.mark.parametrize("contrast", ["autocontrast", "equalize", "sigmoid", "none"])
def test_to_gray_when_contrast_method_then_single_channel(contrast: str) -> None:
    image = Image.new("RGB", (4, 1), (100, 100, 100))
    image.putpixel((0, 0), (150, 150, 150))
    result = alpha.to_gray(image, contrast=contrast)
    assert result.mode == "L"
    assert result.getpixel((0, 0)) > result.getpixel((1, 0))


def test_to_gray_when_median_then_speck_removed() -> None:
    image = Image.new("L", (5, 5), 100)
    image.putpixel((2, 2), 255)
    assert alpha.to_gray(image, contrast="none", denoise="median").getpixel((2, 2)) == 100


def test_gray_verb_when_alpha_then_dark_is_opaque(tmp_path: Path) -> None:
    image = Image.new("L", (2, 1), 0)
    image.putpixel((1, 0), 255)
    image.save(tmp_path / "a.png")
    [written] = alpha.gray(tmp_path / "a.png", alpha=True, color="ff0000")
    result = Image.open(written)
    assert result.getpixel((0, 0)) == (255, 0, 0, 255)
    assert result.getpixel((1, 0))[3] == 0


def test_matte_verb_writes_png(tmp_path: Path) -> None:
    Image.new("RGB", (2, 2), "white").save(tmp_path / "w.png")
    Image.new("RGB", (2, 2), "black").save(tmp_path / "b.png")
    written = alpha.matte(tmp_path / "w.png", tmp_path / "b.png")
    assert Image.open(written).getpixel((0, 0))[3] == 0


def test_gray2alpha_when_output_exists_then_refuses(tmp_path: Path) -> None:
    Image.new("L", (2, 2), 0).save(tmp_path / "a.png")
    Image.new("L", (2, 2), 0).save(tmp_path / "b.png")
    with pytest.raises(FileExistsError):
        gray2alpha(tmp_path / "a.png", tmp_path / "b.png")
    gray2alpha(tmp_path / "a.png", tmp_path / "b.png", color=0, overwrite=True)
    with Image.open(tmp_path / "b.png") as result:
        assert result.mode == "RGBA"


def test_gray2alpha_when_folder_then_converts_each(tmp_path: Path) -> None:
    source = tmp_path / "in"
    source.mkdir()
    Image.new("L", (2, 2), 0).save(source / "a.jpg")
    gray2alpha(source, tmp_path / "out")
    assert Image.open(tmp_path / "out" / "a.png").getpixel((0, 0))[3] == 255


def test_to_gray_when_16bit_then_scaled_samples() -> None:
    image = Image.new("I;16", (4, 1))
    image.putdata([0, 256, 32768, 65535])
    assert alpha.to_gray(image, contrast="none").tobytes() == bytes([0, 1, 128, 255])


def test_to_gray_when_untagged_cmyk_then_error() -> None:
    with pytest.raises(ValueError, match="CMYK"):
        alpha.to_gray(Image.new("CMYK", (1, 1)))


def test_alpha_required_when_jpeg_then_reject_before_write(tmp_path: Path) -> None:
    source = str(tmp_path / "source.png")
    Image.new("L", (2, 2)).save(source)
    target = tmp_path / "cut.jpg"
    with pytest.raises(ValueError, match=r"(?i)alpha"):
        alpha.gray(source, alpha=True, output=target)
    with pytest.raises(ValueError, match=r"(?i)alpha"):
        alpha.matte(source, source, output=target)
    assert not target.exists()


def test_flatten_when_tiff_then_stays_tiff(tmp_path: Path) -> None:
    source = tmp_path / "transparent.tiff"
    Image.new("RGBA", (2, 1)).save(source)
    [written] = alpha.flatten(str(source))
    with Image.open(written) as result:
        assert result.format == "TIFF" and result.getpixel((0, 0)) == (255, 255, 255)


@pytest.mark.filterwarnings("error")
def test_to_gray_when_palette_alpha_then_luminance_without_warnings() -> None:
    image = Image.new("P", (2, 1))
    image.putpalette([255, 0, 0, 0, 0, 255])
    image.putpixel((1, 0), 1)
    image.info["transparency"] = bytes([0, 120])
    assert alpha.to_gray(image, contrast="none").tobytes() == bytes([76, 29])


@pytest.mark.parametrize("denoise", ["bilateral", "nlmeans"])
def test_to_gray_when_opencv_denoise_then_noise_drops_and_edge_stays(denoise: str) -> None:
    rng = np.random.default_rng(1)
    clean = np.full((48, 48), 60.0)
    clean[:, 24:] = 200
    noisy = np.clip(clean + rng.normal(0, 4, clean.shape), 0, 255).astype(np.uint8)
    result = np.asarray(alpha.to_gray(Image.fromarray(noisy), contrast="none", denoise=denoise, strength=9))
    assert result.shape == noisy.shape
    assert result[:, :20].std() < noisy[:, :20].std() * 0.7
    assert abs(result[:, 23].mean() - 60) < 5 and abs(result[:, 24].mean() - 200) < 5


@pytest.mark.parametrize(
    ("denoise", "function", "expected"),
    [("bilateral", "bilateralFilter", (4, 8, 2.0)), ("nlmeans", "fastNlMeansDenoising", (None, 12, 7, 21))],
)
def test_to_gray_when_opencv_denoise_then_source_parameters(
    monkeypatch: pytest.MonkeyPatch, denoise: str, function: str, expected: tuple[object, ...]
) -> None:
    calls = []

    def fake(samples: np.ndarray, *args: object) -> np.ndarray:
        calls.append(args)
        return samples

    monkeypatch.setattr(f"cv2.{function}", fake)
    alpha.to_gray(Image.new("L", (4, 4)), denoise=denoise, strength=4)
    assert calls == [expected]


@pytest.mark.parametrize("denoise", ["bilateral", "nlmeans"])
def test_to_gray_when_opencv_denoise_unusable_then_clear_error(monkeypatch: pytest.MonkeyPatch, denoise: str) -> None:
    with pytest.raises(ValueError, match="strength"):
        alpha.to_gray(Image.new("L", (4, 4)), denoise=denoise, strength=0)
    monkeypatch.setitem(sys.modules, "cv2", None)
    with pytest.raises(ImportError, match=r"twat-image\[scale\]"):
        alpha.to_gray(Image.new("L", (4, 4)), denoise=denoise)
    alpha.to_gray(Image.new("L", (4, 4)), denoise="median")


def test_gray_verb_when_nlmeans_then_file_written(tmp_path: Path) -> None:
    Image.new("RGB", (16, 16), "red").save(tmp_path / "a.png")
    [written] = alpha.gray(str(tmp_path / "a.png"), denoise="nlmeans", contrast="none")
    with Image.open(written) as image:
        assert (image.mode, image.getpixel((8, 8))) == ("L", 76)
