# this_file: tests/test_svg.py
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from twat_image import svg
from twat_image.__main__ import cmd_svg_mono

COLORS = [
    "black",
    "white",
    (127, 127, 127),
    (128, 128, 128),
    (0, 0, 0, 0),
    (0, 0, 0, 100),
    (0, 0, 0, 200),
    "yellow",
    (0, 200, 0),
]
INK = [True, False, True, False, False, False, True, False, False]


@pytest.fixture
def commands(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Replace resvg with a stub that renders one pixel per colour."""
    seen: list[list[str]] = []

    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        seen.append(command)
        image = Image.new("RGBA", (len(COLORS), 1))
        for x, color in enumerate(COLORS):
            image.paste(color, (x, 0, x + 1, 1))
        image.save(command[-1])
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(subprocess, "run", fake_run)
    return seen


def _svg(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("<svg/>")
    return path


def test_svg_mono_when_rendered_then_black_or_transparent_only(tmp_path: Path, commands: list[list[str]]) -> None:
    source = _svg(tmp_path / "logo.svg")
    [written] = svg.svg_mono(str(source), width=8)
    assert written == str(tmp_path / "logo-mono.png")
    assert commands[0][:-1] == ["/bin/resvg", "--width", "8", str(source.resolve())]
    with Image.open(written) as image:
        assert image.format == "PNG"
        pixels = image.convert("RGBA")
    assert [pixels.getpixel((x, 0))[3] == 255 for x in range(len(INK))] == INK
    assert all(pixels.getpixel((x, 0)) == (0, 0, 0, 255) for x in range(len(INK)) if INK[x])
    assert set(pixels.getchannel("A").tobytes()) == {0, 255}


@pytest.mark.parametrize(
    ("size", "expected"),
    [({"height": 5}, ["--height", "5"]), ({"width": 7, "height": 5}, ["--width", "7", "--height", "5"])],
)
def test_svg_mono_when_size_given_then_passed_to_resvg(
    tmp_path: Path, commands: list[list[str]], size: dict[str, int], expected: list[str]
) -> None:
    svg.svg_mono(str(_svg(tmp_path / "a.svg")), **size)
    assert commands[0][1:-2] == expected


@pytest.mark.parametrize("size", [{}, {"width": 0}, {"width": 5, "height": -1}])
def test_svg_mono_when_size_invalid_then_error(tmp_path: Path, commands: list[list[str]], size: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="width or height"):
        svg.svg_mono(str(_svg(tmp_path / "a.svg")), **size)
    assert not commands


def test_svg_mono_when_folder_then_relative_outputs_and_links_skipped(
    tmp_path: Path, commands: list[list[str]], capsys: pytest.CaptureFixture[str]
) -> None:
    source, out = tmp_path / "in", tmp_path / "out"
    _svg(source / "a.svg")
    _svg(source / "sub" / "b.SVG")
    (source / "notes.txt").write_text("x")
    (source / "link.svg").symlink_to(source / "a.svg")
    cmd_svg_mono(argv=[str(source), "--recursive", "--width=8", "--output", str(out)])
    result = capsys.readouterr()
    assert result.out.splitlines() == [str(out / "a.png"), str(out / "sub" / "b.png")]
    assert "skipped symbolic link" in result.err


@pytest.mark.parametrize("flags", [[], ["--overwrite=false"]])
def test_svg_mono_when_output_exists_then_refuses_before_rendering(
    tmp_path: Path, commands: list[list[str]], flags: list[str]
) -> None:
    source, target = _svg(tmp_path / "a.svg"), tmp_path / "a.png"
    target.write_bytes(b"keep")
    with pytest.raises((FileExistsError, SystemExit)):
        cmd_svg_mono(argv=[str(source), "--width=8", "--output", str(target), *flags])
    assert target.read_bytes() == b"keep" and not commands
    svg.svg_mono(str(source), width=8, output=target, overwrite=True)
    assert target.read_bytes() != b"keep"


def test_svg_mono_when_bad_paths_then_error(tmp_path: Path, commands: list[list[str]]) -> None:
    source = _svg(tmp_path / "a.svg")
    with pytest.raises(ValueError, match="PNG"):
        svg.svg_mono(str(source), width=8, output=tmp_path / "a.webp")
    with pytest.raises(FileNotFoundError, match="input not found"):
        svg.svg_mono(str(tmp_path / "missing.svg"), width=8)
    (tmp_path / "empty").mkdir()
    with pytest.raises(ValueError, match="no input"):
        svg.svg_mono(str(tmp_path / "empty"), width=8)
    assert not commands


def test_svg_mono_when_resvg_missing_then_names_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _: None)
    with pytest.raises(RuntimeError, match="resvg"):
        svg.svg_mono(str(_svg(tmp_path / "a.svg")), width=8)


def test_svg_mono_when_resvg_fails_then_reason_shown_and_nothing_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _svg(tmp_path / "a.svg")
    monkeypatch.setattr(shutil, "which", lambda name: name)
    monkeypatch.setattr(
        subprocess, "run", lambda command, **_: subprocess.CompletedProcess(command, 1, "", "Error: bad root node")
    )
    with pytest.raises(RuntimeError, match=r"a\.svg.*bad root node"):
        svg.svg_mono(str(source), width=8)
    assert list(tmp_path.iterdir()) == [source]


def test_svg_mono_when_resvg_warns_then_warning_shown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fake_run(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        Image.new("RGBA", (2, 2)).save(command[-1])
        return subprocess.CompletedProcess(command, 0, "", "Warning: failed to load 'gone.png'\n")

    monkeypatch.setattr(shutil, "which", lambda name: name)
    monkeypatch.setattr(subprocess, "run", fake_run)
    source = _svg(tmp_path / "a.svg")
    cmd_svg_mono(argv=[str(source), "--width=2"])
    result = capsys.readouterr()
    assert result.out.strip() == str(tmp_path / "a-mono.png")
    assert result.err.strip() == f"{source}: Warning: failed to load 'gone.png'"


def test_svg_mono_when_single_output_has_other_suffix_then_refused_unless_folder(
    tmp_path: Path, commands: list[list[str]]
) -> None:
    source, out = _svg(tmp_path / "in.svg"), tmp_path / "out.svg"
    with pytest.raises(ValueError, match="PNG"):
        svg.svg_mono(str(source), width=8, output=out)
    assert not out.exists() and not commands
    out.mkdir()
    assert svg.svg_mono(str(source), width=8, output=out) == [str(out / "in.png")]
