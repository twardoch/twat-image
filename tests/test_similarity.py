# this_file: tests/test_similarity.py
import os
from contextlib import nullcontext
from pathlib import Path

import pytest
from PIL import Image, PngImagePlugin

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
        pixel = image.getpixel((0, 0))
        assert isinstance(pixel, tuple)
        return pixel[0]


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


def test_dedup_when_hash_collides_then_report_without_deleting(tmp_path: Path) -> None:
    Image.new("RGBA", (16, 16), "red").save(tmp_path / "keep.png", compress_level=0)
    Image.new("RGBA", (16, 16), "blue").save(tmp_path / "blue.png")
    Image.new("RGBA", (16, 8), "red").save(tmp_path / "wide.png")
    masked = Image.new("RGBA", (16, 16), "red")
    masked.putpixel((0, 0), (255, 0, 0, 0))
    masked.save(tmp_path / "mask.png")
    report = similarity.dedup(tmp_path, apply=True)
    assert len(report) == 3 and all("candidate" in line for line in report)
    assert len(list(tmp_path.iterdir())) == 4
    Image.new("RGBA", (16, 16), "blue").save(tmp_path / "copy.png")
    similarity.dedup(tmp_path, apply=True)
    assert not (tmp_path / "copy.png").exists() and len(list(tmp_path.iterdir())) == 4


def test_dedup_when_profiles_or_gamma_differ_then_keep_all(tmp_path: Path) -> None:
    for name, gamma, profile in (("a", 45000, b"a"), ("b", 100000, b"a"), ("c", 45000, b"b")):
        info = PngImagePlugin.PngInfo()
        info.add(b"gAMA", gamma.to_bytes(4))
        Image.new("L", (2, 2)).save(tmp_path / f"{name}.png", pnginfo=info, icc_profile=profile)
    assert len(similarity.dedup(tmp_path, apply=True)) == 2
    assert len(list(tmp_path.iterdir())) == 3


def test_dedup_when_clipped_gray_would_match_then_keep_both(tmp_path: Path) -> None:
    for level in (256, 32768):
        Image.new("I;16", (8, 8), level).save(tmp_path / f"{level}.png")
    similarity.dedup(tmp_path, apply=True)
    assert len(list(tmp_path.iterdir())) == 2


def test_image_fingerprint_when_16bit_then_retains_gradient() -> None:
    ramp = Image.new("I;16", (8, 8), 32768)
    ramp.paste(Image.new("I;16", (4, 8), 1024))
    assert similarity.image_fingerprint(ramp) == "0f" * 8


def test_dedup_when_larger_candidate_has_extra_detail_then_kept(tmp_path: Path) -> None:
    Image.new("RGBA", (16, 16), "red").save(tmp_path / "keep.png", compress_level=0)
    larger = Image.new("RGBA", (32, 32), "red")
    larger.putpixel((0, 0), (255, 0, 0, 0))
    larger.save(tmp_path / "larger.png")
    similarity.dedup(tmp_path, apply=True)
    assert len(list(tmp_path.iterdir())) == 2


def test_dedup_when_animation_then_no_changes(tmp_path: Path) -> None:
    for name in ("a.png", "b.png"):
        _solid(tmp_path / name, 5)
    for color in ("red", "blue"):
        Image.new("RGB", (4, 4), "black").save(
            tmp_path / f"{color}.gif", save_all=True, append_images=[Image.new("RGB", (4, 4), color)]
        )
    with pytest.raises(ValueError, match=r"animated|multi-frame|multi-page"):
        similarity.dedup(tmp_path, apply=True)
    assert len(list(tmp_path.iterdir())) == 4


def test_sort_when_recursive_then_mixed_formats_stay_in_their_folders(tmp_path: Path) -> None:
    sub = tmp_path / "sub"
    sub.mkdir()
    _solid(tmp_path / "bright.bmp", 230)
    _solid(sub / "dark.tiff", 0)
    assert len(similarity.sort(tmp_path)) == 1
    report = similarity.sort(tmp_path, recursive=True, apply=True)
    assert str(Path("sub") / "dark.tiff") in report[0]
    assert _level(sub / "1--dark-16x16.tiff") == 0
    assert _level(tmp_path / "2--bright-16x16.bmp") == 230


