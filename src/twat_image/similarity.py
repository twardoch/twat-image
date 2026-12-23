"""Find duplicates, order by visual similarity and rename after matching references."""
# this_file: src/twat_image/similarity.py

from __future__ import annotations

import os
import uuid
from collections import defaultdict
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from twat_image.files import expand_inputs


def image_fingerprint(image: Image.Image, *, size: int = 8) -> str:
    """Compute a small average-hash fingerprint for duplicate grouping."""
    gray = ImageOps.grayscale(image).resize((size, size), Image.Resampling.BILINEAR)
    values = list(gray.tobytes())
    avg = sum(values) / len(values)
    bits = "".join("1" if value >= avg else "0" for value in values)
    return f"{int(bits, 2):0{size * size // 4}x}"


def find_duplicate_images(paths: list[str | Path]) -> dict[str, list[Path]]:
    """Group visually identical or near-identical images by average hash."""
    groups: dict[str, list[Path]] = defaultdict(list)
    for path in paths:
        with Image.open(path) as image:
            groups[image_fingerprint(image)].append(Path(path))
    return {fingerprint: items for fingerprint, items in groups.items() if len(items) > 1}


def _thumbnail(path: Path, size: int) -> np.ndarray:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB").resize((size, size), Image.Resampling.LANCZOS), dtype=np.float32)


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
    if not target.exists():
        return False
    if target.name in os.listdir(target.parent):
        return target not in moves
    # a case-only alias on a case-insensitive disk: free if it is one of the files being moved
    return not any(os.path.samefile(target, source) for source in moves)


def _rename(mapping: list[tuple[Path, Path]], *, apply: bool) -> list[str]:
    """Rename a batch without ever overwriting; swaps and chains within the batch are fine."""
    moves = {source: target for source, target in mapping if source != target}
    skipped: list[tuple[Path, Path]] = []
    while True:
        blocked = [s for s, t in moves.items() if _occupied(t, moves)]
        if not blocked:
            break
        skipped += [(source, moves.pop(source)) for source in blocked]
    if apply:
        staged = []
        for source, target in moves.items():
            holding = source.with_name(f".twat-{uuid.uuid4().hex}{source.suffix}")
            source.rename(holding)
            staged.append((holding, target))
        for holding, target in staged:
            holding.rename(target)
    verb = "renamed" if apply else "would rename"
    report = [f"{verb} {s.name} -> {t.name}" for s, t in moves.items()]
    return report + [f"skipped {s.name} -> {t.name} (target exists)" for s, t in skipped]


def dedup(*inputs: str, apply: bool = False) -> list[str]:
    """Delete visual duplicates, keeping the largest file of each group. Dry run unless ``--apply``."""
    report = []
    for group in find_duplicate_images(list(expand_inputs(inputs))).values():
        keep, *extra = sorted(group, key=lambda path: path.stat().st_size, reverse=True)
        for path in extra:
            if os.path.samefile(path, keep):  # hard link, symlink or case alias: one file, not two
                report.append(f"kept {path} (same file as {keep.name})")
                continue
            if apply:
                path.unlink(missing_ok=True)
            report.append(f"{'deleted' if apply else 'would delete'} {path} (keeps {keep.name})")
    return report


def sort(folder: str, *, size: int = 128, apply: bool = False) -> list[str]:
    """Rename images to ``N--name-WxH`` in order of visual similarity. Dry run unless ``--apply``."""
    ordered = similarity_order(expand_inputs([folder]), size=size)
    digits = len(str(len(ordered)))
    mapping = []
    for number, path in enumerate(ordered, start=1):
        with Image.open(path) as image:
            width, height = image.size
        mapping.append((path, path.with_name(f"{number:0{digits}d}--{path.stem}-{width}x{height}{path.suffix}")))
    return _rename(mapping, apply=apply)


def rename_match(folder: str, reference: str, *, size: int = 256, apply: bool = False) -> list[str]:
    """Rename images in ``folder`` after their closest match in ``reference``. Dry run unless ``--apply``."""
    sources, references = expand_inputs([folder]), expand_inputs([reference])
    wanted = [_thumbnail(path, size) for path in references]
    used: set[str] = set()
    mapping = []
    for source in sources:
        thumb = _thumbnail(source, size)
        stem = references[int(np.argmin([np.mean((thumb - other) ** 2) for other in wanted]))].stem
        name, count = f"{stem}{source.suffix}", 0
        while name.lower() in used:
            count += 1
            name = f"{stem}_{count}{source.suffix}"
        used.add(name.lower())
        mapping.append((source, source.with_name(name)))
    return _rename(mapping, apply=apply)
