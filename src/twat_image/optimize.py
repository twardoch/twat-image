"""Shrink PNG files with whichever optimizers are installed (pngquant, optipng, pngcrush, oxipng)."""
# this_file: src/twat_image/optimize.py

from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
from importlib import import_module
from pathlib import Path
from types import ModuleType

from PIL import Image

from twat_image.files import check_free, expand_inputs, plan_outputs, write_bytes

BINARIES = ("pngquant", "optipng", "pngcrush")
OPTIPNG_LEVELS = {1: ["-o2"], 2: ["-o5"], 3: ["-o7", "-zm", "1-9"]}
TOOL_TIMEOUT = 600


def _oxipng() -> ModuleType | None:
    try:
        return import_module("oxipng")
    except ImportError:
        return None


def _run(command: list[str], result: Path) -> bool:
    try:
        done = subprocess.run(command, capture_output=True, timeout=TOOL_TIMEOUT, check=False)
    except subprocess.TimeoutExpired:
        return False
    return done.returncode == 0 and result.is_file() and result.stat().st_size > 0


def _candidates(source: Path, work: Path, *, lossy: bool, quality: str, level: int, strip: bool) -> dict[str, Path]:
    """Run each available tool; return the files they produced, keyed by tool chain."""
    tools = {name: shutil.which(name) for name in BINARIES}
    oxipng = _oxipng()
    if not (oxipng or any(tools.values())):
        msg = "no PNG optimizer found; install pngquant/optipng/pngcrush or pip install 'twat-image[optimize]'"
        raise RuntimeError(msg)
    found: dict[str, Path] = {}
    base, prefix = source, ""
    if lossy and tools["pngquant"]:
        quant = work / "quant.png"
        command = [tools["pngquant"], "--force", "--speed", "1", "--quality", quality, "--output", str(quant)]
        if _run([*command, *(["--strip"] if strip else []), "--", str(source)], quant):
            found["pngquant"] = base = quant
            prefix = "pngquant+"
    if tools["optipng"]:
        out = work / "optipng.png"
        command = [tools["optipng"], "-quiet", *OPTIPNG_LEVELS[level], *(["-strip", "all"] if strip else [])]
        if _run([*command, "-out", str(out), str(base)], out):
            found[f"{prefix}optipng"] = out
    if tools["pngcrush"]:
        out = work / "pngcrush.png"
        command = [tools["pngcrush"], "-q", "-reduce", *(["-brute"] if level == 3 else [])]
        if _run([*command, *(["-rem", "alla"] if strip else []), str(base), str(out)], out):
            found[f"{prefix}pngcrush"] = out
    if oxipng:
        out = work / "oxipng.png"
        out.write_bytes(oxipng.optimize_from_memory(base.read_bytes(), level=level * 2))
        found[f"{prefix}oxipng"] = out
    return found


def _jpeg_bytes(path: Path, quality: int) -> bytes | None:
    """JPEG version of an opaque PNG, or None when the image uses transparency."""
    with Image.open(path) as image:
        rgba = image.convert("RGBA")
    if rgba.getchannel("A").getextrema() != (255, 255):
        return None
    buffer = io.BytesIO()
    rgba.convert("RGB").save(buffer, format="JPEG", quality=quality, optimize=True, progressive=True)
    return buffer.getvalue()


def optimize(
    *inputs: str,
    lossy: bool = True,
    quality: str = "70-95",
    level: int = 2,
    strip: bool = True,
    max_width: int | None = None,
    jpeg: bool = False,
    jpeg_quality: int = 80,
    inplace: bool = False,
    dry_run: bool = False,
    output: str | Path | None = None,
    overwrite: bool = False,
) -> list[str]:
    """Shrink PNGs into ``<stem>-opt.png``, or over the originals with ``--inplace``.

    ``--lossy`` (default) lets pngquant reduce colours within ``--quality``; ``--jpeg``
    writes a JPEG instead when the image is opaque and that is smaller.
    """
    if level not in OPTIPNG_LEVELS:
        msg = "level must be 1, 2 or 3"
        raise ValueError(msg)
    if not re.fullmatch(r"\d{1,3}-\d{1,3}", str(quality)):
        msg = "quality must look like MIN-MAX, for example 70-95"
        raise ValueError(msg)
    sources = [p for p in expand_inputs(inputs, recursive=True) if p.suffix.lower() == ".png"]
    if not sources:
        msg = "no PNG files found"
        raise ValueError(msg)
    targets = sources if inplace else plan_outputs(sources, output, "opt", overwrite=overwrite)
    report = []
    for source, target in zip(sources, targets, strict=True):
        with Image.open(source) as image, tempfile.TemporaryDirectory() as folder:
            if getattr(image, "is_animated", False):
                report.append(f"{source}: skipped, animated PNG")
                continue
            work, start = Path(folder), source
            if max_width and image.width > max_width:
                start = work / "resized.png"
                size = (max_width, max(1, round(image.height * max_width / image.width)))
                image.convert("RGBA").resize(size, Image.Resampling.LANCZOS).save(start)
            found = _candidates(start, work, lossy=lossy, quality=quality, level=level, strip=strip)
            found["unchanged" if start == source else "resized"] = start
            tool, best = min(found.items(), key=lambda item: item[1].stat().st_size)
            data, destination = best.read_bytes(), target
            flat = _jpeg_bytes(start, jpeg_quality) if jpeg else None
            if flat and len(flat) < len(data):
                tool, data, destination = "jpeg", flat, target.with_suffix(".jpg")
        before = source.stat().st_size
        if not dry_run:
            if destination != source:
                check_free(destination, overwrite=overwrite)
            if destination != source or tool != "unchanged":
                write_bytes(data, destination, overwrite=overwrite or destination == source)
            if inplace and destination != source:
                source.unlink()
        report.append(f"{destination}: {before} -> {len(data)} bytes ({tool})")
    return report
