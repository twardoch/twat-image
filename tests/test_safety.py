# this_file: tests/test_safety.py
"""CLI booleans through the shared launcher, and inputs that must survive --overwrite."""

import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from unittest.mock import Mock

import pytest
from PIL import Image

from twat_image import alpha, color, dpi, geometry, main, operations, proxy, psd, similarity
from twat_image.gray2alpha import gray2alpha


def _png(path: Path, tint: str = "red", size: tuple[int, int] = (8, 8)) -> Path:
    Image.new("RGB", size, tint).save(path)
    return path


def _cli(monkeypatch: pytest.MonkeyPatch, *args: object) -> None:
    monkeypatch.setattr(sys, "argv", ["twat-image", *map(str, args)])
    main()


@pytest.mark.parametrize("flag", ["--apply=false", "--apply=FALSE", "--apply=False", "--noapply"])
def test_dedup_when_apply_false_then_nothing_deleted(
    flag: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _png(tmp_path / "a.png")
    _png(tmp_path / "b.png")
    _cli(monkeypatch, "dedup", tmp_path, flag)
    assert len(list(tmp_path.iterdir())) == 2


@pytest.mark.parametrize("flag", ["--apply=true", "--apply=TrUe", "--apply"])
def test_dedup_when_apply_true_then_deleted(flag: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _png(tmp_path / "a.png")
    _png(tmp_path / "b.png")
    _cli(monkeypatch, "dedup", tmp_path, flag)
    assert len(list(tmp_path.iterdir())) == 1


@pytest.mark.parametrize("flag", ["--apply=no", "--apply=0", "--apply=off"])
def test_dedup_when_apply_is_not_boolean_then_error(flag: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _png(tmp_path / "a.png")
    _png(tmp_path / "b.png")
    with pytest.raises(SystemExit, match=r"^2$"):
        _cli(monkeypatch, "dedup", tmp_path, flag)
    assert len(list(tmp_path.iterdir())) == 2


def test_overwrite_false_then_existing_output_kept(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source, target = _png(tmp_path / "a.png"), _png(tmp_path / "b.png", "blue", (2, 2))
    with pytest.raises(SystemExit, match=r"^1$"):
        _cli(monkeypatch, "border", source, "--output", target, "--overwrite=false")
    with pytest.raises(SystemExit, match=r"^1$"):
        _cli(monkeypatch, "gray2alpha", source, target, "--overwrite=false")
    assert Image.open(target).size == (2, 2)


def test_dry_run_false_then_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for tool in ("pngquant", "optipng", "pngcrush"):
        binary = tmp_path / tool
        binary.touch(mode=0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setattr(subprocess, "run", Mock(side_effect=AssertionError("unexpected optimizer subprocess")))
    Image.new("RGB", (32, 32), "red").save(tmp_path / "a.png", compress_level=0)
    _cli(monkeypatch, "optimize", tmp_path / "a.png", "--dry_run=false")
    assert (tmp_path / "a-opt.png").exists()


ALIASES: dict[str, Callable[[Path, Path], None]] = {
    "same path": lambda source, alias: None,
    "symlink": lambda source, alias: alias.symlink_to(source),
    "hard link": os.link,
}


@pytest.mark.parametrize("kind", ALIASES)
def test_output_that_is_an_input_refused_even_with_overwrite(kind: str, tmp_path: Path) -> None:
    source = _png(tmp_path / "a.png")
    target = source if kind == "same path" else tmp_path / "alias.png"
    ALIASES[kind](source, target)
    before = source.read_bytes()
    calls = [
        lambda: geometry.border(source, output=target, overwrite=True),
        lambda: operations.convert(source, output=target, overwrite=True),
        lambda: operations.convert_image(source, target, overwrite=True),
        lambda: dpi.set_dpi(source, target, 300, overwrite=True),
        lambda: gray2alpha(source, target, overwrite=True),
    ]
    for call in calls:
        with pytest.raises(ValueError, match="is also an input"):
            call()
    assert source.read_bytes() == before


def test_secondary_inputs_are_protected_too(tmp_path: Path) -> None:
    a, b = _png(tmp_path / "a.png"), _png(tmp_path / "b.png", "blue")
    calls = [
        lambda: alpha.matte(str(a), str(b), output=b, overwrite=True),
        lambda: color.colormatch(a, reference=str(b), output=b, overwrite=True),
        lambda: proxy.proxy_delta(str(a), str(b), output=b, overwrite=True),
        lambda: proxy.proxy_merge(str(a), str(b), output=b, overwrite=True),
    ]
    before = b.read_bytes()
    for call in calls:
        with pytest.raises(ValueError, match="is also an input"):
            call()
    assert b.read_bytes() == before


@pytest.mark.parametrize("kind", ["symlink", "hard link"])
def test_proxy_delta_when_refined_aliases_delta_then_neither_written(kind: str, tmp_path: Path) -> None:
    original, edited = _png(tmp_path / "a.png", "black"), _png(tmp_path / "b.png", "#404040")
    delta, refined = _png(tmp_path / "d.png"), tmp_path / "d_refined.png"
    ALIASES[kind](delta, refined)
    before = delta.read_bytes()
    with pytest.raises(ValueError, match="same output"):
        proxy.proxy_delta(str(original), str(edited), output=delta, refine=True, overwrite=True)
    assert delta.read_bytes() == before and refined.samefile(delta)


def test_psd_build_when_output_is_a_layer_then_refused(tmp_path: Path) -> None:
    _png(tmp_path / "a.png")
    os.link(tmp_path / "a.png", tmp_path / "layer.psd")
    with pytest.raises(ValueError, match="is also an input"):
        psd.psd_build(str(tmp_path / "a.png"), output=tmp_path / "layer.psd", overwrite=True)


def test_dedup_when_hard_links_then_neither_name_deleted(tmp_path: Path) -> None:
    a = _png(tmp_path / "a.png")
    os.link(a, tmp_path / "b.png")
    report = similarity.dedup(tmp_path, apply=True)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["a.png", "b.png"]
    assert report == [f"kept {tmp_path / 'b.png'} (same file as a.png)"]


def test_dedup_when_case_alias_given_then_file_survives(tmp_path: Path) -> None:
    a = _png(tmp_path / "a.png")
    alias = tmp_path / "A.png"
    if not alias.exists():  # case-sensitive disk: make the second name ourselves
        os.link(a, alias)
    similarity.dedup(a, alias, apply=True)
    assert a.exists()


def test_rename_match_when_sources_are_hard_links_then_both_names_survive(tmp_path: Path) -> None:
    source, reference = tmp_path / "src", tmp_path / "ref"
    source.mkdir()
    reference.mkdir()
    _png(reference / "r.png")
    _png(source / "p.png")
    os.link(source / "p.png", source / "r.png")
    similarity.rename_match(source, reference, apply=True)
    assert sorted(p.name for p in source.iterdir()) == ["r.png", "r_1.png"]
