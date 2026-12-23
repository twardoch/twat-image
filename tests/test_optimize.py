# this_file: tests/test_optimize.py
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageFile, JpegImagePlugin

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


@pytest.mark.skipif(os.name == "nt", reason="Windows paths that differ only in case are the same path")
def test_optimize_when_case_distinct_inputs_then_allow_inplace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    upper = _bloated(tmp_path / "A.png")
    lower = tmp_path / "a.png"
    if lower.exists():
        # Model a second inode on case-insensitive test volumes.
        other = _bloated(tmp_path / "other.png")
        stat = os.stat
        monkeypatch.setattr(os, "stat", lambda path, **kw: stat(other if path == lower else path, **kw))
    else:
        _bloated(lower)
    assert not upper.samefile(lower)
    assert len(optimize.optimize(upper, lower, inplace=True, dry_run=True)) == 2
    with pytest.raises(ValueError, match="same output name"):
        optimize.optimize(upper, lower, inplace=True, dry_run=True, jpeg=True)


def test_optimize_when_dry_run_then_nothing_written(tmp_path: Path) -> None:
    source = _bloated(tmp_path / "a.png")
    optimize.optimize(source, dry_run=True)
    assert [p.name for p in tmp_path.iterdir()] == ["a.png"]


def test_optimize_when_max_width_then_shrunk_only(tmp_path: Path) -> None:
    _bloated(tmp_path / "a.png", (100, 40))
    optimize.optimize(tmp_path / "a.png", max_width=50)
    with Image.open(tmp_path / "a-opt.png") as image:
        assert image.size == (50, 20)


@pytest.mark.parametrize(("quality", "expected"), [(80, "a.jpg"), (1, "a.png")])
def test_optimize_when_jpeg_smaller_then_check_colour_error(tmp_path: Path, quality: int, expected: str) -> None:
    _noise(tmp_path / "a.png")
    optimize.optimize(tmp_path / "a.png", jpeg=True, jpeg_quality=quality, inplace=True)
    assert [p.name for p in tmp_path.iterdir()] == [expected]


def test_optimize_when_jpeg_but_transparent_then_stays_png(tmp_path: Path) -> None:
    Image.new("RGBA", (16, 16), (1, 2, 3, 4)).save(tmp_path / "a.png")
    optimize.optimize(tmp_path / "a.png", jpeg=True)
    assert (tmp_path / "a-opt.png").exists() and not (tmp_path / "a-opt.jpg").exists()


def test_optimize_when_noisy_then_full_chroma_jpeg(tmp_path: Path) -> None:
    source = tmp_path / "noise.png"
    pixels = np.random.default_rng(42).integers(0, 256, (256, 256, 3), dtype=np.uint8)
    Image.fromarray(pixels).save(source)
    previous = ImageFile.MAXBLOCK
    optimize.optimize(source, jpeg=True)
    assert ImageFile.MAXBLOCK == previous, "Pillow settings must be restored"
    with Image.open(tmp_path / "noise-opt.jpg") as result:
        assert result.size == (256, 256) and JpegImagePlugin.get_sampling(result) == 0


