"""Shared pixel conversion and metadata handling for image operations."""
# this_file: src/twat_image/pixels.py

from __future__ import annotations

import io

import numpy as np
from PIL import Image


def to_8bit(image: Image.Image) -> Image.Image:
    """Prepare grayscale samples and CMYK colours for eight-bit pixel operations."""
    if image.mode.startswith("I;16"):
        samples = np.asarray(image)
        gray = Image.fromarray(np.rint(samples / 257).astype(np.uint8))
        if "transparency" in image.info:
            gray.putalpha(Image.fromarray(np.where(samples == image.info["transparency"], 0, 255).astype(np.uint8)))
        return gray
    if image.mode == "P" and image.has_transparency_data:
        return image.convert("RGBA")
    if image.mode == "La":
        return image.convert("LA")
    if image.mode != "CMYK":
        return image
    profile = image.info.get("icc_profile")
    if not profile:
        msg = "CMYK conversion requires an embedded ICC profile"
        raise ValueError(msg)
    from PIL import ImageCms  # noqa: PLC0415

    try:
        converted = ImageCms.profileToProfile(
            image, io.BytesIO(profile), ImageCms.createProfile("sRGB"), outputMode="RGB"
        )
        if converted is not None:
            return converted
    except ImageCms.PyCMSError as exc:
        msg = "cannot convert CMYK using the embedded ICC profile"
        raise ValueError(msg) from exc
    msg = "CMYK conversion failed"
    raise ValueError(msg)


def is_opaque(image: Image.Image) -> bool:
    """Whether every pixel of the image is fully opaque."""
    return not image.has_transparency_data or image.convert("RGBA").getchannel("A").getextrema() == (255, 255)


def copy_metadata(source: Image.Image, result: Image.Image) -> Image.Image:
    """Keep resolution and compatible colour profiles without restoring EXIF orientation."""
    if "dpi" in source.info:
        result.info["dpi"] = source.info["dpi"]
    profile = source.info.get("icc_profile")
    if profile:
        if (
            source.mode == result.mode
            or {source.mode, result.mode} <= {"RGB", "RGBA", "P"}
            or Image.getmodebase(source.mode) == Image.getmodebase(result.mode) == "L"
        ):
            result.info["icc_profile"] = profile
        elif result.info.get("icc_profile") == profile:
            result.info.pop("icc_profile")
    return result