def test_rename_match_when_recursive_then_nested_references_unchanged(tmp_path: Path) -> None:
    ref = tmp_path / "reference"
    ref.mkdir()
    _solid(ref / "r.png", 50)
    _solid(ref / "s.png", 50)
    for sub in ("one", "two"):
        (tmp_path / sub).mkdir()
        _solid(tmp_path / sub / "a.png", 55)
    report = similarity.rename_match(tmp_path, ref, recursive=True, apply=True)
    assert len(report) == 2 and _level(ref / "s.png") == 50
    for sub in ("one", "two"):
        assert any(str(Path(sub) / "a.png") in line for line in report)
        assert _level(tmp_path / sub / "r.png") == 55
    target = _solid(ref / "z.png", 200)
    similarity.rename_match(tmp_path, target, recursive=True, apply=True)
    assert _level(target) == 200


def test_sort_when_editor_saves_then_both_survive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = _solid(tmp_path / ("x" * 210 + ".png"), 50)
    rename = os.rename

    def save(src: Path, dst: Path) -> None:
        rename(src, dst)
        if src == source:
            _solid(src, 200)

    monkeypatch.setattr(os, "rename", save)
    similarity.sort(tmp_path, apply=True)
    assert _level(source) == 200 and _level(next(tmp_path.glob("1--*.png"))) == 50


def test_sort_when_oriented_then_dimensions_and_hash_upright(tmp_path: Path) -> None:
    source = _split(tmp_path / "split.png", vertical=True, size=8)
    exif = Image.Exif()
    exif[274] = 6
    with Image.open(source) as image:
        rotated = image.resize((4, 8))
        rotated.save(source, exif=exif)
        rotated.transpose(Image.Transpose.ROTATE_270).save(tmp_path / "upright.png")
    assert similarity.find_duplicate_images([source, tmp_path / "upright.png"])
    assert all("8x4" in line for line in similarity.sort(tmp_path))


@pytest.mark.parametrize("fail_at", range(1, 7))
@pytest.mark.parametrize("failure", [OSError, KeyboardInterrupt])
def test_rename_when_cycle_interrupted_then_restores_originals(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, failure: type[BaseException], fail_at: int
) -> None:
    paths = [_solid(tmp_path / f"{n}.png", n) for n in range(3)]
    before = {path: path.read_bytes() for path in paths}
    rename = os.rename
    calls = 0

    def interrupt(src: Path, dst: Path) -> None:
        nonlocal calls
        calls += 1
        rename(src, dst)
        if calls == fail_at:
            raise failure

    monkeypatch.setattr(os, "rename", interrupt)
    with pytest.raises(failure):
        similarity._rename(list(zip(paths, [*paths[1:], paths[0]], strict=True)), apply=True)
    assert {path: path.read_bytes() for path in tmp_path.iterdir()} == before


def test_rename_when_dangling_symlink_then_skip(tmp_path: Path) -> None:
    source = _solid(tmp_path / "source.png", 50)
    target = tmp_path / "target.png"
    target.symlink_to(tmp_path / "missing")
    assert "skipped" in similarity._rename([(source, target)], apply=True)[0]
    assert target.is_symlink() and source.exists()


def test_rename_when_case_alias_of_bystander_hard_link_then_skip(tmp_path: Path) -> None:
    source = _solid(tmp_path / "source.png", 50)
    bystander = tmp_path / "target.png"
    os.link(source, bystander)
    target = tmp_path / "TARGET.png"
    if not target.exists():
        os.link(source, target)
    assert "skipped" in similarity._rename([(source, target)], apply=True)[0]
    assert bystander.samefile(source)


