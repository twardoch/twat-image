# this_file: tests/test_proxy.py
import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from twat_image import proxy


@pytest.mark.parametrize(
    ("width", "height", "expected"),
    [(50, 50, (50, 50)), ("50%", "25%", (40, 10)), ("100", None, (100, 50))],
)
def test_proxy_size_when_numbers_or_percent_then_pixels(width: object, height: object, expected: tuple) -> None:
    assert proxy.proxy_size((80, 40), width, height) == expected


@pytest.mark.parametrize("width", [0, "-5%", "abc", "1000.1%", "inf%"])
def test_proxy_size_when_invalid_then_error(width: object) -> None:
    with pytest.raises(ValueError, match="size"):
        proxy.proxy_size((80, 40), width, 10)


def test_make_proxy_when_aspect_differs_then_letterboxed() -> None:
    result = proxy.make_proxy(Image.new("RGB", (80, 40), "white"), (20, 20))
    assert result.size == (20, 20)
    assert result.getpixel((10, 0)) == (0, 0, 0)
    assert result.getpixel((10, 10)) == (255, 255, 255)


def test_transfer_when_processed_brighter_then_original_brighter_at_full_size() -> None:
    original = Image.new("RGB", (80, 40), (100, 100, 100))
    small = proxy.make_proxy(original, (20, 20))
    processed = ImageChops.add(small, Image.new("RGB", small.size, (30, 0, 0)))
    result = proxy.apply_delta(original, proxy.delta_image(original, processed))
    assert result.size == (80, 40)
    assert result.getpixel((40, 20)) == (130, 100, 100)


def test_proxy_verbs_round_trip_with_refine(tmp_path: Path) -> None:
    Image.new("RGB", (40, 40), (10, 10, 10)).save(tmp_path / "a.png")
    [small] = proxy.proxy_split(tmp_path / "a.png", width="50%", height="50%")
    assert Image.open(small).size == (20, 20)
    Image.new("RGB", (20, 20), (210, 10, 10)).save(tmp_path / "done.png")
    delta, refined = proxy.proxy_delta(tmp_path / "a.png", tmp_path / "done.png", refine=True)
    merged = proxy.proxy_merge(tmp_path / "a.png", delta, refined=refined)
    assert Path(merged).name == "a_merged.png"
    assert Image.open(merged).getpixel((5, 5)) == (210, 10, 10), "refine recovers the clipped part"


def test_proxy_merge_when_command_then_used_to_upscale(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    Image.new("RGB", (8, 8), (10, 10, 10)).save(tmp_path / "a.png")
    Image.new("RGB", (4, 4), (127, 127, 127)).save(tmp_path / "d.png")

    def fake_run(cmd: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
        assert cmd[0] == "up" and cmd[1].endswith("in.png")
        Image.new("RGB", (8, 8), (137, 127, 127)).save(cmd[2])
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    merged = proxy.proxy_merge(tmp_path / "a.png", tmp_path / "d.png", command="up %i %o")
    assert Image.open(merged).getpixel((3, 3)) == (20, 10, 10)


def test_proxy_merge_when_command_lacks_placeholders_then_error(tmp_path: Path) -> None:
    Image.new("RGB", (8, 8)).save(tmp_path / "a.png")
    with pytest.raises(ValueError, match="%o"):
        proxy.proxy_merge(tmp_path / "a.png", tmp_path / "a.png", command="up %i")


def test_proxy_delta_when_processed_size_differs_then_no_output(tmp_path: Path) -> None:
    original, edited = tmp_path / "a.png", tmp_path / "edited.png"
    Image.new("RGB", (10, 10)).save(original)
    Image.new("RGB", (5, 4)).save(edited)
    with pytest.raises(ValueError, match="size"):
        proxy.proxy_delta(str(original), str(edited), width="50%", refine=True)
    assert set(tmp_path.iterdir()) == {original, edited}


def test_proxy_merge_when_refined_size_differs_then_no_output(tmp_path: Path) -> None:
    original, delta, refined = (tmp_path / name for name in ("a.png", "delta.png", "refined.png"))
    for path, side in ((original, 10), (delta, 5), (refined, 4)):
        Image.new("RGB", (side, side)).save(path)
    with pytest.raises(ValueError, match="size"):
        proxy.proxy_merge(str(original), str(delta), refined=str(refined))
    assert set(tmp_path.iterdir()) == {original, delta, refined}


def test_proxy_merge_when_metadata_present_then_preserve_original_profile_and_resolution(tmp_path: Path) -> None:
    original, delta = tmp_path / "source.png", tmp_path / "delta.png"
    Image.new("RGB", (4, 4), "red").save(original, dpi=(150, 150), icc_profile=b"profile")
    Image.new("RGB", (2, 2), (127, 127, 127)).save(delta)
    target = proxy.proxy_merge(str(original), str(delta))
    with Image.open(target) as result:
        assert result.info["icc_profile"] == b"profile"
        assert result.info["dpi"] == pytest.approx((150, 150), abs=0.1)
