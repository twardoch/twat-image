"""Line-screen halftones and colour separations."""
# this_file: src/twat_image/printing.py

from __future__ import annotations

import math
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from PIL import Image

from twat_image.files import (
    ALPHA_SUFFIXES,
    ColorValue,
    check_outputs,
    coerce_color,
    expand_inputs,
    load_image,
    relative_parent,
    require,
    run_batch,
    save_image,
)
from twat_image.pixels import copy_metadata, to_8bit

SEPARATION_MODES = ("rgb", "cmyk", "dom", "sep")
MAX_RGB_DISTANCE = math.sqrt(3 * 255**2)


def _rounded_wave(position: float, period: float, radius: float) -> float:
    """Square wave of the given period with cosine-rounded corners."""
    radius = min(abs(radius), period / 4)
    phase, half = position % period, period / 2
    if radius < 1e-6:
        return 1.0 if phase < half else -1.0
    if phase < half - radius:
        return 1.0
    if phase < half + radius:
        return math.cos((phase - half + radius) / (2 * radius) * math.pi)
    if phase < period - radius:
        return -1.0
    return -math.cos((phase - period + radius) / (2 * radius) * math.pi)


def halftone_image(
    image: Image.Image,
    *,
    min_thickness: float = 0.0,
    max_thickness: float = 4.0,
    angle: float = 45.0,
    interval: float = 8.0,
    wave_height: float = 0.0,
    wave_width: float = 100.0,
    wave_radius: float = 0.0,
    invert: bool = False,
    bg: int = 0,
    fg: int = 255,
) -> Image.Image:
    """Render as parallel lines whose thickness follows brightness; ``wave_*`` modulates the spacing."""
    if interval <= 0:
        msg = "interval must be positive"
        raise ValueError(msg)
    values = np.asarray(to_8bit(image).convert("L"), dtype=np.float64) / 255.0
    if invert:
        values = 1.0 - values
    height, width = values.shape
    theta = math.radians(angle)
    normal = math.sin(theta), math.cos(theta)
    corners = [x * normal[0] + y * normal[1] for x in (0, width - 1) for y in (0, height - 1)]
    margin = interval * 2 + abs(wave_height) + max_thickness
    lines, position = [], min(corners) - margin
    while position <= max(corners) + margin:
        lines.append(position)
        step = interval
        if wave_height and wave_width > 0:
            step = max(interval + wave_height * _rounded_wave(position, wave_width, wave_radius), 0.5)
        position += step
    positions = np.array(lines)
    yy, xx = np.mgrid[0:height, 0:width]
    distance = xx * normal[0] + yy * normal[1]
    index = np.searchsorted(positions, distance)
    nearest = np.minimum(
        np.abs(distance - positions[np.clip(index - 1, 0, len(positions) - 1)]),
        np.abs(distance - positions[np.clip(index, 0, len(positions) - 1)]),
    )
    thickness = min_thickness + (max_thickness - min_thickness) * values
    coverage = np.clip(thickness / 2 - nearest + 0.5, 0.0, 1.0)
    return Image.fromarray(np.clip(bg + (fg - bg) * coverage, 0, 255).astype(np.uint8))


def plate_names(mode: str, colors: Sequence[ColorValue], num: int) -> list[str]:
    """Names of the plates ``separations`` will produce, in order."""
    if mode == "sep":
        return ["sep_{:02x}{:02x}{:02x}".format(*coerce_color(c)[:3]) for c in colors]
    if mode == "dom":
        return [f"dom{rank}" for rank in range(1, num + 1)]
    return {"rgb": ["red", "green", "blue"], "cmyk": ["cyan", "magenta", "yellow", "key"]}.get(mode, [])


def _densities(
    pixels: np.ndarray, mode: str, colors: Sequence[ColorValue], num: int
) -> Sequence[tuple[str, np.ndarray, tuple[int, ...]]]:
    """List ``(name, density 0..1, ink colour)`` for each plate."""
    if mode == "rgb":
        inks = (("red", (255, 0, 0)), ("green", (0, 255, 0)), ("blue", (0, 0, 255)))
        return [(name, pixels[..., i] / 255.0, ink) for i, (name, ink) in enumerate(inks)]
    if mode == "cmyk":
        cmy = 1.0 - pixels / 255.0
        key = cmy.min(axis=2)
        rest = (cmy - key[..., None]) / np.where(key == 1, 1.0, 1.0 - key)[..., None]
        inks = (("cyan", (0, 255, 255)), ("magenta", (255, 0, 255)), ("yellow", (255, 255, 0)))
        return [(name, rest[..., i], ink) for i, (name, ink) in enumerate(inks)] + [("key", key, (0, 0, 0))]
    if mode == "sep":
        targets = [coerce_color(c)[:3] for c in colors]
        if not targets:
            msg = "sep mode needs --colors rrggbb,rrggbb"
            raise ValueError(msg)
        return [
            (
                "sep_{:02x}{:02x}{:02x}".format(*t),
                np.clip(1 - np.linalg.norm(pixels - t, axis=2) / MAX_RGB_DISTANCE, 0, 1),
                t,
            )
            for t in targets
        ]
    cluster = require("scipy.cluster.vq", "color")
    flat = pixels.reshape(-1, 3)
    try:
        centers, labels = cluster.kmeans2(flat, num, minit="++", seed=42, missing="raise")
    except cluster.ClusterError as exc:
        msg = "empty dominant colour cluster, reduce --num"
        raise ValueError(msg) from exc
    order = np.argsort(np.bincount(labels, minlength=num))[::-1]
    sigma = MAX_RGB_DISTANCE * 0.1
    return [
        (
            f"dom{rank}",
            np.exp(-(np.linalg.norm(pixels - centers[i], axis=2) ** 2) / (2 * sigma**2)),
            tuple(int(c) for c in np.clip(np.round(centers[i]), 0, 255)),
        )
        for rank, i in enumerate(order, start=1)
    ]


