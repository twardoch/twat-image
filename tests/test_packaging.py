# this_file: tests/test_packaging.py
"""Entry points resolve, the CLI parses real arguments, and extras stay optional."""

import importlib
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from PIL import Image

from twat_image.__main__ import COMMANDS, cmd_convert

PROJECT = tomllib.loads(Path(__file__).parents[1].joinpath("pyproject.toml").read_text())["project"]
OPTIONAL = ("cv2", "wand", "skimage", "scipy", "oxipng", "psd_tools", "Vision", "AppKit", "Quartz", "twat_genai")
BLOCK = f"import sys\nfor name in {OPTIONAL!r}:\n    sys.modules[name] = None\n"


def test_scripts_match_commands_and_resolve() -> None:
    scripts = PROJECT["scripts"]
    assert set(scripts) == {"twat-image"} | {f"twat-image-{name}" for name in COMMANDS}
    for target in scripts.values():
        module, _, attribute = target.partition(":")
        assert callable(getattr(importlib.import_module(module), attribute)), target


def test_all_extra_covers_every_extra() -> None:
    extras = PROJECT["optional-dependencies"]
    wanted = set(extras) - {"all", "test", "dev", "docs"}
    assert extras["all"] == [f"twat-image[{','.join(sorted(wanted))}]"]


def test_image_generation_entry_points_and_extra() -> None:
    assert {"generate", "edit", "backends", "models", "query"} <= COMMANDS.keys()
    assert "genai" not in COMMANDS
    assert PROJECT["optional-dependencies"]["genai"] == ["twat-genai[all]>=3.0.1"]


def _python(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)


@pytest.mark.parametrize("args", [["--help"], ["crop", "--help"], ["psd-build", "--help"], ["rmbg", "--help"]])
def test_help_when_no_optional_packages_then_works(args: list[str]) -> None:
    done = _python(f"{BLOCK}sys.argv = ['twat-image', *{args!r}]\nfrom twat_image.__main__ import main\nmain()")
    assert done.returncode == 0, done.stderr


def _cli(folder: Path, *args: str, status: int = 0) -> str:
    done = subprocess.run(
        [sys.executable, "-m", "twat_image", *args], capture_output=True, text=True, check=False, cwd=folder
    )
    assert done.returncode == status, done.stderr
    return done.stdout


def test_cli_when_given_ratios_colors_and_tuples_then_verbs_convert(tmp_path: Path) -> None:
    Image.new("RGB", (40, 20), "white").save(tmp_path / "2024.png")
    _cli(tmp_path, "crop", "2024.png", "--ratio", "1:1", "--output", "square.png")
    _cli(tmp_path, "crop", "2024.png", "--box", "0,0,4,6", "--output", "box.png")
    _cli(tmp_path, "border", "square.png", "--color", "000000", "--output", "framed.png")
    _cli(tmp_path, "colsep", "box.png", "--mode", "sep", "--colors", "000000,112233", "--output", "plates")
    _cli(tmp_path, "scale", "2024.png", "--factor", "0.5", "--output", "half.png")
    _cli(tmp_path, "convert", "2024.png", "--fmt", "webp")
    _cli(tmp_path, "scanify", "box.png", "--rotation", "-1,1", "--seed", "1")
    _cli(tmp_path, "gray2alpha", "2024.png", "alpha.png", "--color", "000000")
    assert Image.open(tmp_path / "square.png").size == (20, 20)
    assert Image.open(tmp_path / "box.png").size == (4, 6)
    assert Image.open(tmp_path / "framed.png").getpixel((0, 0))[:3] == (0, 0, 0)
    assert sorted(p.name for p in (tmp_path / "plates").iterdir()) == ["box_sep_000000.png", "box_sep_112233.png"]
    assert Image.open(tmp_path / "half.png").size == (20, 10)
    assert Image.open(tmp_path / "2024-converted.webp").format == "WEBP"
    assert Image.open(tmp_path / "box-scan.jpg").format == "JPEG"
    assert Image.open(tmp_path / "alpha.png").mode == "RGBA"
    (tmp_path / "2024.png").rename(tmp_path / "2024_01")
    info = _cli(tmp_path, "info", "2024_01")
    assert "2024_01" in info and "40" in info


@pytest.mark.parametrize("flag", ["--help", "--bogus", "-f=png"])
def test_convert_script_when_help_or_invalid_option_then_no_write(
    flag: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target = tmp_path / "a.png", tmp_path / "b.png"
    Image.new("RGB", (4, 4), "red").save(source)
    monkeypatch.setattr(sys, "argv", ["twat-image-convert", str(source), "--output", str(target), flag])
    if flag == "--help":
        cmd_convert()
    else:
        with pytest.raises(SystemExit, match=r"^2$"):
            cmd_convert()
    assert not target.exists(), "command ran before argument checks"


def test_convert_when_output_exists_then_fails_and_keeps_it(tmp_path: Path) -> None:
    Image.new("RGB", (4, 4), "red").save(tmp_path / "a.png")
    Image.new("RGB", (2, 2), "blue").save(tmp_path / "b.png")
    _cli(tmp_path, "convert", "a.png", "--output", "b.png", status=1)
    assert Image.open(tmp_path / "b.png").size == (2, 2)
