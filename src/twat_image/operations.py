"""File metadata and format conversion; re-exports the older function names."""
# this_file: src/twat_image/operations.py

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from twat_image.alpha import alpha_from_diff
from twat_image.color import normalize_image
from twat_image.files import expand_inputs, load_image, plan_outputs, refuse_inputs, save_image
from twat_image.geometry import crop_image, outcrop_image
from twat_image.scale import scale_image
from twat_image.similarity import find_duplicate_images, image_fingerprint


@dataclass(frozen=True)
class ImageMetadata:
    """Small, stable metadata record for an image file."""

    path: Path
    width: int
    height: int
    mode: str
    format: str | None
    fingerprint: str


def read_image_metadata(path: str | Path) -> ImageMetadata:
    """Read image dimensions, format, mode, and perceptual fingerprint."""
    image_path = Path(path)
    with load_image(image_path) as im:
        return ImageMetadata(
            path=image_path,
            width=im.width,
            height=im.height,
            mode=im.mode,
            format=im.format,
            fingerprint=image_fingerprint(im),
        )


def convert_image(
    input_path: str | Path, output_path: str | Path, *, fmt: str | None = None, overwrite: bool = False
) -> Path:
    """Convert an image file to another format using Pillow."""
    target = Path(output_path)
    refuse_inputs([target], [input_path])
    if fmt:
        extensions = Image.registered_extensions()
        wanted = extensions.get(f".{fmt.lower().lstrip('.')}")
        if not wanted or (target.suffix and extensions.get(target.suffix.lower()) != wanted):
            msg = f"requested format {fmt!r} conflicts with output {target.name}"
            raise ValueError(msg)
        return save_image(load_image(input_path), target, overwrite=overwrite, format=wanted)
    return save_image(load_image(input_path), target, overwrite=overwrite)


def convert(
    *inputs: str,
    fmt: str | None = None,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Convert images: ``--fmt webp`` for many, or ``--output name.ext`` for one."""
    sources = expand_inputs(inputs, recursive=recursive, output=output)
    targets = plan_outputs(
        sources, output, "converted", ext=fmt, overwrite=overwrite, roots=inputs if recursive else ()
    )
    return [
        str(convert_image(src, dst, fmt=fmt, overwrite=overwrite)) for src, dst in zip(sources, targets, strict=True)
    ]


def info(path: str) -> dict[str, object]:
    """Print metadata and perceptual fingerprint for an image file."""
    meta = read_image_metadata(str(path))
    return {
        "path": str(meta.path),
        "width": meta.width,
        "height": meta.height,
        "mode": meta.mode,
        "format": meta.format,
        "fingerprint": meta.fingerprint,
    }


__all__ = [
    "ImageMetadata",
    "alpha_from_diff",
    "convert",
    "convert_image",
    "crop_image",
    "find_duplicate_images",
    "image_fingerprint",
    "info",
    "normalize_image",
    "outcrop_image",
    "read_image_metadata",
    "scale_image",
]
