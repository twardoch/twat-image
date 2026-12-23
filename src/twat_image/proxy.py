"""Edit a small proxy elsewhere, then transfer the change back to the full-size original."""
# this_file: src/twat_image/proxy.py

from __future__ import annotations

import shlex
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from twat_image.files import check_outputs, load_image, plan_outputs, run_batch, save_image
from twat_image.pixels import copy_metadata, to_8bit

# a delta image stores "no change" as 127
NEUTRAL = 127
Length = int | str | None


def proxy_size(size: tuple[int, int], width: Length, height: Length) -> tuple[int, int]:
    """Resolve pixels or ``"50%"``; a missing side keeps the aspect ratio."""

    def pixels(value: Length, full: int) -> int | None:
        if value is None:
            return None
        text = str(value).strip()
        try:
            if text.endswith("%"):
                percentage = float(text[:-1])
                number = int(full * percentage / 100) if 0 < percentage <= 1000 else 0
            else:
                number = int(text)
        except ValueError:
            number = 0
        if number <= 0:
            msg = f"invalid size {value!r}: use positive pixels or a percentage up to 1000%"
            raise ValueError(msg)
        return number

    w, h = pixels(width, size[0]), pixels(height, size[1])
    if w is None and h is None:
        msg = "give a size: --width and/or --height"
        raise ValueError(msg)
    w = w or max(1, round(size[0] * (h or 1) / size[1]))
    return w, h or max(1, round(size[1] * w / size[0]))


def _content_box(original: tuple[int, int], canvas: tuple[int, int]) -> tuple[int, int, int, int]:
    """Where the picture sits inside a letterboxed proxy canvas."""
    scale = min(canvas[0] / original[0], canvas[1] / original[1])
    width, height = max(1, int(original[0] * scale)), max(1, int(original[1] * scale))
    left, top = (canvas[0] - width) // 2, (canvas[1] - height) // 2
    return left, top, left + width, top + height


def make_proxy(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Fit the image into ``size``, padding with black where the aspect ratio differs."""
    left, top, right, bottom = _content_box(image.size, size)
    canvas = Image.new("RGB", size)
    canvas.paste(
        to_8bit(image).convert("RGB").resize((right - left, bottom - top), Image.Resampling.LANCZOS), (left, top)
    )
    return canvas


def _signed(image: Image.Image) -> np.ndarray:
    return np.asarray(to_8bit(image).convert("RGB"), dtype=np.int16)


def delta_image(original: Image.Image, processed: Image.Image) -> Image.Image:
    """Difference between the processed proxy and the untouched one, centred on 127."""
    delta = _signed(processed) - _signed(make_proxy(original, processed.size)) + NEUTRAL
    return Image.fromarray(np.clip(delta, 0, 255).astype(np.uint8))


def refine_image(original: Image.Image, processed: Image.Image) -> Image.Image:
    """What the 8-bit delta had to clip, as a second delta."""
    reached = np.clip(
        _signed(make_proxy(original, processed.size)) + _signed(delta_image(original, processed)) - NEUTRAL, 0, 255
    )
    return Image.fromarray(np.clip(_signed(processed) - reached + NEUTRAL, 0, 255).astype(np.uint8))


def _upscale(image: Image.Image, size: tuple[int, int], command: str | None) -> Image.Image:
    if not command:
        return image.resize(size, Image.Resampling.LANCZOS)
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in.png"), Path(folder, "out.png")
        image.save(source)
        argv = [part.replace("%i", str(source)).replace("%o", str(target)) for part in shlex.split(command)]
        subprocess.run(argv, check=True)
        return to_8bit(load_image(target)).convert("RGB").resize(size, Image.Resampling.LANCZOS)


def apply_delta(original: Image.Image, *deltas: Image.Image, command: str | None = None) -> Image.Image:
    """Upscale proxy-sized deltas and add them to the original."""
    if any(delta.size != deltas[0].size for delta in deltas[1:]):
        msg = "delta and refined images must be the same size"
        raise ValueError(msg)
    result = _signed(original)
    for delta in deltas:
        content = to_8bit(delta).convert("RGB").crop(_content_box(original.size, delta.size))
        result = result + _signed(_upscale(content, original.size, command)) - NEUTRAL
    return copy_metadata(original, Image.fromarray(np.clip(result, 0, 255).astype(np.uint8)))


def proxy_split(
    *inputs: str,
    width: Length = None,
    height: Length = None,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Write ``<stem>_proxy.png`` at ``--width``/``--height`` (pixels or percent)."""

    def transform(image: Image.Image) -> Image.Image:
        return make_proxy(image, proxy_size(image.size, width, height))

    return run_batch(
        inputs, output, "proxy", transform, ext="png", overwrite=overwrite, recursive=recursive, joiner="_"
    )


def proxy_delta(
    original: str,
    processed: str,
    *,
    width: Length = None,
    height: Length = None,
    refine: bool = False,
    output: str | Path | None = None,
    overwrite: bool = False,
) -> list[str]:
    """Write the change and optional residual. Give the split width or height to verify proxy size."""
    [target] = plan_outputs(
        [Path(str(original))], output, "delta", ext="png", overwrite=overwrite, joiner="_", protect=[processed]
    )
    residual = target.with_name(f"{target.stem}_refined.png")
    if refine:
        check_outputs([residual], [original, processed], overwrite=overwrite)
    full, edited = load_image(str(original)), load_image(str(processed))
    if width is not None or height is not None:
        expected = proxy_size(full.size, width, height)
        if edited.size != expected:
            msg = f"processed image size {edited.size} does not match proxy size {expected}"
            raise ValueError(msg)
    written = [str(save_image(delta_image(full, edited), target, overwrite=overwrite))]
    if refine:
        written.append(str(save_image(refine_image(full, edited), residual, overwrite=overwrite)))
    return written


def proxy_merge(
    original: str,
    delta: str,
    *,
    refined: str | None = None,
    command: str | None = None,
    output: str | Path | None = None,
    overwrite: bool = False,
) -> str:
    """Apply a delta to the original: ``<stem>_merged.png``.

    ``--command "tool %i %o"`` upscales the delta with an external program instead of Lanczos.
    """
    if command and not ("%i" in command and "%o" in command):
        msg = "--command needs both %i (input) and %o (output)"
        raise ValueError(msg)
    [target] = plan_outputs(
        [Path(str(original))],
        output,
        "merged",
        ext="png",
        overwrite=overwrite,
        joiner="_",
        protect=[path for path in (delta, refined) if path],
    )
    deltas = [load_image(str(path)) for path in (delta, refined) if path]
    result = apply_delta(load_image(str(original)), *deltas, command=command)
    return str(save_image(result, target, overwrite=overwrite))
