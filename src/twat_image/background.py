"""Subject masks from Apple Vision, and what to do with them."""
# this_file: src/twat_image/background.py

from __future__ import annotations

import io
import tempfile
from collections.abc import Callable
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from twat_image.files import ColorValue, coerce_color, expand_inputs, load_image, plan_outputs, require, save_image


def vision_mask(image: Image.Image) -> Image.Image:
    """Foreground mask of ``image`` from Apple's Vision framework (macOS 14+, on device)."""
    vision, appkit, quartz = (require(name, "macos") for name in ("Vision", "AppKit", "Quartz"))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, "input.png")
        image.save(path)
        loaded = appkit.NSImage.alloc().initWithContentsOfFile_(str(path))
        cg_image = loaded.CGImageForProposedRect_context_hints_(None, None, None)[0]
        request = vision.VNGenerateForegroundInstanceMaskRequest.alloc().init()
        handler = vision.VNImageRequestHandler.alloc().initWithCGImage_options_(cg_image, {})
        success, error = handler.performRequests_error_([request], None)
        if not success or not request.results():
            msg = f"Vision found no subject: {error or 'no mask returned'}"
            raise RuntimeError(msg)
        result = request.results()[0]
        buffer = result.generateScaledMaskForImageForInstances_fromRequestHandler_error_(
            result.allInstances(), handler, None
        )
        buffer = buffer[0] if isinstance(buffer, tuple) else buffer
        ci_image = quartz.CIImage.imageWithCVPixelBuffer_(buffer)
        context = quartz.CIContext.contextWithOptions_(None)
        cg_mask = context.createCGImage_fromRect_(ci_image, ci_image.extent())
        bitmap = appkit.NSBitmapImageRep.alloc().initWithCGImage_(cg_mask)
        png = bitmap.representationUsingType_properties_(appkit.NSBitmapImageFileTypePNG, None)
    mask = Image.open(io.BytesIO(bytes(png))).convert("L")
    return mask if mask.size == image.size else mask.resize(image.size, Image.Resampling.LANCZOS)


def adjust_mask(mask: Image.Image, *, grow: int = 0, blur: int = 0) -> Image.Image:
    """Dilate (positive) or erode (negative) by ``grow`` pixels, then soften by ``blur``."""
    for _ in range(abs(grow)):
        mask = mask.filter(ImageFilter.MaxFilter(3) if grow > 0 else ImageFilter.MinFilter(3))
    return mask.filter(ImageFilter.GaussianBlur(blur)) if blur > 0 else mask


def cut_out(image: Image.Image, mask: Image.Image) -> Image.Image:
    """Use the mask as the alpha channel."""
    result = image.convert("RGBA")
    result.putalpha(mask)
    return result


def unify_background(
    image: Image.Image,
    mask: Image.Image,
    *,
    color: ColorValue | None = None,
    strength: float = 75,
    keep: Image.Image | None = None,
) -> Image.Image:
    """Even out the background (mask below 128) towards ``color``, by default its own mean.

    ``strength`` percent of the background pixels closest to the target become the
    target; the rest are blended by the same amount. ``keep`` protects the subject.
    """
    pixels = np.asarray(image.convert("RGB"), dtype=np.float64)
    behind = np.asarray(mask) < 128
    result = pixels.copy()
    if behind.any():
        chosen = pixels[behind]
        target = chosen.mean(axis=0) if color is None else np.array(coerce_color(color)[:3], dtype=np.float64)
        distance = np.linalg.norm(chosen - target, axis=1)
        near = distance <= np.percentile(distance, strength)
        blend = strength / 100
        result[behind] = np.where(near[:, None], target, chosen * (1 - blend) + target * blend)
    if keep is not None:
        alpha = np.asarray(keep, dtype=np.float64)[..., None] / 255
        result = pixels * alpha + result * (1 - alpha)
    return Image.fromarray(np.clip(np.round(result), 0, 255).astype(np.uint8))


def _apply(
    inputs: tuple[str, ...],
    render: Callable[[Image.Image, Image.Image], Image.Image],
    *,
    output: str | Path | None,
    overwrite: bool,
    tag: str,
    ext: str | None,
) -> list[str]:
    sources = expand_inputs(inputs)
    targets = plan_outputs(sources, output, tag, ext=ext, overwrite=overwrite, joiner="_")
    written = []
    for source, target in zip(sources, targets, strict=True):
        image = load_image(source)
        written.append(str(save_image(render(image, vision_mask(image)), target, overwrite=overwrite)))
    return written


def rmbg(
    *inputs: str, grow: int = 0, blur: int = 0, output: str | Path | None = None, overwrite: bool = False
) -> list[str]:
    """Remove the background (macOS): write ``<stem>_rmbg.png`` with transparency."""

    def render(image: Image.Image, mask: Image.Image) -> Image.Image:
        return cut_out(image, adjust_mask(mask, grow=grow, blur=blur))

    return _apply(inputs, render, output=output, overwrite=overwrite, tag="rmbg", ext="png")


def mask(
    *inputs: str, grow: int = 0, blur: int = 0, output: str | Path | None = None, overwrite: bool = False
) -> list[str]:
    """Save the subject mask (macOS) as a grayscale PNG."""

    def render(image: Image.Image, found: Image.Image) -> Image.Image:
        return adjust_mask(found, grow=grow, blur=blur)

    return _apply(inputs, render, output=output, overwrite=overwrite, tag="mask", ext="png")


def unibg(
    *inputs: str,
    color: ColorValue | None = None,
    strength: float = 75,
    grow: int = 0,
    blur: int = 0,
    keep_foreground: bool = False,
    output: str | Path | None = None,
    overwrite: bool = False,
) -> list[str]:
    """Make the background uniform (macOS) without cutting the subject out."""

    def render(image: Image.Image, found: Image.Image) -> Image.Image:
        adjusted = adjust_mask(found, grow=grow, blur=blur)
        return unify_background(
            image, adjusted, color=color, strength=strength, keep=found if keep_foreground else None
        )

    return _apply(inputs, render, output=output, overwrite=overwrite, tag="unibg", ext=None)