def test_sort_when_links_unsupported_then_renames(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _solid(tmp_path / "source.png", 50)
    monkeypatch.delattr(os, "link")
    similarity.sort(tmp_path, apply=True)
    assert _level(tmp_path / "1--source-16x16.png") == 50


def test_rename_when_placement_blocked_then_restore_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = _solid(tmp_path / "source.png", 50)
    target = tmp_path / "target.png"
    rename = os.rename

    def create_bystander(src: Path, dst: Path) -> None:
        rename(src, dst)
        if src == source:
            target.write_bytes(b"bystander")

    monkeypatch.setattr(os, "rename", create_bystander)
    with pytest.raises(FileExistsError):
        similarity._rename([(source, target)], apply=True)
    assert _level(source) == 50
    assert target.read_bytes() == b"bystander"


@pytest.mark.parametrize("restore", [False, True])
def test_rename_when_existence_check_is_stale_then_keep_new_arrival(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], restore: bool
) -> None:
    source = _solid(tmp_path / "source.png", 50)
    target = tmp_path / "target.png"
    arrival = source if restore else target
    rename, lexists = os.rename, os.path.lexists

    def race(src: Path, dst: Path) -> None:
        rename(src, dst)
        if src == source:
            arrival.write_bytes(b"new arrival")
            monkeypatch.setattr(os.path, "lexists", lambda path: path != arrival and lexists(path))
            if restore:
                raise KeyboardInterrupt

    monkeypatch.setattr(os, "rename", race)
    with pytest.raises(KeyboardInterrupt if restore else FileExistsError):
        similarity._rename([(source, target)], apply=True)
    assert arrival.read_bytes() == b"new arrival", "a stale check must not allow replacement"
    if restore:
        [staged] = tmp_path.glob(".twat-*/source.png")
        assert _level(staged) == 50 and str(staged) in capsys.readouterr().err
    else:
        assert _level(source) == 50


@pytest.mark.skipif(os.name == "nt", reason="Windows needs no reservation")
def test_rename_when_syscall_fails_then_remove_reservation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = _solid(tmp_path / "source.png", 50)
    target = tmp_path / "target.png"
    rename = os.rename

    def fail(src: Path, dst: Path) -> None:
        assert dst.read_bytes() == b"", "each move must own its destination before renaming"
        if dst == target:
            raise PermissionError(dst)
        rename(src, dst)

    monkeypatch.setattr(os, "rename", fail)
    with pytest.raises(PermissionError):
        similarity._rename([(source, target)], apply=True)
    assert list(tmp_path.iterdir()) == [source] and _level(source) == 50


def test_rename_when_restore_blocked_then_reports_recovery_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    first = _solid(tmp_path / "first.png", 10)
    last = _solid(tmp_path / ("x" * 251 + ".png"), 50)
    rename = os.rename
    staged: list[Path] = []

    def interrupt(src: Path, dst: Path) -> None:
        rename(src, dst)
        if src == last:
            staged.append(dst)
            last.write_bytes(b"bystander")
            raise KeyboardInterrupt

    monkeypatch.setattr(os, "rename", interrupt)
    with pytest.raises(KeyboardInterrupt):
        similarity._rename([(first, last), (last, first)], apply=True)
    error = capsys.readouterr().err
    assert str(last) in error and str(staged[0]) in error
    assert last.name in staged[0].name and _level(staged[0]) == 50
    assert last.read_bytes() == b"bystander" and _level(first) == 10


def test_rename_when_undo_interrupted_after_move_then_finish_restoring(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _solid(tmp_path / "source.png", 50)
    target = tmp_path / "target.png"
    rename = os.rename

    def interrupt(src: Path, dst: Path) -> None:
        rename(src, dst)
        if dst == target:
            raise OSError
        if src == target:
            raise KeyboardInterrupt

    monkeypatch.setattr(os, "rename", interrupt)
    with pytest.raises(OSError):
        similarity._rename([(source, target)], apply=True)
    assert list(tmp_path.iterdir()) == [source] and _level(source) == 50


def test_reserve_when_on_windows_then_leave_name_free_for_rename(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "new.png"
    with monkeypatch.context() as patch:
        patch.setattr(similarity.os, "name", "nt")
        with similarity._reserve(target):
            present = os.path.lexists(target)
    assert not present


def test_moves_when_windows_target_appears_then_restore_original_and_keep_newcomer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source, target = tmp_path / "a.png", tmp_path / "b.png"
    source.write_text("original")
    rename = os.rename

    def windows_rename(old: Path, new: Path) -> None:
        if new == target:
            target.write_text("newcomer")
        if os.path.lexists(new):
            raise FileExistsError(new)
        rename(old, new)

    monkeypatch.setattr(similarity, "_reserve", lambda _target: nullcontext())
    monkeypatch.setattr(similarity.os, "rename", windows_rename)
    with pytest.raises(FileExistsError):
        similarity._apply_moves({source: target})
    assert source.read_text() == "original" and target.read_text() == "newcomer"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.png", "b.png"]