def _check_num(image: Image.Image, num: int) -> None:
    """Bound the requested plate count before allocating the list of output names."""
    if type(num) is not int or not 1 <= num <= image.width * image.height:
        msg = "--num must be a positive integer no greater than the pixel count"
        raise ValueError(msg)


def separations(
    image: Image.Image,
    mode: str = "cmyk",
    *,
    colors: Sequence[ColorValue] = (),
    num: int = 5,
    gray: bool = False,
    alpha: bool = False,
    alphaneg: bool = False,
) -> dict[str, Image.Image]:
    """Split into plates: ``rgb``, ``cmyk``, ``dom`` (``num`` dominant colours) or ``sep`` (given colours).

    Plates are tinted (white to ink for CMYK); ``gray`` gives the density itself, ``alpha``
    or ``alphaneg`` puts the density, or its inverse, in the alpha channel.
    """
    if mode not in SEPARATION_MODES:
        msg = f"mode must be one of {SEPARATION_MODES}"
        raise ValueError(msg)
    if alpha and alphaneg:
        msg = "choose alpha or alphaneg, not both"
        raise ValueError(msg)
    rgb = to_8bit(image).convert("RGB")
    if mode == "dom":
        _check_num(rgb, num)
        if num > 1 and rgb.getcolors(num - 1) is not None:
            msg = "--num cannot exceed the number of distinct colours"
            raise ValueError(msg)
    pixels = np.asarray(rgb, dtype=np.float64)
    plates: dict[str, Image.Image] = {}
    for name, density, ink in _densities(pixels, mode, colors, num):
        level = np.clip(density * 255, 0, 255).astype(np.uint8)
        if alpha or alphaneg:
            tint = np.zeros((*level.shape, 3)) if gray else np.full((*level.shape, 3), ink)
            data = np.dstack((tint, 255 - level if alphaneg else level))
        elif gray:
            data = np.dstack((level,) * 3)
        elif mode == "cmyk":
            data = 255 * (1 - density[..., None]) + np.array(ink) * density[..., None]
        else:
            data = density[..., None] * np.array(ink)
        plates[name] = copy_metadata(image, Image.fromarray(np.clip(data, 0, 255).astype(np.uint8)))
    return plates


def halftone(
    *inputs: str,
    min_thickness: float = 0.0,
    max_thickness: float = 4.0,
    angle: float = 45.0,
    interval: float = 8.0,
    wave_height: float = 0.0,
    wave_width: float = 100.0,
    wave_radius: float = 0.0,
    invert: bool = False,
    bg: int = 0,
    fg: int = 255,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Line-screen halftone: line thickness follows brightness."""

    def transform(image: Image.Image) -> Image.Image:
        return halftone_image(
            image,
            min_thickness=min_thickness,
            max_thickness=max_thickness,
            angle=angle,
            interval=interval,
            wave_height=wave_height,
            wave_width=wave_width,
            wave_radius=wave_radius,
            invert=invert,
            bg=bg,
            fg=fg,
        )

    return run_batch(inputs, output, "halftone", transform, overwrite=overwrite, recursive=recursive)


def colsep(
    *inputs: str,
    mode: str = "cmyk",
    colors: str | Sequence[ColorValue] = (),
    num: int = 5,
    gray: bool = False,
    alpha: bool = False,
    alphaneg: bool = False,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Write colour separations as ``<stem>_<plate>.<ext>`` next to the input or into ``--output``."""
    targets = colors.split(",") if isinstance(colors, str) else [colors] if isinstance(colors, int) else list(colors)
    targets = [c for c in targets if c != ""]
    sources = expand_inputs(inputs, recursive=recursive, output=output)
    roots = inputs if recursive else ()
    names = []
    for source in sources:
        if mode == "dom":
            with Image.open(source) as image:
                _check_num(image, num)
        keeps_alpha = source.suffix.lower() in ALPHA_SUFFIXES
        ext = source.suffix if keeps_alpha or not (alpha or alphaneg) else ".png"
        folder = Path(output).expanduser() / relative_parent(source, roots) if output else source.parent
        names += [folder / f"{source.stem}_{plate}{ext}" for plate in plate_names(mode, targets, num)]
    remaining = iter(check_outputs(names, sources, root=output, overwrite=overwrite))
    written: list[str] = []
    for source in sources:
        plates = separations(
            load_image(source), mode, colors=targets, num=num, gray=gray, alpha=alpha, alphaneg=alphaneg
        )
        written += [
            str(save_image(plate, next(remaining), inputs=sources, overwrite=overwrite)) for plate in plates.values()
        ]
    return written
