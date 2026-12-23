# this_file: tests/test_psd.py
import errno
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PIL import Image
from psd_tools import PSDImage

from twat_image import psd
from twat_image.__main__ import cmd_psd_layers, main


def _png(path: Path, size: tuple[int, int], color: str) -> Path:
    Image.new("RGBA", size, color).save(path)
    return path


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("a.png", ("a.png", 100.0, 0, 0)),
        ("a.png,50,3,-4", ("a.png", 50.0, 3, -4)),
        (("a.png", 255, 1), ("a.png", 100.0, 1, 0)),
        ("a.png;20", ("a.png", 20.0, 0, 0)),
    ],
)
def test_parse_layer_when_spec_then_fields(value: object, expected: tuple) -> None:
    assert psd.parse_layer(value) == expected


def test_parse_layer_when_opacity_not_number_then_error() -> None:
    with pytest.raises(ValueError, match="layer"):
        psd.parse_layer("a.png,half")


@pytest.mark.parametrize(
    ("size", "expected"),
    [
        ("first", (4, 2)),
        ("min", (3, 2)),
        ("max", (4, 6)),
        ("10x5", (10, 5)),
        ("2000;1500", (2000, 1500)),
        ((7, 8), (7, 8)),
    ],
)
def test_canvas_size_when_option_then_dimensions(size: object, expected: tuple[int, int]) -> None:
    assert psd.canvas_size([(4, 2), (3, 6)], size) == expected


def test_psd_build_then_layers_in_order_with_offsets(tmp_path: Path) -> None:
    base = _png(tmp_path / "base.png", (8, 6), "red")
    dot = _png(tmp_path / "dot.png", (2, 2), "blue")
    written = psd.psd_build(str(base), f"{dot},50", center=True, output=tmp_path / "out.psd")
    result = PSDImage.open(written)
    assert result.size == (8, 6)
    assert [(layer.name, layer.left, layer.top, layer.opacity) for layer in result] == [
        ("base", 0, 0, 255),
        ("dot", 3, 2, 127),
    ]
    assert result[1].topil().getpixel((0, 0)) == (0, 0, 255, 255)


def test_psd_layers_when_filtered_then_matching_names(tmp_path: Path) -> None:
    psd.psd_build(
        str(_png(tmp_path / "sky.png", (2, 2), "red")),
        str(_png(tmp_path / "Tree.png", (2, 2), "red")),
        output=tmp_path / "s.psd",
    )
    assert psd.psd_layers(tmp_path, contains="tree") == [f"{tmp_path / 's.psd'}: Tree"]
    assert len(psd.psd_layers(tmp_path)) == 2


def test_psd_build_when_output_exists_then_refuses(tmp_path: Path) -> None:
    base = str(_png(tmp_path / "a.png", (2, 2), "red"))
    psd.psd_build(base, output=tmp_path / "a.psd")
    with pytest.raises(FileExistsError):
        psd.psd_build(base, output=tmp_path / "a.psd")


def test_psd_layers_when_scanning_then_skip_links(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    base = _png(tmp_path / "base.png", (2, 2), "red")
    source, link = tmp_path / "a.psd", tmp_path / "alias.psd"
    psd.psd_build(str(base), output=source)
    link.symlink_to(source)
    assert psd.psd_layers(str(tmp_path), recursive=True) == [f"{source}: base"]
    assert "skipped" in capsys.readouterr().err
    assert psd.psd_layers(str(link)) == [f"{link}: base"]


@pytest.mark.parametrize("direct", [True, False])
def test_psd_layers_when_folder_unreadable_then_report_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], direct: bool
) -> None:
    blocked = tmp_path / "blocked"
    blocked.mkdir()
    base = _png(tmp_path / "base.png", (2, 2), "red")
    source = psd.psd_build(str(base), output=tmp_path / "visible.psd")
    scandir = os.scandir

    def deny(path: str | Path) -> Iterator[os.DirEntry[str]]:
        if path in (blocked, str(blocked)):
            raise PermissionError(errno.EACCES, "Permission denied", str(blocked))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", deny)
    if direct:
        with pytest.raises(PermissionError, match="blocked"):
            psd.psd_layers(str(blocked))
        return
    monkeypatch.setattr(sys, "argv", ["twat-image", "psd-layers", str(tmp_path), "--recursive"])
    with pytest.raises(SystemExit, match=r"^1$"):
        main()
    result = capsys.readouterr()
    # OSError quotes the path with repr(), which doubles Windows backslashes.
    assert repr(str(blocked)) in result.err and "warning" in result.err.lower()
    assert result.out.strip() == f"{source}: base", "readable files should still be listed"
    cmd_psd_layers(argv=[str(tmp_path)])
    assert capsys.readouterr().out.strip() == f"{source}: base", "the next invocation should succeed"


