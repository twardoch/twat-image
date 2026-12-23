# this_file: tests/test_scanify.py
from pathlib import Path

import pytest
from PIL import Image

from twat_image.scanify import ScanSettings, scanify, scanify_image, variant_settings


def _page() -> Image.Image:
    image = Image.new("RGB", (120, 80), "white")
    image.paste(Image.new("RGB", (60, 20), "black"), (30, 30))
    return image


def test_scanify_image_when_same_seed_then_identical() -> None:
    first, quality = scanify_image(_page(), seed=7)
    second, _ = scanify_image(_page(), seed=7)
    assert first.tobytes() == second.tobytes()
    assert 85 <= quality <= 95


def test_scanify_image_when_defaults_then_dirty_but_recognizable() -> None:
    result, _ = scanify_image(_page(), seed=1)
    assert result.mode == "RGB"
    assert result.width >= 120 and result.height >= 80
    assert result.convert("L").getextrema()[0] < 80
    assert len(result.getcolors(100_000)) > 50, "noise makes many colours"


def test_scanify_image_when_no_effects_then_unchanged() -> None:
    off = ScanSettings((0, 0), (0, 0), (0, 0), (1, 1), (1, 1), (90, 90), 0, 0)
    result, quality = scanify_image(_page(), off, seed=1)
    assert result.tobytes() == _page().tobytes()
    assert quality == 90


def test_scanify_image_when_transparent_then_white_paper() -> None:
    result, _ = scanify_image(Image.new("RGBA", (40, 40), (0, 0, 0, 0)), seed=3)
    assert result.convert("L").getpixel((20, 20)) > 200


def test_variant_settings_when_indices_differ_then_settings_differ() -> None:
    assert variant_settings(0) == variant_settings(0)
    assert len({variant_settings(i).rotation for i in range(5)}) == 5


def test_scanify_verb_when_mix_then_numbered_jpegs(tmp_path: Path) -> None:
    _page().save(tmp_path / "p.png")
    written = scanify(tmp_path / "p.png", mix=3, seed=1)
    assert [Path(p).name for p in written] == ["p-scan-001.jpg", "p-scan-002.jpg", "p-scan-003.jpg"]
    assert Image.open(written[0]).format == "JPEG"


def test_scanify_verb_when_output_exists_then_refuses(tmp_path: Path) -> None:
    _page().save(tmp_path / "p.png")
    [first] = scanify(tmp_path / "p.png", seed=1)
    assert Path(first).name == "p-scan.jpg"
    with pytest.raises(FileExistsError):
        scanify(tmp_path / "p.png", seed=1)
