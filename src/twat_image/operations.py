"""Deterministic image operations for twat-image."""
# this_file: src/twat_image/operations.py

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from twat_image.alpha import alpha_from_diff
from twat_image.color import normalize_image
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


def convert_image(input_path: str | Path, output_path: str | Path, *, fmt: str | None = None) -> Path:
    """Convert an image file to another format using Pillow."""
    source = Path(input_path)
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as im:
        save_format = fmt or target.suffix.lstrip(".") or im.format
        im.save(target, format=save_format.upper() if save_format else None)
    return target


def read_image_metadata(path: str | Path) -> ImageMetadata:
    """Read image dimensions, format, mode, and perceptual fingerprint."""
    image_path = Path(path)
    with Image.open(image_path) as im:
        return ImageMetadata(
            path=image_path,
            width=im.width,
            height=im.height,
            mode=im.mode,
            format=im.format,
            fingerprint=image_fingerprint(im),
        )


__all__ = [
    "ImageMetadata",
    "alpha_from_diff",
    "convert_image",
    "crop_image",
    "find_duplicate_images",
    "image_fingerprint",
    "normalize_image",
    "outcrop_image",
    "read_image_metadata",
    "scale_image",
]
