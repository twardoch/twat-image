"""Find duplicates, order by visual similarity and rename after matching references."""
# this_file: src/twat_image/similarity.py

from __future__ import annotations

import os
import uuid
from collections import defaultdict
from collections.abc import Sequence
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageOps

from twat_image.files import expand_inputs, load_image
from twat_image.pixels import to_8bit


def image_fingerprint(image: Image.Image, *, size: int = 8) -> str:
    """Compute a small average-hash fingerprint for duplicate grouping."""
    if image.mode.startswith("I;16"):
        image = to_8bit(image)
    gray = ImageOps.grayscale(image).resize((size, size), Image.Resampling.BILINEAR)
    values = list(gray.tobytes())
    avg = sum(values) / len(values)
    bits = "".join("1" if value >= avg else "0" for value in values)
    return f"{int(bits, 2):0{size * size // 4}x}"


def find_duplicate_images(paths: Sequence[str | Path]) -> dict[str, list[Path]]:
    """Group duplicate candidates by average hash."""
    groups: dict[str, list[Path]] = defaultdict(list)
    for path in paths:
        with load_image(path) as image:
            groups[image_fingerprint(image)].append(Path(path))
    return {fingerprint: items for fingerprint, items in groups.items() if len(items) > 1}


def _thumbnail(path: Path, size: int) -> np.ndarray:
    with load_image(path) as image:
        return np.asarray(
            to_8bit(image).convert("RGB").resize((size, size), Image.Resampling.LANCZOS), dtype=np.float32
        )


def similarity_order(paths: Sequence[Path], *, size: int = 128) -> list[Path]:
    """Greedy nearest-neighbour walk by pixel error, starting from the darkest image."""
    thumbs = np.stack([_thumbnail(path, size) for path in paths])
    order = [int(np.argmin((thumbs @ np.array([0.299, 0.587, 0.114], dtype=np.float32)).mean(axis=(1, 2))))]
    remaining = [i for i in range(len(paths)) if i != order[0]]
    while remaining:
        errors = [float(np.mean((thumbs[i] - thumbs[order[-1]]) ** 2)) for i in remaining]
        order.append(remaining.pop(int(np.argmin(errors))))
    return [paths[i] for i in order]


def _occupied(target: Path, moves: dict[Path, Path]) -> bool:
    """True when something that is not about to move away holds ``target``'s name."""
    if target in moves or not os.path.lexists(target):
        return False
    if target.name in os.listdir(target.parent):
        return True
    # A matching inode alone may be an unrelated hard link.
    return not any(
        p.parent == target.parent and p.name.casefold() == target.name.casefold() and p.samefile(target) for p in moves
    )


def _restore(source: Path, target: Path) -> None:
    """Undo a link even when interrupted before the source was unlinked."""
    if not os.path.lexists(source):
        os.link(target, source, follow_symlinks=False)
    if os.path.samestat(source.lstat(), target.lstat()):
        target.unlink()


def _apply_moves(moves: dict[Path, Path]) -> None:
    """Link without replacement, then unlink. Undo placements before restoring original names."""
    staged = {src: src.with_name(f".twat-{uuid.uuid4().hex}-{src.name}.tmp") for src in moves}
    placements = {staged[src]: dst for src, dst in moves.items()}
    with ExitStack() as rollback:
        for phase in (staged, placements):
            for source, target in phase.items():
                try:
                    os.link(source, target, follow_symlinks=False)
                    rollback.callback(_restore, source, target)
                except FileExistsError:
                    raise
                except BaseException:
                    # The link syscall can succeed just before Python delivers an interrupt.
                    if os.path.lexists(target) and os.path.samestat(source.lstat(), target.lstat()):
                        target.unlink()
                    raise
                source.unlink()
        rollback.pop_all()


def _rename(mapping: list[tuple[Path, Path]], *, apply: bool, recursive: bool = False) -> list[str]:
    """Rename a batch without ever overwriting; swaps and chains within the batch are fine."""
    moves = {source: target for source, target in mapping if source != target}
    skipped: list[tuple[Path, Path]] = []
    while True:
        blocked = [s for s, t in moves.items() if _occupied(t, moves)]
        if not blocked:
            break
        skipped += [(source, moves.pop(source)) for source in blocked]

    def label(path: Path) -> str:
        return str(path) if recursive else path.name

    verb = "renamed" if apply else "would rename"
    report = [f"{verb} {label(s)} -> {label(t)}" for s, t in moves.items()]
    report += [f"skipped {label(s)} -> {label(t)} (target exists)" for s, t in skipped]
    if apply:
        _apply_moves(moves)
    return report


