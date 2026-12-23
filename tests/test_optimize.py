# this_file: tests/test_optimize.py
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from twat_image import optimize


@pytest.fixture(autouse=True)
def no_binaries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: None)


def _bloated(path: Path, size: tuple[int, int] = (64, 64)) -> Path:
    Image.new("RGB", size, (10, 120, 30)).save(path, compress_level=0)
    return path


def _noise(path: Path) -> Path:
    data = np.random.default_rng(0).integers(0, 255, (64, 64, 3), dtype=np.uint8)
    Image.fromarray(data).save(path)
    return path


def test_optimize_when_default_then_smaller_copy_and_same_pixels(tmp_path: Path) -> None:
    source = _bloated(tmp_path / "a.png")
    before = source.stat().st_size
    [line] = optimize.optimize(source)
    result = tmp_path / "a-opt.png"
    assert result.stat().st_size < before and source.stat().st_size == before
    with Image.open(result) as image:
        assert image.convert("RGB").getpixel((5, 5)) == (10, 120, 30)
    assert "oxipng" in line


def test_optimize_when_inplace_then_original_replaced(tmp_path: Path) -> None:
    source = _bloated(tmp_path / "a.png")
    before = source.stat().st_size
    optimize.optimize(source, inplace=True)
    assert source.stat().st_size < before
    assert [p.name for p in tmp_path.iterdir()] == ["a.png"]


def test_optimize_when_dry_run_then_nothing_written(tmp_path: Path) -> None:
    source = _bloated(tmp_path / "a.png")
    optimize.optimize(source, dry_run=True)
    assert [p.name for p in tmp_path.iterdir()] == ["a.png"]


def test_optimize_when_max_width_then_shrunk_only(tmp_path: Path) -> None:
    _bloated(tmp_path / "a.png", (100, 40))
    optimize.optimize(tmp_path / "a.png", max_width=50)
    with Image.open(tmp_path / "a-opt.png") as image:
        assert image.size == (50, 20)


def test_optimize_when_jpeg_smaller_and_opaque_then_writes_jpg(tmp_path: Path) -> None:
    _noise(tmp_path / "a.png")
    optimize.optimize(tmp_path / "a.png", jpeg=True, inplace=True)
    assert [p.name for p in tmp_path.iterdir()] == ["a.jpg"]


def test_optimize_when_jpeg_but_transparent_then_stays_png(tmp_path: Path) -> None:
    Image.new("RGBA", (16, 16), (1, 2, 3, 4)).save(tmp_path / "a.png")
    optimize.optimize(tmp_path / "a.png", jpeg=True)
    assert (tmp_path / "a-opt.png").exists() and not (tmp_path / "a-opt.jpg").exists()


def test_optimize_when_pngquant_present_then_used_with_quality(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(cmd)
        Image.new("P", (1, 1)).save(cmd[cmd.index("--output") + 1])
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}" if name == "pngquant" else None)
    monkeypatch.setattr(subprocess, "run", fake_run)
    [line] = optimize.optimize(_noise(tmp_path / "a.png"), quality="50-60")
    assert calls[0][0] == "/bin/pngquant" and "50-60" in calls[0]
    assert "pngquant" in line


def test_optimize_when_no_tool_then_error_names_extra(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "oxipng", None)
    with pytest.raises(RuntimeError, match=r"twat-image\[optimize\]"):
        optimize.optimize(_bloated(tmp_path / "a.png"))


@pytest.mark.parametrize("kwargs", [{"level": 4}, {"quality": "high"}])
def test_optimize_when_bad_option_then_error(tmp_path: Path, kwargs: dict) -> None:
    with pytest.raises(ValueError, match=r"level|quality"):
        optimize.optimize(_bloated(tmp_path / "a.png"), **kwargs)
