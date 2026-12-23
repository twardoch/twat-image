"""Build layered PSD files from images and list the layers of existing ones."""
# this_file: src/twat_image/psd.py

from __future__ import annotations

import io
from collections.abc import Sequence
from pathlib import Path

from PIL import Image

from twat_image.files import check_free, expand_inputs, load_image, refuse_inputs, require, write_bytes
from twat_image.pixels import to_8bit

LayerSpec = str | Sequence[object]
PSD_SUFFIXES = (".psd", ".psb")


def parse_layer(value: LayerSpec) -> tuple[str, float, int, int]:
    """Parse ``path[,opacity%[,x[,y]]]`` (``;`` also separates); 255 counts as fully opaque."""
    if isinstance(value, str):
        parts = value.split(";" if ";" in value else ",")
    else:
        parts = [str(item) for item in value]
    path, opacity, x, y = [part.strip() for part in [*parts, "", "", ""][:4]]
    try:
        percent = float(opacity or 100)
        percent = 100.0 if percent == 255 else min(max(percent, 0.0), 100.0)
        return path, percent, int(x or 0), int(y or 0)
    except ValueError as exc:
        msg = f"bad layer {value!r}: expected path,opacity,x,y"
        raise ValueError(msg) from exc


def canvas_size(sizes: Sequence[tuple[int, int]], option: str | Sequence[int]) -> tuple[int, int]:
    """``first``, ``min``, ``max`` of the layer sizes, or explicit ``WxH`` or ``W;H``."""
    if option == "first":
        return sizes[0]
    if option in ("min", "max"):
        pick = min if option == "min" else max
        return pick(w for w, _ in sizes), pick(h for _, h in sizes)
    parts = option.replace("x", ",").replace(";", ",").split(",") if isinstance(option, str) else list(option)
    if len(parts) != 2 or min(int(part) for part in parts) <= 0:
        msg = f"size must be first, min, max or WxH, got {option!r}"
        raise ValueError(msg)
    return int(parts[0]), int(parts[1])


def psd_build(
    *layers: str,
    size: str | Sequence[int] = "first",
    center: bool = False,
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> str:
    """Stack images (bottom first) into an RGBA PSD. Each layer is ``path[,opacity,x,y]``."""
    specs = [parse_layer(layer) for layer in layers]
    if len(specs) == 1 and Path(specs[0][0]).is_dir():
        specs = [(str(path), 100.0, 0, 0) for path in expand_inputs([specs[0][0]], recursive=recursive)]
    if not specs:
        msg = "give at least one image"
        raise ValueError(msg)
    psd_tools = require("psd_tools", "psd")
    target = Path(str(output)) if output else Path(f"{Path(specs[0][0]).stem}-layers.psd")
    if target.suffix.lower() not in PSD_SUFFIXES:
        target = target.with_name(f"{target.name}.psd")
    refuse_inputs([target], [spec[0] for spec in specs])
    check_free(target, overwrite=overwrite)
    images: list[Image.Image] = [to_8bit(load_image(spec[0])).convert("RGBA") for spec in specs]
    width, height = canvas_size([image.size for image in images], size)
    document = psd_tools.PSDImage.new("RGBA", (width, height))
    for (path, opacity, x, y), image in zip(specs, images, strict=True):
        left = x + ((width - image.width) // 2 if center else 0)
        top = y + ((height - image.height) // 2 if center else 0)
        alpha = int(opacity * 255 / 100)
        document.create_pixel_layer(image, name=Path(path).stem, left=left, top=top, opacity=alpha)
    buffer = io.BytesIO()
    document.save(buffer)
    return str(write_bytes(buffer.getvalue(), target, overwrite=overwrite))


def psd_layers(*inputs: str, contains: str = "", recursive: bool = False) -> list[str]:
    """List top-level layers of PSD/PSB files or folders, optionally only names with ``--contains``."""
    psd_tools = require("psd_tools", "psd")
    files: list[Path] = []
    for item in inputs:
        path = Path(str(item)).expanduser()
        if path.is_dir():
            found = path.rglob("*") if recursive else path.iterdir()
            files += sorted(p for p in found if p.is_file() and p.suffix.lower() in PSD_SUFFIXES)
        else:
            files.append(path)
    wanted = str(contains).lower()
    return [
        f"{path}: {layer.name}"
        for path in files
        for layer in psd_tools.PSDImage.open(path)
        if wanted in layer.name.lower()
    ]
