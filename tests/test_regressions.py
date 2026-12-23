# this_file: tests/test_regressions.py
"""Overlapping inputs, dotted file names, same-stem batches and EXIF orientation."""

from collections.abc import Callable
from pathlib import Path

import pytest
from PIL import Image

from twat_image import dpi, geometry, printing, similarity
from twat_image.files import expand_inputs
from twat_image.scanify import scanify

DOTTED = "Shot at 10.15.30"


def _png(path: Path, color: str = "red") -> Path:
    path.parent.mkdir(exist_ok=True)
    Image.new("RGB", (8, 8), color).save(path)
    return path


def test_expand_inputs_when_folder_and_member_then_listed_once(tmp_path: Path) -> None:
    a = _png(tmp_path / "a.png")
    assert expand_inputs([tmp_path, a, a]) == [a]


def test_dedup_apply_when_file_given_twice_then_kept(tmp_path: Path) -> None:
    a = _png(tmp_path / "a.png")
    assert similarity.dedup(tmp_path, a, apply=True) == []
    assert a.exists()


def test_dedup_apply_when_symlink_beside_target_then_target_kept(tmp_path: Path) -> None:
    a = _png(tmp_path / "a.png")
    (tmp_path / "0link.png").symlink_to(a)
    similarity.dedup(tmp_path, apply=True)
    assert a.exists() and not a.is_symlink()


def test_quart_colsep_scanify_when_stem_has_dots_then_full_stem_kept(tmp_path: Path) -> None:
    source = _png(tmp_path / f"{DOTTED}.png")
    assert [Path(p).name for p in geometry.quart(source)] == [f"{DOTTED}-{n}.png" for n in range(1, 5)]
    plates = printing.colsep(source, mode="rgb")
    assert [Path(p).name for p in plates] == [f"{DOTTED}_{c}.png" for c in ("red", "green", "blue")]
    assert [Path(p).name for p in scanify(source, mix=1, seed=1)] == [f"{DOTTED}-scan-001.jpg"]


# separations keep the source extension, so x.jpg and x.png only collide once alpha forces PNG
@pytest.mark.parametrize(("verb", "options"), [(geometry.quart, {}), (printing.colsep, {"alpha": True})])
def test_multi_output_verbs_when_same_stem_then_nothing_written(
    verb: Callable[..., list[str]], options: dict[str, bool], tmp_path: Path
) -> None:
    _png(tmp_path / "in" / "x.png")
    Image.new("RGB", (8, 8)).save(tmp_path / "in" / "x.jpg")
    with pytest.raises(ValueError, match="same output name"):
        verb(tmp_path / "in", output=tmp_path / "out", overwrite=True, **options)
    assert not (tmp_path / "out").exists()


def test_scanify_mix_when_sources_in_two_folders_then_each_beside_its_source(tmp_path: Path) -> None:
    first, second = _png(tmp_path / "one" / "a.png"), _png(tmp_path / "two" / "b.png")
    written = scanify(first, second, mix=1, seed=1)
    assert [Path(p).parent for p in written] == [first.parent, second.parent]


def test_dpi_set_when_orientation_tag_then_tag_survives(tmp_path: Path) -> None:
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGB", (8, 4)).save(tmp_path / "p.jpg", exif=exif)
    [written] = dpi.dpi(tmp_path / "p.jpg", set=300)
    with Image.open(written) as result:
        assert result.getexif().get(274) == 6
        assert result.info["dpi"] == pytest.approx((300, 300), abs=0.1)
