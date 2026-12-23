"""Grayscale conversion, difference matting and flattening transparency."""
# this_file: src/twat_image/alpha.py

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter, ImageOps

from twat_image.files import (
    ColorValue,
    coerce_color,
    load_image,
    plan_outputs,
    require,
    run_batch,
    save_image,
)
from twat_image.gray2alpha import igray2alpha
from twat_image.pixels import copy_metadata, to_8bit

ALPHA_EPSILON = 0.01
CONTRAST_METHODS = ("autocontrast", "equalize", "sigmoid", "none")
DENOISE_METHODS = ("none", "median", "gaussian", "bilateral", "nlmeans")
OPENCV_DENOISE = ("bilateral", "nlmeans")


def alpha_from_diff(
    base: Image.Image, changed: Image.Image, *, color: str | tuple[int, int, int] = "black"
) -> Image.Image:
    """Create an RGBA image whose alpha is the grayscale difference of two images."""
    if base.size != changed.size:
        changed = changed.resize(base.size, Image.Resampling.LANCZOS)
    diff = ImageChops.difference(to_8bit(base).convert("RGB"), to_8bit(changed).convert("RGB")).convert("L")
    result = Image.new("RGBA", base.size, color)
    result.putalpha(ImageOps.autocontrast(diff))
    return result


def matte_from_backgrounds(on_white: Image.Image, on_black: Image.Image) -> Image.Image:
    """Recover color and alpha from two renders of one subject, on white and on black."""
    if on_white.size != on_black.size:
        msg = f"images must have the same size, got {on_white.size} and {on_black.size}"
        raise ValueError(msg)
    white = np.asarray(to_8bit(on_white).convert("RGB"), dtype=np.float64)
    black = np.asarray(to_8bit(on_black).convert("RGB"), dtype=np.float64)
    alpha = np.clip(1.0 - np.linalg.norm(white - black, axis=2) / np.linalg.norm([255.0] * 3), 0.0, 1.0)
    visible = alpha > ALPHA_EPSILON
    color = black / np.where(visible, alpha, 1.0)[..., None]
    color[~visible] = 0.0
    rgba = np.dstack((np.clip(color, 0, 255), alpha * 255.0))
    return Image.fromarray(np.round(rgba).astype(np.uint8))


def _opencv_denoise(gray: Image.Image, method: str, strength: int) -> Image.Image:
    """Edge-preserving noise reduction: bilateral filter or slower non-local means."""
    if strength < 1:
        msg = "strength must be at least 1"
        raise ValueError(msg)
    cv2 = require("cv2", "scale")
    samples = np.asarray(gray)
    if method == "bilateral":
        return Image.fromarray(cv2.bilateralFilter(samples, strength, strength * 2, strength / 2))
    return Image.fromarray(cv2.fastNlMeansDenoising(samples, None, strength * 3, 7, 21))


def to_gray(
    image: Image.Image,
    *,
    contrast: str = "autocontrast",
    denoise: str = "none",
    strength: int = 3,
    sigmoid_strength: float = 3.0,
) -> Image.Image:
    """Grayscale with optional noise reduction followed by a contrast adjustment."""
    if contrast not in CONTRAST_METHODS or denoise not in DENOISE_METHODS:
        msg = f"contrast must be one of {CONTRAST_METHODS} and denoise one of {DENOISE_METHODS}"
        raise ValueError(msg)
    gray = to_8bit(image).convert("L")
    if denoise == "median":
        gray = gray.filter(ImageFilter.MedianFilter(size=strength | 1))
    elif denoise == "gaussian":
        gray = gray.filter(ImageFilter.GaussianBlur(radius=(strength | 1) / 2))
    elif denoise in OPENCV_DENOISE:
        gray = _opencv_denoise(gray, denoise, strength)
    if contrast == "autocontrast":
        return ImageOps.autocontrast(gray)
    if contrast == "equalize":
        return ImageOps.equalize(gray)
    if contrast == "sigmoid":
        values = np.asarray(gray, dtype=np.float64) / 127.5 - 1.0
        return Image.fromarray((255 / (1 + np.exp(-sigmoid_strength * values))).astype(np.uint8))
    return gray


def flatten_onto(image: Image.Image, color: ColorValue = "white") -> Image.Image:
    """Composite transparency over a solid color and drop the alpha channel."""
    base = Image.new("RGBA", image.size, (*coerce_color(color)[:3], 255))
    base.alpha_composite(to_8bit(image).convert("RGBA"))
    return base.convert("RGB")


def gray(
    *inputs: str,
    contrast: str = "autocontrast",
    denoise: str = "none",
    strength: int = 3,
    sigmoid_strength: float = 3.0,
    alpha: bool = False,
    color: ColorValue = "black",
    white_point: float = 0.9,
    black_point: float = 0.1,
    negative: bool = False,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Convert to grayscale; with ``--alpha`` turn the result into an alpha mask filled with ``--color``."""

    def transform(image: Image.Image) -> Image.Image:
        result = to_gray(
            image, contrast=contrast, denoise=denoise, strength=strength, sigmoid_strength=sigmoid_strength
        )
        if not alpha:
            return result
        rgb = coerce_color(color)[:3]
        return igray2alpha(result, rgb, white_point, black_point, negative=negative)

    return run_batch(
        inputs,
        output,
        "gray",
        transform,
        ext="png" if alpha else None,
        overwrite=overwrite,
        alpha=alpha,
        recursive=recursive,
    )


def matte(white: str, black: str, *, output: str | Path | None = None, overwrite: bool = False) -> str:
    """Difference matting: build an RGBA PNG from the same subject shot on white and on black."""
    [target] = plan_outputs([Path(white)], output, "alpha", ext="png", overwrite=overwrite, protect=[black], alpha=True)
    source = load_image(white)
    result = matte_from_backgrounds(source, load_image(black))
    return str(save_image(copy_metadata(source, result), target, inputs=[white, black], overwrite=overwrite))


def flatten(
    *inputs: str,
    color: ColorValue = "white",
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Composite transparent images over a solid color (default white)."""

    def transform(image: Image.Image) -> Image.Image:
        return flatten_onto(image, color)

    return run_batch(inputs, output, "flat", transform, overwrite=overwrite, recursive=recursive)