def test_jpeg_bytes_when_concurrent_then_restore_pillow_buffer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ImageFile, "MAXBLOCK", 65536)
    first_save, second_save = Event(), Event()
    save = Image.Image.save

    def overlap(image: Image.Image, *args: object, **kwargs: object) -> None:
        if image.width == 256:
            first_save.set()
            second_save.wait(0.5)  # A serialised encoder cannot enter until this save returns.
        else:
            second_save.set()
            first.result(timeout=5)  # If saves overlap, let the first restore MAXBLOCK first.
        save(image, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", overlap)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(optimize._jpeg_bytes, Image.new("RGB", (256, 256)), 80, strip=True)
        assert first_save.wait(5), "the first encoder should reach Pillow"
        assert optimize._jpeg_bytes(Image.new("RGB", (512, 512)), 80, strip=True)
        assert first.result()
    assert ImageFile.MAXBLOCK == 65536, "concurrent encoders must restore the original buffer size"


def test_optimize_when_gray_becomes_rgb_then_omit_gray_profile(tmp_path: Path) -> None:
    source = tmp_path / "gray.png"
    pixels = np.random.default_rng(42).integers(0, 256, (128, 128), dtype=np.uint8)
    Image.fromarray(pixels).save(source, icc_profile=b"gray profile", dpi=(144, 144))
    optimize.optimize(source, jpeg=True, strip=False)
    with Image.open(tmp_path / "gray-opt.jpg") as result:
        assert result.info["dpi"] == (144, 144)
        assert not result.info.get("icc_profile")


@pytest.mark.parametrize("tool", ["jpeg", "oxipng", "optipng", "pngcrush", "pngquant"])
def test_optimize_when_encoder_fails_then_report_and_keep_other_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tool: str
) -> None:
    def fail(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        if tool == "pngquant":
            return subprocess.CompletedProcess(["pngquant"], 1)
        msg = "encoder unavailable"
        if tool == "jpeg":
            raise OverflowError(msg)
        raise OSError(msg)

    if tool == "jpeg":
        monkeypatch.setattr(optimize, "_jpeg_bytes", fail)
    elif tool == "oxipng":
        monkeypatch.setattr(optimize, "_oxipng", lambda: SimpleNamespace(optimize_from_memory=fail))
    else:
        monkeypatch.setattr(shutil, "which", lambda name: name if name == tool else None)
        monkeypatch.setattr(subprocess, "run", fail)
    source = _noise(tmp_path / "a.png") if tool == "oxipng" else _bloated(tmp_path / "a.png")
    [line] = optimize.optimize(source, jpeg=True)
    assert ("jpeg" if tool == "oxipng" else "oxipng") in line, "another encoder should still win"
    error = capsys.readouterr().err.lower()
    assert tool in error and ("1" if tool == "pngquant" else "encoder unavailable") in error


def test_optimize_when_pngquant_present_then_used_with_quality(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        calls.append(cmd)
        with Image.open(cmd[-1]) as image:
            image.quantize(32).save(cmd[cmd.index("--output") + 1])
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


def test_optimize_when_inplace_and_output_then_reject(tmp_path: Path) -> None:
    source = _bloated(tmp_path / "a.png")
    before = source.read_bytes()
    with pytest.raises(ValueError, match="output"):
        optimize.optimize(source, output=tmp_path / "copy.png", inplace=True)
    assert source.read_bytes() == before


def test_optimize_when_jpeg_input_then_refuse_before_writing(tmp_path: Path) -> None:
    source = _noise(tmp_path / "a.png")
    target = tmp_path / "a.jpg"
    Image.new("RGB", (4, 4), "red").save(target)
    before = [p.read_bytes() for p in (source, target)]
    with pytest.raises(ValueError, match=r"input|convert"):
        optimize.optimize(source, target, inplace=True, jpeg=True, overwrite=True)
    assert [p.read_bytes() for p in (source, target)] == before


@pytest.mark.parametrize("link", [True, False])
def test_optimize_when_late_jpeg_collision_then_keep_batch(tmp_path: Path, link: bool) -> None:
    a = _noise(tmp_path / "a.png")
    b = _noise(tmp_path / "b.png")
    other = tmp_path / "b.jpg"
    if link:
        other.hardlink_to(a)
    else:
        Image.new("RGB", (1, 1), "blue").save(other)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    with pytest.raises(ValueError if link else FileExistsError):
        optimize.optimize(a, b, jpeg=True, inplace=True, overwrite=link)
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_optimize_when_two_sources_share_jpeg_then_refuse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _noise(tmp_path / "a.png")
    b = tmp_path / "a.PNG"
    if not b.exists():
        _noise(b)
    # Keep both spellings in the batch even on a case-insensitive volume.
    monkeypatch.setattr(optimize, "expand_inputs", lambda *args, **kwargs: [a, b])
    before = a.read_bytes(), b.read_bytes()
    with pytest.raises(ValueError, match=r"input|same output"):
        optimize.optimize(a, b, inplace=True, jpeg=True, overwrite=True)
    assert (a.read_bytes(), b.read_bytes()) == before and not (tmp_path / "a.jpg").exists()


@pytest.mark.parametrize("invalid", ["garbage", "truncated", "missing_crc", "size", "format", "colour", "alpha", "tie"])
@pytest.mark.parametrize("tool", ["optipng", "pngquant"])
def test_optimize_when_bad_candidate_then_keep_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], invalid: str, tool: str
) -> None:
    source = _bloated(tmp_path / "a.png")
    before = source.read_bytes()
    inode = source.stat().st_ino

    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        candidate = Path(cmd[cmd.index("-out" if tool == "optipng" else "--output") + 1])
        size = (1, 1) if invalid == "size" else (64, 64)
        color = (10, 120, 30, 0) if invalid == "alpha" else (10, 120, 30, 255)
        image = Image.new("RGBA", size, "blue" if invalid == "colour" else color)
        image.save(candidate, format="TIFF" if invalid == "format" else "PNG", compression="tiff_deflate")
        if invalid == "garbage":
            candidate.write_bytes(b"not a PNG")
        elif invalid == "truncated":
            candidate.write_bytes(candidate.read_bytes()[:-15])
        elif invalid == "missing_crc":
            candidate.write_bytes(candidate.read_bytes()[:-1])
        elif invalid == "tie":
            candidate.write_bytes(before)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(shutil, "which", lambda name: name if name == tool else None)
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setitem(sys.modules, "oxipng", None)
    [line] = optimize.optimize(source, inplace=True, lossy=tool == "pngquant")
    assert source.read_bytes() == before and source.stat().st_ino == inode
    assert "unchanged" in line
    if invalid != "tie":
        assert tool in capsys.readouterr().err, "report which tool produced an invalid candidate"


