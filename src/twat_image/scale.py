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

from twat_image.files import require, run_batch
from twat_image.pixels import copy_metadata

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
    if image.mode in ("RGBA", "LA"):
        # Premultiply in float so low alpha does not quantize the foreground.
        pixels = np.array(image, dtype=np.float32)
        pixels[..., :-1] *= pixels[..., -1:]
        resized = cv2.resize(pixels, size, interpolation=method)
        alpha = resized[..., -1:]
        resized[..., :-1] /= np.where(alpha > 0, alpha, 1)
        resized[alpha[..., 0] <= 0] = 0
        return Image.fromarray(np.clip(np.rint(resized), 0, 255).astype(np.uint8))
    samples = np.asarray(image, dtype=np.uint16 if image.mode.startswith("I;16") else None)
    result = cv2.resize(samples, size, interpolation=method)
    if image.mode == "CMYK":
        return Image.frombytes("CMYK", size, result.tobytes())
    return Image.fromarray(result)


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
    if image.mode.startswith("I;16") and image.has_transparency_data:
        if size == image.size:
            return image.copy()
        msg = "resampling 16-bit grayscale with keyed transparency would lose precision"
        raise ValueError(msg)
    if image.mode == "La":
        image = image.convert("LA")
    elif image.has_transparency_data and image.mode not in ("RGBA", "LA"):
        image = image.convert("RGBA")
    elif image.mode in ("P", "1"):
        image = image.convert("RGB" if image.mode == "P" else "L")
    if engine == "pillow":
        return image.resize(size, PILLOW_FILTERS[quality])
    if image.mode not in ("L", "LA", "RGB", "RGBA") and not (
        engine == "opencv" and (image.mode.startswith("I;16") or image.mode in ("CMYK", "F"))
    ):
        msg = f"{engine} cannot preserve {image.mode} samples, use --engine pillow"
        raise ValueError(msg)
    result = {"opencv": _opencv, "wand": _wand, "sips": _sips}[engine](image, size, quality)
    return copy_metadata(image, result)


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
    recursive: bool = False,
) -> list[str]:
    """Resize by ``--width``/``--height``/``--factor``/``--fit`` (longer edge)."""

    def transform(image: Image.Image) -> Image.Image:
        return scale_image(image, width=width, height=height, factor=factor, fit=fit, engine=engine, quality=quality)

    return run_batch(inputs, output, "scaled", transform, overwrite=overwrite, recursive=recursive)
