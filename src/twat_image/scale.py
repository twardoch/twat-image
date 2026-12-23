"""Resize images with Pillow, or OpenCV, ImageMagick (Wand) or macOS sips."""
# this_file: src/twat_image/scale.py

from __future__ import annotations

import io
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from twat_image.files import Inputs, require, run_batch

ENGINES = ("pillow", "opencv", "wand", "sips")
QUALITIES = ("fast", "balanced", "best")
PILLOW_FILTERS = {
    "fast": Image.Resampling.BILINEAR,
    "balanced": Image.Resampling.BICUBIC,
    "best": Image.Resampling.LANCZOS,
}


def target_size(
    size: tuple[int, int],
    *,
    width: int | None = None,
    height: int | None = None,
    factor: float | None = None,
    fit: int | None = None,
) -> tuple[int, int]:
    """Work out the output size; ``fit`` sets the longer edge."""
    if any(value is not None and value <= 0 for value in (width, height, factor, fit)):
        msg = "width, height, factor and fit must be positive"
        raise ValueError(msg)
    old_width, old_height = size
    if fit is not None:
        factor = fit / max(size)
    if factor is not None:
        width, height = round(old_width * factor), round(old_height * factor)
    elif width is None and height is None:
        msg = "provide width, height, factor or fit"
        raise ValueError(msg)
    elif width is None:
        width = round(old_width * (height or old_height) / old_height)
    elif height is None:
        height = round(old_height * width / old_width)
    return max(1, width or 0), max(1, height or 0)


def _opencv(image: Image.Image, size: tuple[int, int], quality: str) -> Image.Image:
    cv2 = require("cv2", "scale")
    method = {"fast": cv2.INTER_LINEAR, "balanced": cv2.INTER_CUBIC, "best": cv2.INTER_LANCZOS4}[quality]
    return Image.fromarray(cv2.resize(np.asarray(image), size, interpolation=method))


def _wand(image: Image.Image, size: tuple[int, int], quality: str) -> Image.Image:
    wand_image = require("wand.image", "scale")
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    with wand_image.Image(blob=buffer.getvalue()) as magick:
        if quality == "fast":
            magick.sample(*size)
        else:
            magick.resize(*size, filter="lanczos" if quality == "best" else "undefined")
        magick.format = "png"
        return Image.open(io.BytesIO(magick.make_blob()))


def _sips(image: Image.Image, size: tuple[int, int], quality: str) -> Image.Image:
    if not shutil.which("sips"):
        msg = "sips is only available on macOS"
        raise RuntimeError(msg)
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in.png"), Path(folder, "out.png")
        image.save(source)
        command = ["sips", "-z", str(size[1]), str(size[0]), str(source), "--out", str(target)]
        subprocess.run(command, check=True, capture_output=True)
        with Image.open(target) as result:
            result.load()
            return result


def scale_image(
    image: Image.Image,
    *,
    width: int | None = None,
    height: int | None = None,
    factor: float | None = None,
    fit: int | None = None,
    engine: str = "pillow",
    quality: str = "best",
) -> Image.Image:
    """Resize an image by explicit dimensions, a scale factor or a longer-edge size."""
    if engine not in ENGINES or quality not in QUALITIES:
        msg = f"engine must be one of {ENGINES} and quality one of {QUALITIES}"
        raise ValueError(msg)
    size = target_size(image.size, width=width, height=height, factor=factor, fit=fit)
    if image.mode not in ("RGB", "RGBA", "L"):
        image = image.convert("RGBA" if image.has_transparency_data else "RGB")
    if engine == "pillow":
        return image.resize(size, PILLOW_FILTERS[quality])
    return {"opencv": _opencv, "wand": _wand, "sips": _sips}[engine](image, size, quality)


def scale(
    *inputs: str,
    width: int | None = None,
    height: int | None = None,
    factor: float | None = None,
    fit: int | None = None,
    engine: str = "pillow",
    quality: str = "best",
    output: str | Path | None = None,
    overwrite: bool = False,
) -> list[str]:
    """Resize by ``--width``/``--height``/``--factor``/``--fit`` (longer edge)."""

    def transform(image: Image.Image) -> Image.Image:
        return scale_image(image, width=width, height=height, factor=factor, fit=fit, engine=engine, quality=quality)

    paths: Inputs = inputs
    return run_batch(paths, output, "scaled", transform, overwrite=overwrite)