def test_optimize_when_convert_then_limit_width_and_keep_sources(tmp_path: Path) -> None:
    photo = tmp_path / "photo.jpg"
    Image.new("RGB", (2048, 1024), "red").save(photo, dpi=(144, 144))
    logo = _bloated(tmp_path / "logo.png")
    before = [p.read_bytes() for p in (photo, logo)]
    lines = optimize.optimize(photo, logo, convert=True, strip=False)
    assert len(lines) == 2 and "converted" in lines[0] and "photo-opt.png" in lines[0]
    with Image.open(tmp_path / "photo-opt.png") as image:
        assert image.size == (1024, 512) and image.format == "PNG"
        assert image.info["dpi"] == pytest.approx((144, 144), abs=0.1)
    assert [p.read_bytes() for p in (photo, logo)] == before


def test_optimize_when_high_depth_resize_then_preserve_samples_and_mode(tmp_path: Path) -> None:
    source = tmp_path / "ramp.png"
    pixels = np.array([[0, 256, 32768, 65535]], dtype=np.uint16)
    image = Image.fromarray(pixels)
    image.save(source)
    expected = image.resize((2, 1), Image.Resampling.LANCZOS)
    source.chmod(0o600)
    mode = source.stat().st_mode & 0o777  # Windows keeps only read-only
    optimize.optimize(source, max_width=2, inplace=True)
    with Image.open(source) as result:
        assert result.mode == "I;16" and np.array_equal(np.asarray(result), np.asarray(expected))
    assert source.stat().st_mode & 0o777 == mode


def test_optimize_when_recursive_then_exclude_output(tmp_path: Path) -> None:
    output = tmp_path / "out"
    for subdir in ["one", "two"]:
        (tmp_path / subdir).mkdir()
        _bloated(tmp_path / subdir / "same.png")
    for overwrite in (False, True):
        lines = optimize.optimize(tmp_path, output=output, recursive=True, overwrite=overwrite)
        assert len(lines) == 2
    assert {p.relative_to(output).as_posix() for p in output.rglob("*.png")} == {"one/same.png", "two/same.png"}


def test_optimize_when_lossless_stage_alters_quantized_pixels_then_keep_quantized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        if cmd[0] == "pngquant":
            with Image.open(cmd[-1]) as image:
                image.quantize(32).save(cmd[cmd.index("--output") + 1])
        else:
            Image.new("RGB", (64, 64), "blue").save(cmd[cmd.index("-out") + 1])
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(shutil, "which", lambda name: name if name in {"pngquant", "optipng"} else None)
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setitem(sys.modules, "oxipng", None)
    source = _noise(tmp_path / "noise.png")
    [line] = optimize.optimize(source, inplace=True)
    with Image.open(source) as image:
        assert image.mode == "P" and "optipng" not in line


def test_optimize_when_16bit_png_loses_transparency_then_keep_original(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "key.png"
    pixels = Image.new("I;16", (64, 64), 256)
    pixels.save(source, compress_level=0, transparency=256)
    before = source.read_bytes()

    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        pixels.save(cmd[cmd.index("-out") + 1])
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(shutil, "which", lambda name: name if name == "optipng" else None)
    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setitem(sys.modules, "oxipng", None)
    optimize.optimize(source, inplace=True, lossy=False)
    assert source.read_bytes() == before


@pytest.mark.parametrize("conversion", [True, False])
def test_optimize_when_file_would_be_output_parent_then_nothing_written(tmp_path: Path, conversion: bool) -> None:
    root = tmp_path / "source"
    root.mkdir()
    folder = root / ("a.png" if conversion else "a.jpg")
    folder.mkdir()
    _bloated(folder / "member.png")
    if conversion:
        Image.new("RGB", (4, 4), "red").save(root / "a.jpg")
    else:
        _noise(root / "a.png")
    output = tmp_path / "out"
    with pytest.raises(ValueError, match="output"):
        optimize.optimize(root, output=output, convert=conversion, jpeg=not conversion, recursive=True)
    assert not output.exists()


@pytest.mark.parametrize(
    "mode",
    [
        pytest.param(0o600, marks=pytest.mark.skipif(os.name == "nt", reason="Windows has no owner-only mode")),
        0o444,
    ],
)
def test_inplace_jpeg_when_private_then_permissions_cannot_widen(tmp_path: Path, mode: int) -> None:
    source = _noise(tmp_path / "a.png")
    source.chmod(mode)
    previous = os.umask(0o022)
    try:
        with pytest.raises(PermissionError, match=r"permissions|read-only"):
            optimize.optimize(source, jpeg=True, inplace=True)
    finally:
        os.umask(previous)
    assert list(tmp_path.iterdir()) == [source]
