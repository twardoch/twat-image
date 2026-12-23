"""Contrast normalization, palette remapping and reference colour matching."""
# this_file: src/twat_image/color.py

from __future__ import annotations

import colorsys
import itertools
import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from twat_image.files import load_image, require, run_batch
from twat_image.pixels import to_8bit

METHODS = ("fast", "interp", "dither", "smooth", "lum_fast", "lum_interp")
# level -> (black cut %, white cut %) used with auto-gamma for levels 2 and 3
LEVEL_CUTOFFS = {1: (0, 0), 2: (2, 1), 3: (5, 3)}
CHUNK = 16384
RGB = tuple[int, int, int]


def _channels(image: Image.Image, *, keep_gray: bool = False) -> tuple[Image.Image, Image.Image | None]:
    """Resolve palette and keyed transparency before converting the colour channels."""
    image = to_8bit(image)
    if image.has_transparency_data:
        rgba = image if image.mode == "RGBA" else image.convert("RGBA")
        return rgba.convert("RGB"), rgba.getchannel("A")
    if image.mode == "RGB" or (keep_gray and image.mode == "L"):
        return image, None
    return image.convert("RGB"), None


def normalize_image(
    image: Image.Image, *, autocontrast: bool = True, equalize: bool = False, level: int | None = None
) -> Image.Image:
    """Return a contrast-normalized copy; ``level`` 1-3 is basic, medium or intense. Alpha is kept."""
    if level is not None and level not in LEVEL_CUTOFFS:
        msg = "level must be 1, 2 or 3"
        raise ValueError(msg)
    result, alpha = _channels(image, keep_gray=True)
    if level is not None:
        result = ImageOps.autocontrast(result, cutoff=LEVEL_CUTOFFS[level], preserve_tone=level > 1)
    elif autocontrast:
        result = ImageOps.autocontrast(result)
    if level and level > 1:
        mean = float(np.asarray(result, dtype=np.float64).mean()) / 255.0
        if 0 < mean < 1:
            gamma = math.log(0.5) / math.log(mean)
            result = result.point([round(255 * (v / 255) ** gamma) for v in range(256)] * len(result.getbands()))
    if level == 3:
        result = ImageEnhance.Color(result).enhance(1.25).filter(ImageFilter.UnsharpMask(radius=1, percent=50))
    if equalize:
        result = ImageOps.equalize(result)
    if alpha:
        result = result.convert("RGBA")
        result.putalpha(alpha)
    return result.copy() if result is image else result


def parse_palette(colors: str) -> list[RGB]:
    """Parse ``rrggbb-rrggbb-rrggbb[-...]`` (three colours or more)."""
    parts = [part.strip().lstrip("#") for part in str(colors).split("-")]
    if len(parts) < 3 or any(len(part) != 6 for part in parts):
        msg = "give at least three colours as rrggbb-rrggbb-rrggbb"
        raise ValueError(msg)
    return [(int(p[0:2], 16), int(p[2:4], 16), int(p[4:6], 16)) for p in parts]


def _hsv(palette: Sequence[RGB]) -> list[tuple[float, float, float]]:
    return sorted(colorsys.rgb_to_hsv(r / 255, g / 255, b / 255) for r, g, b in palette)


def _ramp(palette: Sequence[RGB], steps: int, *, shortest: bool) -> np.ndarray:
    """Interpolate around the hue circle between neighbouring palette colours."""
    stops = _hsv(palette)
    ramp: list[tuple[float, float, float]] = []
    for (start, s1, v1), (end, s2, v2) in zip(stops, stops[1:] + stops[:1], strict=True):
        h1, h2 = start, end
        if shortest and abs(h2 - h1) > 0.5:
            h1, h2 = (h1, h2 + 1) if h1 > h2 else (h1 + 1, h2)
        elif not shortest and h2 < h1:
            h2 += 1
        for j in range(steps + 1):
            t = j / (steps + 1)
            ramp.append(((h1 + t * (h2 - h1)) % 1.0, s1 + t * (s2 - s1), v1 + t * (v2 - v1)))
    return np.array(ramp)


def _keep_value(pixels: np.ndarray, palette_hsv: np.ndarray) -> np.ndarray:
    """Take hue and saturation from the nearest palette entry, value from the pixel; grays stay gray."""
    unique, inverse = np.unique(pixels, axis=0, return_inverse=True)
    hsv = np.array([colorsys.rgb_to_hsv(*(rgb / 255)) for rgb in unique])
    result = np.empty_like(unique)
    for start in range(0, len(hsv), CHUNK):
        part = hsv[start : start + CHUNK]
        hue = np.abs(part[:, None, 0] - palette_hsv[None, :, 0])
        distance = np.minimum(hue, 1 - hue) * 0.7 + np.abs(part[:, None, 1] - palette_hsv[None, :, 1]) * 0.3
        for offset, index in enumerate(distance.argmin(axis=1)):
            _, s, v = part[offset]
            new_h, new_s = palette_hsv[index, :2]
            rgb = (v, v, v) if s == 0 else colorsys.hsv_to_rgb(new_h, new_s, v)
            result[start + offset] = [int(c * 255 + 1e-6) for c in rgb]
    return result[inverse.ravel()]


