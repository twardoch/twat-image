"""Make a clean image look like a scanned page: skew, blur, noise, colour cast, vignette."""
# this_file: src/twat_image/scanify.py

from __future__ import annotations

import random
from dataclasses import astuple, dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

from twat_image.alpha import flatten_onto
from twat_image.files import (
    check_outputs,
    expand_inputs,
    load_image,
    plan_outputs,
    relative_parent,
    save_image,
)
from twat_image.pixels import copy_metadata

Range = tuple[float, float]


@dataclass(frozen=True)
class ScanSettings:
    """Ranges from which each effect is drawn."""

    rotation: Range = (-1.8, 1.8)
    blur: Range = (0.3, 0.8)
    noise: Range = (2.0, 4.5)
    brightness: Range = (0.95, 1.05)
    contrast: Range = (0.95, 1.05)
    quality: tuple[int, int] = (85, 95)
    cast: float = 0.02
    vignette: float = 0.08


# rotation, blur, noise, quality, cast, vignette: the "kinds of scanner" used by --mix
PROFILES = (
    ((-3.5, 3.5), (1.0, 2.5), (1.0, 2.5), (80, 90), 0.01, 0.05),
    ((-0.8, 0.8), (0.2, 0.6), (5.0, 9.0), (65, 80), 0.015, 0.03),
    ((-1.2, 1.2), (0.4, 1.0), (2.0, 4.0), (85, 92), 0.06, 0.2),
    ((-0.3, 0.3), (0.1, 0.4), (0.5, 1.5), (90, 98), 0.005, 0.02),
    ((-2.0, 2.0), (2.0, 4.0), (1.5, 3.5), (75, 88), 0.025, 0.12),
    ((-1.0, 1.0), (0.3, 0.9), (2.5, 5.0), (55, 75), 0.02, 0.06),
    ((-2.2, 2.2), (0.5, 1.5), (3.0, 6.0), (78, 90), 0.03, 0.1),
)


def variant_settings(index: int) -> ScanSettings:
    """Deterministic settings for variant ``index`` of a ``--mix`` run."""
    rng = random.Random(index * 1000)
    rotation, blur, noise, quality, cast, vignette = rng.choice(PROFILES)

    def vary(bounds: Range, factor: float) -> Range:
        middle, spread = sum(bounds) / 2, (bounds[1] - bounds[0]) / 2 * rng.uniform(1 - factor, 1 + factor)
        return (middle - spread, middle + spread)

    return ScanSettings(
        rotation=vary(rotation, 0.4),
        blur=vary(blur, 0.3),
        noise=vary(noise, 0.3),
        brightness=(0.9, 1.1),
        contrast=(0.9, 1.1),
        quality=(max(50, int(quality[0] + rng.uniform(-10, 5))), min(100, int(quality[1] + rng.uniform(-5, 5)))),
        cast=cast * rng.uniform(0.7, 1.5),
        vignette=vignette * rng.uniform(0.7, 1.5),
    )


def _vignette(pixels: np.ndarray, strength: float) -> np.ndarray:
    height, width = pixels.shape[:2]
    y, x = np.ogrid[:height, :width]
    distance = np.hypot(x - width / 2, y - height / 2) / np.hypot(width / 2, height / 2)
    return np.asarray(pixels * np.clip(1 - distance * strength, 1 - strength, 1)[..., None])


def scanify_image(
    image: Image.Image, settings: ScanSettings | None = None, *, seed: int | None = None
) -> tuple[Image.Image, int]:
    """Return the degraded RGB image and the JPEG quality to save it with."""
    settings = settings or ScanSettings()
    rng = random.Random(seed)
    noise_rng = np.random.default_rng(seed)
    page = flatten_onto(image)
    angle = rng.uniform(*settings.rotation)
    if angle:
        page = page.rotate(angle, expand=True, fillcolor="white", resample=Image.Resampling.BICUBIC)
    page = page.filter(ImageFilter.GaussianBlur(rng.uniform(*settings.blur)))
    pixels = np.asarray(page, dtype=np.float32)
    pixels = np.clip(pixels + noise_rng.normal(0, rng.uniform(*settings.noise), pixels.shape), 0, 255)
    page = Image.fromarray(pixels.astype(np.uint8))
    page = ImageEnhance.Brightness(page).enhance(rng.uniform(*settings.brightness))
    page = ImageEnhance.Contrast(page).enhance(rng.uniform(*settings.contrast))
    pixels = np.asarray(page, dtype=np.float32)
    if settings.cast > 0:
        warm, cool = (1.0, 0.6, 0.0), (0.0, 0.5, 1.0)
        pixels = np.clip(pixels + np.array(rng.choice([warm, cool])) * settings.cast * 255, 0, 255)
    if settings.vignette > 0:
        pixels = np.clip(_vignette(pixels, settings.vignette), 0, 255)
    return Image.fromarray(pixels.astype(np.uint8)), rng.randint(*settings.quality)


def scanify(
    *inputs: str,
    mix: int = 0,
    seed: int | None = None,
    rotation: Range = (-1.8, 1.8),
    blur: Range = (0.3, 0.8),
    noise: Range = (2.0, 4.5),
    brightness: Range = (0.95, 1.05),
    contrast: Range = (0.95, 1.05),
    quality: tuple[int, int] = (85, 95),
    cast: float = 0.02,
    vignette: float = 0.08,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Write ``<stem>-scan.jpg``; with ``--mix N`` write N variants with different scanner profiles."""
    sources = expand_inputs(inputs, recursive=recursive, output=output)
    roots = inputs if recursive else ()
    fixed = ScanSettings(rotation, blur, noise, brightness, contrast, quality, cast, vignette)
    if any(len(bounds) != 2 for bounds in astuple(fixed)[:6]):
        msg = "ranges take two numbers, for example --rotation -1,1"
        raise ValueError(msg)
    if mix:
        targets = check_outputs(
            [
                (Path(str(output)).expanduser() / relative_parent(src, roots) if output else src.parent)
                / f"{src.stem}-scan-{n:03d}.jpg"
                for src in sources
                for n in range(1, mix + 1)
            ],
            sources,
            overwrite=overwrite,
        )
    else:
        targets = plan_outputs(sources, output, "scan", ext="jpg", overwrite=overwrite, roots=roots)
    written: list[str] = []
    remaining = iter(targets)
    for source in sources:
        image = load_image(source)
        for index in range(mix or 1):
            settings = variant_settings(index) if mix else fixed
            page, jpeg_quality = scanify_image(image, settings, seed=None if seed is None else seed + index)
            target = next(remaining)
            written.append(
                str(
                    save_image(
                        copy_metadata(image, page), target, overwrite=overwrite, quality=jpeg_quality, optimize=True
                    )
                )
            )
    return written
