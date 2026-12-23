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

import numpy as np
from PIL import Image, ImageChops
from twat.common.files import check_output

from twat_image.files import check_outputs, expand_inputs, load_image, plan_outputs, write_bytes
from twat_image.scale import scale_image

BINARIES = ("pngquant", "optipng", "pngcrush")
OPTIPNG_LEVELS = {1: ["-o2"], 2: ["-o5"], 3: ["-o7", "-zm", "1-9"]}
TOOL_TIMEOUT = 600
CONVERT_WIDTH = 1024
MAX_MEAN_RGB_ERROR = 32
PNG_END = bytes.fromhex("00000000 49454e44 ae426082")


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


def _acceptable_loss(rgba: Image.Image, candidate: Image.Image) -> bool:
    """Allow one level of alpha error per pixel and bounded mean absolute RGB error."""
    delta = np.asarray(ImageChops.difference(rgba, candidate.convert("RGBA")))
    return bool(delta[..., 3].max() <= 1 and delta[..., :3].mean() <= MAX_MEAN_RGB_ERROR)


def _valid_png(path: Path, expected: Image.Image, *, lossy: bool) -> bool:
    """Check PNG integrity and decoded samples before using a tool's output."""
    try:
        with path.open("rb") as stream:
            # Pillow's verify stops at IEND before checking its final checksum.
            stream.seek(-len(PNG_END), io.SEEK_END)
            if stream.read() != PNG_END:
                return False
            with Image.open(stream, formats=["PNG"]) as candidate:
                candidate.verify()
        image = load_image(path)
    except (OSError, ValueError, SyntaxError, EOFError):
        return False
    if image.size != expected.size:
        return False
    if "I;16" in (image.mode, expected.mode):
        return (
            image.mode == expected.mode
            and image.info.get("transparency") == expected.info.get("transparency")
            and image.tobytes() == expected.tobytes()
        )
    rgba = expected.convert("RGBA")
    return _acceptable_loss(rgba, image) if lossy else image.convert("RGBA").tobytes() == rgba.tobytes()


def _candidates(
    source: Path, work: Path, expected: Image.Image, *, lossy: bool, quality: str, level: int, strip: bool
) -> dict[str, Path]:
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
        if _run([*command, *(["--strip"] if strip else []), "--", str(source)], quant) and _valid_png(
            quant, expected, lossy=True
        ):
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


def _jpeg_bytes(image: Image.Image, quality: int, *, strip: bool) -> bytes | None:
    """Encode and check a JPEG alternative only for opaque eight-bit images."""
    if image.mode.startswith("I"):
        return None
    rgba = image.convert("RGBA")
    if rgba.getchannel("A").getextrema() != (255, 255):
        return None
    buffer = io.BytesIO()
    metadata = {} if strip else {key: image.info[key] for key in ("dpi", "icc_profile") if key in image.info}
    rgba.convert("RGB").save(
        buffer, format="JPEG", quality=quality, subsampling=0, optimize=True, progressive=True, **metadata
    )
    with Image.open(buffer, formats=["JPEG"]) as result:
        if result.size != image.size or not _acceptable_loss(rgba, result):
            return None
    return buffer.getvalue()


def _prepare(source: Path, work: Path, max_width: int | None) -> tuple[Path, Image.Image, str]:
    """Apply requested conversion and resizing once, before comparing candidates."""
    image = load_image(source)
    convert = image.format != "PNG" or source.suffix.lower() != ".png"
    width = max_width if max_width is not None else CONVERT_WIDTH if convert else None
    resize = width is not None and image.width > width
    if not convert and not resize:
        return source, image, "unchanged"
    if resize:
        image = scale_image(image, width=width)
    start = work / "start.png"
    image.save(start, dpi=image.info.get("dpi"), icc_profile=image.info.get("icc_profile"))
    return start, image, "converted" if convert else "resized"