@pytest.fixture
def mixed_folder(tmp_path: Path) -> Path:
    """A PSD, a PSD saved under a JPEG name, a real JPEG and a link."""
    folder = tmp_path / "mixed"
    folder.mkdir()
    base = _png(tmp_path / "base.png", (2, 2), "red")
    psd.psd_build(str(base), output=folder / "a.psd")
    (folder / "b.JPG").write_bytes((folder / "a.psd").read_bytes())
    Image.new("RGB", (2, 2)).save(folder / "photo.jpg")
    (folder / "link.jpeg").symlink_to(folder / "b.JPG")
    return folder


@pytest.mark.parametrize("flag", ["--jpegs", "--jpegs=true"])
def test_psd_layers_when_jpegs_then_layered_files_under_jpeg_names_listed(
    mixed_folder: Path, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    cmd_psd_layers(argv=[str(mixed_folder), flag])
    result = capsys.readouterr()
    assert result.out.splitlines() == [f"{mixed_folder / name}: base" for name in ("a.psd", "b.JPG")]
    assert f"no layers in JPEG file: {mixed_folder / 'photo.jpg'}" in result.err
    assert f"skipped symbolic link: {mixed_folder / 'link.jpeg'}" in result.err


@pytest.mark.parametrize("flags", [[], ["--jpegs=false"]])
def test_psd_layers_when_no_jpegs_then_only_psd_names(
    mixed_folder: Path, capsys: pytest.CaptureFixture[str], flags: list[str]
) -> None:
    cmd_psd_layers(argv=[str(mixed_folder), *flags])
    assert capsys.readouterr().out.splitlines() == [f"{mixed_folder / 'a.psd'}: base"]


def test_psd_when_extra_missing_then_names_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "psd_tools", None)
    with pytest.raises(ImportError, match=r"twat-image\[psd\]"):
        psd.psd_build(str(_png(tmp_path / "a.png", (2, 2), "red")))


def test_psd_layers_when_files_bad_then_reported_and_rest_listed(
    mixed_folder: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    good, junk, cut = (mixed_folder / name for name in ("a.psd", "0-junk.psd", "cut.jpg"))
    junk.write_bytes(b"junk")
    cut.write_bytes(good.read_bytes()[:40])
    locked = mixed_folder / "locked.jpg"
    locked.write_bytes(good.read_bytes())
    path_open = Path.open

    def deny(path: Path, *args: object, **kwargs: object) -> object:
        if path == locked:
            raise PermissionError(errno.EACCES, "Permission denied", str(path))
        return path_open(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", deny)
    with pytest.raises(SystemExit, match=r"^1$"):
        cmd_psd_layers(argv=[str(mixed_folder), "--jpegs"])
    result = capsys.readouterr()
    assert result.out.splitlines() == [f"{mixed_folder / name}: base" for name in ("a.psd", "b.JPG")]
    for bad in (junk, cut, locked):
        assert f"cannot read layers: {bad}" in result.err


def test_psd_layers_when_real_jpeg_named_then_same_note_as_in_folder(
    mixed_folder: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    photo, layered = mixed_folder / "photo.jpg", mixed_folder / "b.JPG"
    cmd_psd_layers(argv=[str(photo), str(layered), "--jpegs"])
    result = capsys.readouterr()
    assert result.out.strip() == f"{layered}: base"
    assert result.err.strip() == f"no layers in JPEG file: {photo}"


def test_psd_layers_when_only_file_is_missing_or_damaged_then_raise(tmp_path: Path) -> None:
    damaged = tmp_path / "bad.psd"
    damaged.write_bytes(b"8BPS junk")
    for path in (damaged, tmp_path / "gone.psd"):
        with pytest.raises(Exception, match=r".+"):
            psd.psd_layers(str(path))
