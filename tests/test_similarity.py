# this_file: tests/test_similarity.py
from pathlib import Path

from PIL import Image

from twat_image import similarity


def _solid(path: Path, level: int, size: tuple[int, int] = (16, 16)) -> Path:
    Image.new("RGB", size, (level,) * 3).save(path)
    return path


def _split(path: Path, *, vertical: bool, size: int) -> Path:
    image = Image.new("L", (size, size), 0)
    half = (size // 2, size) if vertical else (size, size // 2)
    image.paste(255, (0, 0, *half))
    image.save(path)
    return path


def test_dedup_when_dry_run_then_keeps_everything(tmp_path: Path) -> None:
    _split(tmp_path / "big.png", vertical=True, size=64)
    _split(tmp_path / "small.png", vertical=True, size=16)
    _split(tmp_path / "other.png", vertical=False, size=16)
    report = similarity.dedup(tmp_path)
    assert report == [f"would delete {tmp_path / 'small.png'} (keeps big.png)"]
    assert len(list(tmp_path.iterdir())) == 3


def test_dedup_when_apply_then_only_smaller_duplicate_deleted(tmp_path: Path) -> None:
    _split(tmp_path / "big.png", vertical=True, size=64)
    _split(tmp_path / "small.png", vertical=True, size=16)
    _split(tmp_path / "other.png", vertical=False, size=16)
    similarity.dedup(tmp_path, apply=True)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["big.png", "other.png"]


def test_similarity_order_starts_darkest_and_walks_neighbours(tmp_path: Path) -> None:
    paths = [_solid(tmp_path / f"{n}.png", v) for n, v in [("a", 200), ("b", 10), ("c", 90), ("d", 255)]]
    assert [p.stem for p in similarity.similarity_order(paths)] == ["b", "c", "a", "d"]


def test_sort_when_dry_run_then_no_change(tmp_path: Path) -> None:
    _solid(tmp_path / "a.png", 200, (4, 2))
    _solid(tmp_path / "b.png", 10, (4, 2))
    report = similarity.sort(tmp_path)
    assert report == ["would rename b.png -> 1--b-4x2.png", "would rename a.png -> 2--a-4x2.png"]
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.png", "b.png"]


def test_sort_when_apply_then_renamed(tmp_path: Path) -> None:
    _solid(tmp_path / "a.png", 200)
    _solid(tmp_path / "b.png", 10)
    similarity.sort(tmp_path, apply=True)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["1--b-16x16.png", "2--a-16x16.png"]


def _level(path: Path) -> int:
    with Image.open(path) as image:
        return image.getpixel((0, 0))[0]


def test_rename_match_when_names_swapped_then_both_move_safely(tmp_path: Path) -> None:
    source, reference = tmp_path / "src", tmp_path / "ref"
    source.mkdir()
    reference.mkdir()
    _solid(reference / "x.png", 0)
    _solid(reference / "y.png", 255)
    _solid(source / "x.png", 250)
    _solid(source / "y.png", 5)
    assert len(similarity.rename_match(source, reference)) == 2
    assert _level(source / "x.png") == 250, "dry run by default"
    similarity.rename_match(source, reference, apply=True)
    assert _level(source / "x.png") == 5
    assert _level(source / "y.png") == 250


def test_rename_match_when_two_match_one_reference_then_suffixed(tmp_path: Path) -> None:
    source, reference = tmp_path / "src", tmp_path / "ref"
    source.mkdir()
    reference.mkdir()
    _solid(reference / "r.png", 0)
    _solid(source / "p.png", 1)
    _solid(source / "q.png", 2)
    similarity.rename_match(source, reference, apply=True)
    assert sorted(p.name for p in source.iterdir()) == ["r.png", "r_1.png"]


def test_rename_match_when_target_taken_by_bystander_then_skipped(tmp_path: Path) -> None:
    source, reference = tmp_path / "src", tmp_path / "ref"
    source.mkdir()
    reference.mkdir()
    _solid(reference / "r.png", 0)
    _solid(source / "p.png", 1)
    (source / "r.png").mkdir()
    report = similarity.rename_match(source, reference, apply=True)
    assert report == ["skipped p.png -> r.png (target exists)"]
    assert (source / "p.png").is_file()


def test_find_duplicate_images_groups_identical(tmp_path: Path) -> None:
    a = _split(tmp_path / "a.png", vertical=True, size=16)
    b = _split(tmp_path / "b.png", vertical=True, size=16)
    c = _split(tmp_path / "c.png", vertical=False, size=16)
    assert list(similarity.find_duplicate_images([a, b, c]).values()) == [[a, b]]
