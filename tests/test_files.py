# this_file: tests/test_files.py
from pathlib import Path

import pytest
from PIL import Image

from twat_image.files import coerce_color, expand_inputs, run_batch, save_image


def _png(path: Path, color: str = "red", size: tuple[int, int] = (4, 3)) -> Path:
    Image.new("RGB", size, color).save(path)
    return path


def test_expand_inputs_when_folder_then_sorted_images_only(tmp_path: Path) -> None:
    b, a = _png(tmp_path / "b.png"), _png(tmp_path / "a.png")
    (tmp_path / "note.txt").write_text("x")
    assert expand_inputs([tmp_path]) == [a, b]


def test_expand_inputs_when_missing_then_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        expand_inputs([tmp_path / "nope.png"])


def test_save_image_when_target_exists_then_refuses(tmp_path: Path) -> None:
    target = _png(tmp_path / "t.png", "blue")
    with pytest.raises(FileExistsError):
        save_image(Image.new("RGB", (1, 1)), target)
    assert Image.open(target).size == (4, 3)
    save_image(Image.new("RGB", (1, 1)), target, overwrite=True)
    assert Image.open(target).size == (1, 1)
    assert list(tmp_path.iterdir()) == [target], "no temporary files left behind"


def test_save_image_when_rgba_to_jpeg_then_flattened_on_white(tmp_path: Path) -> None:
    out = save_image(Image.new("RGBA", (8, 8), (0, 0, 0, 0)), tmp_path / "a.jpg")
    assert min(Image.open(out).getpixel((4, 4))) > 250


def test_run_batch_when_one_output_exists_then_nothing_written(tmp_path: Path) -> None:
    _png(tmp_path / "a.png")
    _png(tmp_path / "b.png")
    out = tmp_path / "out"
    out.mkdir()
    _png(out / "b.png")
    with pytest.raises(FileExistsError):
        run_batch((tmp_path,), out, "x", lambda im: im)
    assert not (out / "a.png").exists()


def test_run_batch_when_no_output_then_tagged_sibling(tmp_path: Path) -> None:
    src = _png(tmp_path / "a.png")
    assert run_batch((src,), None, "tag", lambda im: im) == [str(tmp_path / "a-tag.png")]


@pytest.mark.parametrize(
    ("value", "expected"),
    [("ff0000", (255, 0, 0, 255)), ("#00f", (0, 0, 255, 255)), (0, (0, 0, 0, 255)), ((1, 2, 3), (1, 2, 3, 255))],
)
def test_coerce_color_when_fire_types_then_rgba(value: object, expected: tuple[int, ...]) -> None:
    assert coerce_color(value) == expected
