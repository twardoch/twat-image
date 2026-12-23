"""Crop, pad, recanvas, border and quarter images."""
# this_file: src/twat_image/geometry.py

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from twat_image.files import (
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
from twat_image.pixels import is_opaque, to_8bit

STANDARD_RATIOS = ((2, 1), (16, 9), (3, 2), (1, 1), (2, 3), (9, 16), (1, 2))
INPAINT_FILLS = {"ns": "INPAINT_NS", "telea": "INPAINT_TELEA"}
INPAINT_RADIUS = 3
Box = tuple[int, int, int, int]


def parse_pair(value: str, *, allow_zero: bool = False) -> tuple[int, int]:
    """Parse ``W:H`` or ``WxH`` into two integers. Only crop sizes allow a zero axis."""
    match = re.fullmatch(r"(\d+)[x:](\d+)", str(value).strip())
    if not match or (not allow_zero and not all(int(part) for part in match.groups())):
        msg = f"expected W:H or WxH with positive integers, got {value!r}"
        raise ValueError(msg)
    return int(match[1]), int(match[2])


def crop_box(dimensions: tuple[int, int], *, size: str | None = None, ratio: str | None = None) -> Box:
    """Centered crop box for a pixel size or ratio; with neither, the nearest standard ratio."""
    width, height = dimensions
    if size:
        new_width, new_height = (
            min(a or b, b) for a, b in zip(parse_pair(size, allow_zero=True), dimensions, strict=True)
        )
    else:
        rw, rh = parse_pair(ratio) if ratio else min(STANDARD_RATIOS, key=lambda r: abs(width / height - r[0] / r[1]))
        if width * rh > height * rw:
            new_width, new_height = max(1, height * rw // rh), height
        else:
            new_width, new_height = width, max(1, width * rh // rw)
    left, top = (width - new_width) // 2, (height - new_height) // 2
    return (left, top, left + new_width, top + new_height)


def crop_image(image: Image.Image, left: int, top: int, right: int, bottom: int) -> Image.Image:
    """Crop an image using Pillow box coordinates."""
    if right <= left or bottom <= top:
        msg = "crop box must have positive width and height"
        raise ValueError(msg)
    return image.crop((left, top, right, bottom))


def outcrop_image(
    image: Image.Image,
    *,
    left: int = 0,
    top: int = 0,
    right: int = 0,
    bottom: int = 0,
    fill: ColorValue = (0, 0, 0, 0),
) -> Image.Image:
    """Expand the canvas around an image; the result is RGBA."""
    if min(left, top, right, bottom) < 0:
        msg = "outcrop margins must be non-negative"
        raise ValueError(msg)
    base = Image.new("RGBA", (image.width + left + right, image.height + top + bottom), coerce_color(fill))
    base.alpha_composite(to_8bit(image).convert("RGBA"), (left, top))
    return base


def pad_to_ratio(image: Image.Image, ratio: str, *, fill: ColorValue = "white") -> Image.Image:
    """Center the image on the smallest canvas of the given aspect ratio that holds it."""
    rw, rh = parse_pair(ratio)
    width = max(image.width, image.height * rw // rh)
    height = max(image.height, image.width * rh // rw)
    left, top = (width - image.width) // 2, (height - image.height) // 2
    return outcrop_image(
        image, left=left, top=top, right=width - image.width - left, bottom=height - image.height - top, fill=fill
    )


def _inpaint(canvas: Image.Image, box: Box, fill: str) -> Image.Image:
    """Continue the pixels inside ``box`` over the rest of an RGBA canvas with OpenCV."""
    cv2 = require("cv2", "scale")
    method = getattr(cv2, INPAINT_FILLS[fill])
    original = canvas.crop(box)
    # Premultiplied samples keep the black of transparent pixels from darkening the new area.
    samples = np.array(canvas.convert("RGBa"))
    mask = np.full(samples.shape[:2], 255, dtype=np.uint8)
    mask[box[1] : box[3], box[0] : box[2]] = 0
    color = cv2.inpaint(samples[..., :3].copy(), mask, INPAINT_RADIUS, method)
    if is_opaque(original):
        alpha = np.full_like(mask, 255)
    else:
        alpha = cv2.inpaint(samples[..., 3].copy(), mask, INPAINT_RADIUS, method)
    filled = np.dstack((np.minimum(color, alpha[..., None]), alpha))
    result = Image.frombytes("RGBa", canvas.size, filled.tobytes()).convert("RGBA")
    result.paste(original, box)
    return result


def _is_inpaint(fill: ColorValue) -> bool:
    return isinstance(fill, str) and fill.lower() in INPAINT_FILLS


def recanvas(
    image: Image.Image,
    *,
    width: int | None = None,
    height: int | None = None,
    center: bool = False,
    fill: ColorValue = "ns",
) -> Image.Image:
    """Set the canvas size, cropping or padding each axis; anchored top-left unless centered.

    ``fill`` is a color, ``transparent``, or an OpenCV inpainting method, ``ns`` or ``telea``,
    that continues the image into the new area. The result is RGBA.
    """
    width = image.width if width is None else width
    height = image.height if height is None else height
    if width <= 0 or height <= 0:
        msg = "width and height must be positive"
        raise ValueError(msg)
    x = int((width - image.width) / 2) if center else 0
    y = int((height - image.height) / 2) if center else 0
    inpaint = _is_inpaint(fill)
    canvas = Image.new("RGBA", (width, height), coerce_color("transparent" if inpaint else fill))
    source = to_8bit(image).convert("RGBA")
    canvas.alpha_composite(source, (max(x, 0), max(y, 0)), (max(-x, 0), max(-y, 0)))
    if inpaint and (width > image.width or height > image.height):
        box = (max(x, 0), max(y, 0), min(x + image.width, width), min(y + image.height, height))
        return _inpaint(canvas, box, str(fill).lower())
    return canvas


def add_border(image: Image.Image, *, thickness: int = 4, color: ColorValue = "444444") -> Image.Image:
    """Draw a border inside the image edges; the size does not change."""
    if thickness < 1:
        msg = "thickness must be at least 1"
        raise ValueError(msg)
    result = to_8bit(image).convert("RGBA")
    ImageDraw.Draw(result).rectangle(
        (0, 0, result.width - 1, result.height - 1), outline=coerce_color(color), width=thickness
    )
    return result


def quarters(image: Image.Image) -> list[Image.Image]:
    """Split into top-left, top-right, bottom-left, bottom-right; odd sizes round the first half up."""
    if min(image.size) < 2:
        msg = "image must be at least 2x2 to quarter"
        raise ValueError(msg)
    half_w, half_h = (image.width + 1) // 2, (image.height + 1) // 2
    return [
        image.crop((x, y, min(x + half_w, image.width), min(y + half_h, image.height)))
        for y in (0, half_h)
        for x in (0, half_w)
    ]


def crop(
    *inputs: str,
    box: tuple[int, ...] | None = None,
    size: str | None = None,
    ratio: str | None = None,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Crop by ``--box L,T,R,B``, centered ``--size WxH`` or ``--ratio W:H`` (default: nearest standard ratio)."""
    if box is not None and len(box) != 4:
        msg = "--box needs four numbers: left,top,right,bottom"
        raise ValueError(msg)

    def transform(image: Image.Image) -> Image.Image:
        return crop_image(image, *(box or crop_box(image.size, size=size, ratio=ratio)))

    return run_batch(inputs, output, "crop", transform, overwrite=overwrite, recursive=recursive)


def outcrop(
    *inputs: str,
    left: int = 0,
    top: int = 0,
    right: int = 0,
    bottom: int = 0,
    ratio: str | None = None,
    fill: ColorValue = "transparent",
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Grow the canvas by margins, or with ``--ratio`` pad to an aspect ratio. Writes PNG by default."""

    def transform(image: Image.Image) -> Image.Image:
        if ratio:
            return pad_to_ratio(image, ratio, fill=fill)
        return outcrop_image(image, left=left, top=top, right=right, bottom=bottom, fill=fill)

    return run_batch(
        inputs, output, "outcrop", transform, ext="png", overwrite=overwrite, recursive=recursive, alpha=True
    )


def resize_canvas(
    *inputs: str,
    width: int | None = None,
    height: int | None = None,
    center: bool = False,
    fill: ColorValue = "ns",
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Set the canvas to width x height without resampling, cropping or filling new space.

    ``--fill ns`` (default) or ``telea`` continues the image with OpenCV; ``transparent`` or a color is flat.
    """

    inpaint = _is_inpaint(fill)

    def transform(image: Image.Image) -> Image.Image:
        return recanvas(image, width=width, height=height, center=center, fill=fill)

    def preflight(sources: list[Path]) -> None:
        """Without OpenCV, fail before the first output if any image needs inpainting."""
        try:
            require("cv2", "scale")
        except ImportError:
            for image in map(load_image, sources):
                if (width or 0) > image.width or (height or 0) > image.height:
                    raise

    return run_batch(
        inputs,
        output,
        "canvas",
        transform,
        ext="png",
        overwrite=overwrite,
        recursive=recursive,
        alpha=None if inpaint else True,
        preflight=preflight if inpaint else None,
    )


def border(
    *inputs: str,
    thickness: int = 4,
    color: ColorValue = "444444",
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Draw a solid border inside each image."""

    def transform(image: Image.Image) -> Image.Image:
        return add_border(image, thickness=thickness, color=color)

    return run_batch(inputs, output, "border", transform, overwrite=overwrite, recursive=recursive)


def quart(
    *inputs: str, output: str | Path | None = None, overwrite: bool = False, recursive: bool = False
) -> list[str]:
    """Split each image into four PNG quarters named ``<stem>-1.png`` to ``-4``."""
    sources = expand_inputs(inputs, recursive=recursive, output=output)
    roots = inputs if recursive else ()
    targets = check_outputs(
        [
            (Path(output).expanduser() / relative_parent(src, roots) if output else src.parent) / f"{src.stem}-{n}.png"
            for src in sources
            for n in range(1, 5)
        ],
        sources,
        root=output,
        overwrite=overwrite,
    )
    written: list[str] = []
    remaining = iter(targets)
    for src in sources:
        for part in quarters(load_image(src)):
            written.append(str(save_image(part, next(remaining), inputs=sources, overwrite=overwrite)))
    return written