def _nearest_lab(pixels: np.ndarray, palette: Sequence[RGB], steps: int) -> np.ndarray:
    skcolor = require("skimage.color", "color")
    spatial = require("scipy.spatial", "color")
    colors = np.array(palette, dtype=np.uint8)
    lab = skcolor.rgb2lab(colors[None] / 255.0)[0]
    if steps:
        blend = [a + (b - a) * j / steps for a, b in itertools.pairwise(lab) for j in range(steps)]
        lab = np.array([*blend, lab[-1]])
        colors = np.round(np.clip(skcolor.lab2rgb(lab[None])[0], 0, 1) * 255).astype(np.uint8)
    unique, inverse = np.unique(pixels, axis=0, return_inverse=True)
    _, nearest = spatial.cKDTree(lab).query(skcolor.rgb2lab(unique[None] / 255.0)[0])
    return np.asarray(colors[nearest][inverse.ravel()])


def repalette(image: Image.Image, palette: Sequence[RGB], *, method: str = "fast", shades: int = 253) -> Image.Image:
    """Recolour an image with a palette.

    ``fast`` nearest colour in CIELAB; ``interp`` the same over a blended ramp; ``dither``
    Floyd-Steinberg; ``smooth``, ``lum_fast``, ``lum_interp`` keep the pixel brightness.
    """
    if method not in METHODS:
        msg = f"method must be one of {METHODS}"
        raise ValueError(msg)
    rgb, alpha = _channels(image)
    if method == "dither":
        holder = Image.new("P", (1, 1))
        holder.putpalette([c for entry in palette[:256] for c in entry])
        result = rgb.quantize(palette=holder, dither=Image.Dither.FLOYDSTEINBERG).convert("RGB")
    else:
        pixels = np.asarray(rgb).reshape(-1, 3)
        if method in ("fast", "interp"):
            mapped = _nearest_lab(pixels, palette, 8 if method == "interp" else 0)
        elif method == "smooth":
            mapped = _keep_value(pixels, _ramp(palette, shades, shortest=False))
        elif method == "lum_interp":
            mapped = _keep_value(pixels, _ramp(palette, 8, shortest=True))
        else:
            mapped = _keep_value(pixels, np.array(_hsv(palette)))
        result = Image.fromarray(mapped.reshape(rgb.height, rgb.width, 3).astype(np.uint8))
    if alpha:
        result.putalpha(alpha)
    return result


def match_colors(image: Image.Image, reference: Image.Image) -> Image.Image:
    """Reinhard colour transfer: give ``image`` the CIELAB mean and spread of ``reference``."""
    skcolor = require("skimage.color", "color")
    channels, alpha = _channels(image)
    source = skcolor.rgb2lab(np.asarray(channels) / 255.0)
    wanted = skcolor.rgb2lab(np.asarray(_channels(reference)[0]) / 255.0)
    scale = wanted.std(axis=(0, 1)) / (source.std(axis=(0, 1)) + 1e-6)
    lab = (source - source.mean(axis=(0, 1))) * scale + wanted.mean(axis=(0, 1))
    # a flat source has no spread to scale, so only the mean moves
    rgb = np.clip(skcolor.lab2rgb(lab), 0, 1)
    result = Image.fromarray(np.round(rgb * 255).astype(np.uint8))
    if alpha:
        result.putalpha(alpha)
    return result


def normalize(
    *inputs: str,
    level: int | None = None,
    equalize: bool = False,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Auto-contrast; ``--level 1|2|3`` for basic, medium or intense; ``--equalize`` for histogram equalization."""

    def transform(image: Image.Image) -> Image.Image:
        return normalize_image(image, equalize=equalize, level=level)

    return run_batch(inputs, output, "normalized", transform, overwrite=overwrite, recursive=recursive)


def repalette_files(
    *inputs: str,
    colors: str,
    method: str = "fast",
    shades: int = 253,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Recolour images with ``--colors rrggbb-rrggbb-rrggbb``; see ``--method``."""
    palette = parse_palette(colors)

    def transform(image: Image.Image) -> Image.Image:
        return repalette(image, palette, method=method, shades=shades)

    return run_batch(
        inputs, output, f"repalette-{method}", transform, ext="png", overwrite=overwrite, recursive=recursive
    )


def colormatch(
    *inputs: str, reference: str, output: str | Path | None = None, overwrite: bool = False, recursive: bool = False
) -> list[str]:
    """Match the colours of each input to ``--reference`` (Reinhard transfer)."""
    wanted = load_image(str(reference))

    def transform(image: Image.Image) -> Image.Image:
        return match_colors(image, wanted)

    return run_batch(
        inputs, output, "colormatch", transform, overwrite=overwrite, protect=[str(reference)], recursive=recursive
    )
