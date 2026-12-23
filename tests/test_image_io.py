# this_file: tests/test_image_io.py
"""Regression tests for batch preflight, publication and file metadata."""

import os
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import tifffile
from PIL import Image, ImageOps

from twat_image import dpi, files, genai, geometry, operations, optimize, printing, scale, similarity
from twat_image.gray2alpha import gray2alpha
from twat_image.scanify import scanify


@pytest.fixture(params=[(files.save_image, Image.new("L", (1, 1))), (files.write_bytes, b"data")])
def write(request: pytest.FixtureRequest) -> Callable:
    writer, data = request.param
    return partial(writer, data)


@pytest.mark.skipif(os.name == "nt", reason="Windows has no umask-controlled owner-only mode")
def test_writers_when_private_then_keep_mode(tmp_path: Path, write: Callable) -> None:
    target = tmp_path / "out.png"
    previous = os.umask(0o077)
    try:
        for replace in (False, True):
            write(target, overwrite=replace)
            assert target.stat().st_mode & 0o777 == 0o600
    finally:
        os.umask(previous)


def test_writers_when_directory_alias_then_refuse(tmp_path: Path, write: Callable) -> None:
    target = tmp_path / "out.png"
    target.symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(IsADirectoryError):
        write(target, overwrite=True)
    assert target.is_symlink()


@pytest.mark.parametrize("late", [False, True])
def test_writers_when_occupied_then_preserve_entry(tmp_path: Path, write: Callable, *, late: bool) -> None:
    target = tmp_path / "out.png"
    if not late:
        target.symlink_to("missing")
    link = os.link

    def create_before_link(temp: Path, path: Path) -> None:
        path.write_bytes(b"bystander")
        link(temp, path)

    with patch.object(os, "link", create_before_link), pytest.raises(FileExistsError):
        write(target)
    assert list(tmp_path.iterdir()) == [target]
    assert target.read_bytes() == b"bystander" if late else target.is_symlink()


@pytest.mark.parametrize("ext", ["gif", "png", "webp", "tiff"])
def test_batch_when_late_multiframe_then_no_writes(tmp_path: Path, ext: str) -> None:
    source, multi = tmp_path / "a.png", tmp_path / f"z.{ext}"
    red = Image.new("RGB", (4, 2), "red")
    red.save(source)
    red.save(multi, save_all=True, append_images=[Image.new("RGB", red.size, "blue")], duration=100)
    output = tmp_path / "out"
    for operation in (
        lambda: geometry.crop(str(tmp_path), output=output),
        lambda: operations.convert(str(tmp_path), output=output, fmt="webp"),
        lambda: dpi.dpi(str(tmp_path), set=300, output=output),
        lambda: gray2alpha(tmp_path, output),
        lambda: similarity.dedup(str(tmp_path), apply=True),
        lambda: files.load_image(multi),
    ):
        with pytest.raises(ValueError, match=r"animated|multi-page"):
            operation()
        assert set(tmp_path.iterdir()) == {source, multi}


@pytest.mark.parametrize("ext", ["jpg", "png"])
def test_orientation_dpi_and_profile_when_reopened(tmp_path: Path, ext: str) -> None:
    path = tmp_path / f"input.{ext}"
    image = Image.new("RGB", (8, 4), "black")
    image.paste("white", (4, 0, 8, 4))
    exif = Image.Exif()
    exif[274], exif[282], exif[283], exif[296] = 6, 72, 144, 2
    image.save(path, exif=exif, dpi=(72, 144), icc_profile=b"profile")
    gray2alpha(path, tmp_path / "mask.png")
    with Image.open(tmp_path / "mask.png") as mask:
        assert mask.size == (4, 8)
        assert mask.getchannel("A").getpixel((0, 0)) == 255
        assert mask.getchannel("A").getpixel((0, 7)) == 0
    assert operations.read_image_metadata(path).height == 8
    for target in (*scale.scale(str(path), width=4), *geometry.outcrop(str(path), left=1)):
        with Image.open(target) as result:
            assert ImageOps.exif_transpose(result).size == result.size
            assert result.height == 8
            assert result.info["icc_profile"] == b"profile"
            assert result.info["dpi"] == pytest.approx((144, 72), abs=0.1)
    [copy] = dpi.dpi(str(path), set=300)
    with Image.open(copy) as result:
        assert result.info["dpi"] == pytest.approx((300, 300), abs=0.1)
        assert result.info["icc_profile"] == b"profile"
        assert [result.getexif()[key] for key in (282, 283, 296)] == [300, 300, 2]
        assert ImageOps.exif_transpose(result).size == (4, 8)