def optimize(
    *inputs: str | Path,
    lossy: bool = True,
    quality: str = "70-95",
    level: int = 2,
    strip: bool = True,
    max_width: int | None = None,
    jpeg: bool = False,
    jpeg_quality: int = 80,
    convert: bool = False,
    recursive: bool = False,
    inplace: bool = False,
    dry_run: bool = False,
    output: str | Path | None = None,
    overwrite: bool = False,
) -> list[str]:
    """Shrink PNGs into ``<stem>-opt.png``, or over the originals with ``--inplace``.

    ``--lossy`` (default) lets pngquant reduce colours within ``--quality``; ``--jpeg``
    writes a JPEG instead when the image is opaque and that is smaller. Use
    ``--convert`` to include non-PNGs as PNG copies (default maximum width 1024).
    """
    if level not in OPTIPNG_LEVELS:
        msg = "level must be 1, 2 or 3"
        raise ValueError(msg)
    if not re.fullmatch(r"\d{1,3}-\d{1,3}", str(quality)):
        msg = "quality must look like MIN-MAX, for example 70-95"
        raise ValueError(msg)
    if max_width is not None and max_width <= 0:
        msg = "max_width must be positive"
        raise ValueError(msg)
    if inplace and output is not None:
        msg = "--inplace and --output cannot be combined"
        raise ValueError(msg)
    if convert and (inplace or jpeg):
        msg = "--convert produces separate PNGs and cannot be combined with --inplace or --jpeg"
        raise ValueError(msg)

    sources = expand_inputs(inputs, recursive=recursive, output=output)
    for source in sources:
        with Image.open(source) as original:
            if not convert and (original.format != "PNG" or source.suffix.lower() != ".png"):
                msg = f"{source} is not a PNG input; use --convert"
                raise ValueError(msg)
            if original.mode == "CMYK":
                msg = f"{source}: convert CMYK to RGB with a colour profile first"
                raise ValueError(msg)
    protected = {*sources, *(Path(p).expanduser() for p in inputs)}
    if inplace:
        targets = sources
        for source in sources:
            check_output(source, protected - {source}, overwrite=True)
    else:
        targets = plan_outputs(
            sources, output, "opt", ext="png", roots=inputs if recursive else (), overwrite=overwrite
        )
        if any(path.suffix.lower() != ".png" for path in targets):
            msg = "optimize requires a PNG output name"
            raise ValueError(msg)
    if jpeg:
        alternatives = [p.with_suffix(".jpg") for p in targets]
        root = Path(output).expanduser() if output else None
        planned = alternatives if inplace else [*targets, *alternatives]
        check_outputs(planned, sources, overwrite=overwrite, root=None if targets == [root] else root)

    report = []
    for source, target in zip(sources, targets, strict=True):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            start, image, action = _prepare(source, work, max_width)
            found = _candidates(
                start, work, image, lossy=lossy and image.mode != "I;16", quality=quality, level=level, strip=strip
            )
            tool, best = action, start
            expected = load_image(found["pngquant"]) if "pngquant" in found else image
            for name, candidate in found.items():
                if candidate.stat().st_size < best.stat().st_size and _valid_png(candidate, expected, lossy=False):
                    tool, best = name, candidate
            data, destination = best.read_bytes(), target
            flat = _jpeg_bytes(image, jpeg_quality, strip=strip) if jpeg else None
            if flat and len(flat) < len(data):
                tool, data, destination = "jpeg", flat, target.with_suffix(".jpg")
        before = source.stat()
        if not dry_run:
            if destination != source or tool != "unchanged":
                keep = list(protected - {source}) if destination == source else sources
                mode = before.st_mode if inplace and destination != source and not destination.exists() else None
                write_bytes(data, destination, inputs=keep, overwrite=overwrite or destination == source, mode=mode)
            if inplace and destination != source:
                source.unlink()
        if action not in ("unchanged", tool):
            tool = f"{action}+{tool}"
        report.append(f"{destination}: {before.st_size} -> {len(data)} bytes ({tool})")
    return report