def _equivalent(kept: Image.Image, candidate: Image.Image) -> bool:
    """Allow one level per channel, preserving sharp edges and including hidden RGB and alpha."""
    if kept.width * candidate.height != candidate.width * kept.height:
        return False
    if kept.info.get("icc_profile") != candidate.info.get("icc_profile"):
        return False
    # RGBA conversion can clip high-bit-depth samples or collapse different CMYK values.
    if any(im.mode.startswith(("I", "F", "CMYK")) for im in (kept, candidate)):
        return (
            kept.mode == candidate.mode
            and kept.size == candidate.size
            and kept.info.get("transparency") == candidate.info.get("transparency")
            and kept.tobytes() == candidate.tobytes()
        )
    left, right = kept.convert("RGBA"), candidate.convert("RGBA")
    delta = ImageChops.difference(left, right.resize(left.size, Image.Resampling.NEAREST))
    if np.asarray(delta).max() > 1:
        return False
    # A better-compressed file can have more pixels. Never discard detail hidden by downsampling.
    if right.width > left.width:
        delta = ImageChops.difference(left.resize(right.size, Image.Resampling.NEAREST), right)
        return bool(np.asarray(delta).max() <= 1)
    return True


def dedup(*inputs: str | Path, apply: bool = False, recursive: bool = False) -> list[str]:
    """Delete visual duplicates, keeping the largest file of each group. Dry run unless ``--apply``."""
    report = []
    for group in find_duplicate_images(expand_inputs(inputs, recursive=recursive)).values():
        keep, *extra = sorted(group, key=lambda path: path.stat().st_size, reverse=True)
        kept = load_image(keep)
        name = str(keep) if recursive else keep.name
        for path in extra:
            if os.path.samefile(path, keep):  # hard link, symlink or case alias: one file, not two
                report.append(f"kept {path} (same file as {name})")
                continue
            if not _equivalent(kept, load_image(path)):
                report.append(f"kept {path} (hash candidate only for {name})")
                continue
            if apply:
                path.unlink(missing_ok=True)
            report.append(f"{'deleted' if apply else 'would delete'} {path} (keeps {name})")
    return report


def sort(folder: str | Path, *, size: int = 128, apply: bool = False, recursive: bool = False) -> list[str]:
    """Rename images to ``N--name-WxH`` in order of visual similarity. Dry run unless ``--apply``."""
    ordered = similarity_order(expand_inputs([folder], recursive=recursive), size=size)
    digits = len(str(len(ordered)))
    mapping = []
    for number, path in enumerate(ordered, start=1):
        with load_image(path) as image:
            width, height = image.size
        mapping.append((path, path.with_name(f"{number:0{digits}d}--{path.stem}-{width}x{height}{path.suffix}")))
    return _rename(mapping, apply=apply, recursive=recursive)


def rename_match(
    folder: str | Path, reference: str | Path, *, size: int = 256, apply: bool = False, recursive: bool = False
) -> list[str]:
    """Rename images in ``folder`` after their closest match in ``reference``. Dry run unless ``--apply``."""
    sources = expand_inputs([folder], recursive=recursive, output=reference if recursive else None)
    references = expand_inputs([reference], recursive=recursive)
    wanted = [_thumbnail(path, size) for path in references]
    used: set[tuple[Path, str]] = set()
    mapping = []
    for source in sources:
        thumb = _thumbnail(source, size)
        stem = references[int(np.argmin([np.mean((thumb - other) ** 2) for other in wanted]))].stem
        name, count = f"{stem}{source.suffix}", 0
        while (source.parent, name.lower()) in used:
            count += 1
            name = f"{stem}_{count}{source.suffix}"
        used.add((source.parent, name.lower()))
        mapping.append((source, source.with_name(name)))
    return _rename(mapping, apply=apply, recursive=recursive)