def test_recursive_when_nested_output_then_pruned_and_paths_preserved(tmp_path: Path) -> None:
    out = tmp_path / "out"
    for sub in ("one", "two", "out"):
        (tmp_path / sub).mkdir()
        Image.new("L", (4, 2), 50).save(tmp_path / sub / "a.png")
    for _ in range(2):
        paths = operations.convert(str(tmp_path), output=out, fmt="webp", recursive=True, overwrite=True)
        assert [Path(path).relative_to(out).as_posix() for path in paths] == ["one/a.webp", "two/a.webp"]
    assert not (out / "out").exists()


def test_convert_when_format_conflicts_then_no_write(tmp_path: Path) -> None:
    source = tmp_path / "in.png"
    Image.new("RGBA", (4, 2), (10, 20, 30, 42)).save(source)
    with pytest.raises(ValueError, match="format"):
        operations.convert(str(source), fmt="webp", output=tmp_path / "out.png")
    with pytest.raises(ValueError, match="PNG"):
        gray2alpha(source, tmp_path / "mask.jpg")
    assert list(tmp_path.iterdir()) == [source]
    [target] = operations.convert(str(source), fmt="webp", output=tmp_path / "out.webp")
    with Image.open(target) as image:
        assert image.format == "WEBP" and image.getchannel("A").getextrema() == (42, 42)


def test_scanify_when_explicit_output_then_respects_folder_and_format(tmp_path: Path) -> None:
    source = tmp_path / "a.png"
    Image.new("L", (4, 2), 50).save(source)
    [single] = scanify(str(source), output=tmp_path / "copy.png", seed=1)
    assert Image.open(single).format == "PNG"
    [mixed] = scanify(str(source), mix=1, output=tmp_path / "copies", seed=1)
    assert Path(mixed).parent == tmp_path / "copies" and Image.open(mixed).format == "JPEG"


def test_genai_when_unavailable_then_both_name_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "twat_genai", None)
    for call in (lambda: genai.generate_image("prompt"), lambda: genai.edit_image("image.png", "prompt")):
        with pytest.raises(RuntimeError, match=r"twat-image\[genai\]"):
            call()


def test_expand_inputs_when_output_is_file_or_ancestor_then_never_hides_input(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    source = folder / "a.png"
    Image.new("RGB", (4, 2)).save(source)
    for output in (source, tmp_path):
        assert files.expand_inputs([folder], output=output, recursive=True) == [source]


@pytest.mark.parametrize("recursive", [False, True])
def test_inplace_scan_skips_links_but_direct_file_link_works(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], *, recursive: bool
) -> None:
    tree = tmp_path / "tree"
    folder = tree / "sub" if recursive else tree
    folder.mkdir(parents=True)
    master, local = tmp_path / "master.png", folder / "local.png"
    for path in (master, local):
        Image.new("RGB", (10, 10)).save(path)
    before = master.read_bytes()
    link, directory = folder / "link.png", folder / "directory"
    link.symlink_to(master)
    directory.symlink_to(tmp_path, target_is_directory=True)
    with patch.object(optimize.shutil, "which", return_value=None):
        optimize.optimize(tree, recursive=recursive, inplace=True, max_width=1)
        assert master.read_bytes() == before and Image.open(local).width == 1
        err = capsys.readouterr().err
        assert all(any("skipped" in line and str(p) in line for line in err.splitlines()) for p in (link, directory))
        optimize.optimize(link, inplace=True, max_width=2)
    assert link.is_symlink() and Image.open(master).width == 2


@pytest.mark.parametrize("recursive", [False, True])
def test_expand_inputs_when_folder_argument_is_a_link_then_skip(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], *, recursive: bool
) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    Image.new("L", (1, 1)).save(folder / "image.png")
    link = tmp_path / "alias"
    link.symlink_to(folder, target_is_directory=True)
    with pytest.raises(ValueError, match="no input images"):
        files.expand_inputs([link], recursive=recursive, output=folder)
    assert "skipped" in capsys.readouterr().err


