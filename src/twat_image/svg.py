"""Render SVG files to black-on-transparent PNG with the resvg program."""
# this_file: src/twat_image/svg.py

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from twat_image.alpha import flatten_onto
from twat_image.files import find_files, load_image, plan_outputs, save_image

SVG_SUFFIXES = (".svg",)
REC709_LUMA = (0.2126, 0.7152, 0.0722, 0)
THRESHOLD = 128


def to_mono(image: Image.Image) -> Image.Image:
    """Make pixels darker than mid-gray (on white) solid black and the rest transparent, one bit per pixel."""
    luma = np.asarray(flatten_onto(image, "white").convert("L", REC709_LUMA))
    result = Image.fromarray((luma >= THRESHOLD).astype(np.uint8)).convert("P")
    result.putpalette([0, 0, 0, 255, 255, 255])
    return result


def _render(resvg: str, source: Path, size: list[str]) -> Image.Image:
    """Rasterize one SVG in a temporary folder."""
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder, "render.png")
        command = [resvg, *size, str(source.resolve()), str(target)]
        done = subprocess.run(command, capture_output=True, text=True, check=False)
        if done.returncode:
            msg = f"resvg cannot render {source}: {done.stderr.strip()}"
            raise RuntimeError(msg)
        if done.stderr.strip():
            print(f"{source}: {done.stderr.strip()}", file=sys.stderr)
        return load_image(target)


def svg_mono(
    *inputs: str,
    width: int | None = None,
    height: int | None = None,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Convert SVG to black-on-transparent PNG. ``--width`` and ``--height`` together fit the drawing inside."""
    size = {"--width": width, "--height": height}
    options = [part for name, value in size.items() if value is not None for part in (name, str(value))]
    if not options or any(value is not None and value < 1 for value in size.values()):
        msg = "give a positive width or height"
        raise ValueError(msg)
    sources = find_files(inputs, recursive=recursive, output=output, suffixes=SVG_SUFFIXES)
    if output is not None and len(inputs) == 1 and Path(inputs[0]).expanduser().is_file():
        target = Path(output).expanduser()
        if target.suffix.lower() not in ("", ".png") and not target.is_dir():
            msg = f"output must be a PNG file or a folder: {target}"
            raise ValueError(msg)
    targets = plan_outputs(sources, output, "mono", ext="png", overwrite=overwrite, roots=inputs if recursive else ())
    if any(target.suffix.lower() != ".png" for target in targets):
        msg = "output must be a PNG file or a folder"
        raise ValueError(msg)
    resvg = shutil.which("resvg")
    if not resvg:
        msg = "resvg is not available; install it with: brew install resvg, or: cargo install resvg"
        raise RuntimeError(msg)
    written = []
    for source, target in zip(sources, targets, strict=True):
        mono = to_mono(_render(resvg, source, options))
        saved = save_image(mono, target, inputs=sources, overwrite=overwrite, bits=1, transparency=1, optimize=True)
        written.append(str(saved))
    return written
