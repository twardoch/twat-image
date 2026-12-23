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
    assert Image.open(written).size == (10, 5)