@pytest.mark.parametrize("inplace", [False, True])
def test_optimize_when_jpeg_outputs_share_a_file_then_no_writes(tmp_path: Path, *, inplace: bool) -> None:
    sources = [tmp_path / "a.png", tmp_path / "b.png"]
    for path in sources:
        Image.new("RGB", (4, 4)).save(path)
    first = tmp_path / ("a.jpg" if inplace else "a-opt.png")
    second = tmp_path / ("b.jpg" if inplace else "b-opt.jpg")
    first.write_bytes(b"existing")
    second.hardlink_to(first)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    with patch.object(optimize.shutil, "which", return_value=None), pytest.raises(ValueError, match="same output"):
        optimize.optimize(*sources, jpeg=True, inplace=inplace, overwrite=True, max_width=1)
    assert {p: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_writers_when_encoding_fails_then_clean_temp_and_keep_original(tmp_path: Path) -> None:
    target = tmp_path / "image.png"
    target.write_bytes(b"old")
    with patch.object(Image.Image, "save", side_effect=OSError), pytest.raises(OSError):
        files.save_image(Image.new("L", (1, 1)), target, overwrite=True)
    with patch.object(Path, "write_bytes", side_effect=OSError), pytest.raises(OSError):
        files.write_bytes(b"new", target, overwrite=True)
    assert list(tmp_path.iterdir()) == [target] and target.read_bytes() == b"old"


def test_expand_inputs_when_output_alias_then_prune_by_identity(tmp_path: Path) -> None:
    out, alias = tmp_path / "out", tmp_path / "OUT"
    out.mkdir()
    if not alias.exists():
        alias.symlink_to(out, target_is_directory=True)
    source = tmp_path / "in.png"
    Image.new("L", (1, 1)).save(source)
    Image.new("L", (1, 1)).save(out / "old.png")
    assert files.expand_inputs([tmp_path], recursive=True, output=alias) == [source]
    with pytest.raises(ValueError, match="recursive"):
        files.expand_inputs([out], recursive=True, output=alias)


@pytest.mark.parametrize(
    "writer", [operations.convert, geometry.quart, printing.colsep, scanify, optimize.optimize, gray2alpha]
)
def test_recursive_when_parent_escapes_then_no_writes(
    tmp_path: Path, writer: Callable, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(optimize.shutil, "which", lambda _: None)
    out, other = tmp_path / "out", tmp_path / "other"
    out.mkdir()
    other.mkdir()
    (out / "two").symlink_to(other, target_is_directory=True)
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
        Image.new("L", (2, 2)).save(tmp_path / folder / "a.png")
    options = {"output_path": out} if writer is gray2alpha else {"output": out}
    with pytest.raises(ValueError, match="outside"):
        writer(tmp_path, recursive=True, overwrite=True, **options, **({"mix": 1} if writer is scanify else {}))
    assert not (out / "one").exists() and not list(other.iterdir())


@pytest.mark.parametrize("suffix", ["png", "jpg"])
@pytest.mark.parametrize("named", [True, False])
def test_recursive_when_output_link_points_outside_then_nothing_written(
    tmp_path: Path, suffix: str, *, named: bool
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    src = tmp_path / "src"
    src.mkdir()
    Image.new("RGB", (4, 4)).save(src / "a.png")
    other = tmp_path / "unrelated"
    other.write_bytes(b"untouched")
    (out / f"a.{suffix}").symlink_to(other)
    with patch.object(optimize.shutil, "which", return_value=None), pytest.raises(ValueError, match="outside"):
        optimize.optimize(src, recursive=True, jpeg=True, output=out / "a.png" if named else out, overwrite=True)
    assert other.read_bytes() == b"untouched" and len(list(out.iterdir())) == 1


def test_batch_when_output_parent_is_file_then_nothing_written(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "two").write_bytes(b"bystander")
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
        Image.new("L", (2, 1)).save(tmp_path / folder / "a.png")
    with pytest.raises(NotADirectoryError):
        operations.convert(str(tmp_path), recursive=True, output=out, overwrite=True)
    assert not (out / "one").exists()


@pytest.mark.parametrize("ext", ["png", "jpg"])
def test_dpi_when_no_existing_exif_then_sets_resolution(tmp_path: Path, ext: str) -> None:
    source = tmp_path / f"source.{ext}"
    Image.new("L", (4, 4), 30).save(source)
    [result] = dpi.dpi(str(source), set=150)
    with Image.open(result) as image:
        assert [image.getexif().get(k) for k in (282, 283, 296)] == [150, 150, 2]


@pytest.mark.parametrize("ext", [".png", ".tif"])
def test_dedup_when_decoder_discards_low_bits_then_refuse(tmp_path: Path, ext: str) -> None:
    import cv2  # noqa: PLC0415

    for level in (256, 511):
        ok, data = cv2.imencode(ext, np.full((2, 2, 3), level, np.uint16))
        assert ok
        (tmp_path / f"{level}{ext}").write_bytes(data.tobytes())
    assert "16-bit" in similarity.dedup(tmp_path, apply=True)[0]
    assert len(list(tmp_path.iterdir())) == 2


@pytest.mark.parametrize("dtype", ["int16", "int32", "uint32", "float32", "planar", "extra"])
def test_unsupported_samples_when_converting_then_refuse_before_encoding(
    tmp_path: Path, dtype: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(optimize.shutil, "which", lambda _: None)
    path = tmp_path / "in.tif"
    if dtype == "extra":
        tifffile.imwrite(path, np.zeros((4, 4, 4), np.uint8), photometric="rgb", extrasamples="unspecified")
    elif dtype == "planar":
        tifffile.imwrite(path, np.zeros((3, 4, 4), np.uint16), photometric="rgb", planarconfig="separate")
    else:
        tifffile.imwrite(path, np.ones((2, 6), dtype))
    with pytest.raises(ValueError, match="samples"):
        optimize.optimize(path, convert=True, lossy=False)
    assert list(tmp_path.iterdir()) == [path]
    assert similarity.dedup(path, apply=True)
