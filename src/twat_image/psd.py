"""Build layered PSD files from images and list the layers of existing ones."""
# this_file: src/twat_image/psd.py

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from PIL import Image
from twat.common.files import atomic_output, check_output

from twat_image.files import expand_inputs, folder_images, load_image, require, scan_failed
from twat_image.pixels import to_8bit

LayerSpec = str | Sequence[object]
PSD_SUFFIXES = (".psd", ".psb")
JPEG_SUFFIXES = (".jpg", ".jpeg")
PSD_SIGNATURE = b"8BPS"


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
    target = Path(output) if output else Path(f"{Path(specs[0][0]).stem}-layers.psd")
    if target.suffix.lower() not in PSD_SUFFIXES:
        target = target.with_name(f"{target.name}.psd")
    sources = [spec[0] for spec in specs]
    check_output(target, sources, overwrite=overwrite)
    images: list[Image.Image] = [to_8bit(load_image(path)).convert("RGBA") for path in sources]
    width, height = canvas_size([image.size for image in images], size)
    document = psd_tools.PSDImage.new("RGBA", (width, height))
    for (path, opacity, x, y), image in zip(specs, images, strict=True):
        left = x + ((width - image.width) // 2 if center else 0)
        top = y + ((height - image.height) // 2 if center else 0)
        alpha = int(opacity * 255 / 100)
        document.create_pixel_layer(image, name=Path(path).stem, left=left, top=top, opacity=alpha)
    with atomic_output(target, inputs=sources, overwrite=overwrite) as temp:
        document.save(temp)
    return str(target)


def _has_layers(path: Path) -> bool:
    """Tell a PSD saved under a JPEG name from a real JPEG, which cannot hold layers."""
    if path.suffix.lower() not in JPEG_SUFFIXES:
        return True
    with path.open("rb") as file:
        if file.read(len(PSD_SIGNATURE)) == PSD_SIGNATURE:
            return True
    print(f"no layers in JPEG file: {path}", file=sys.stderr)
    return False


def psd_layers(*inputs: str, contains: str = "", jpegs: bool = False, recursive: bool = False) -> list[str]:
    """List top-level layers of PSD/PSB files or folders, optionally only names with ``--contains``.

    With ``--jpegs`` folder scans also look for PSD data in files named .jpg or .jpeg.
    A single unreadable file raises. Among several, bad files are reported on stderr, the rest
    are listed and the command exits with status 1.
    """
    psd_tools = require("psd_tools", "psd")
    suffixes = PSD_SUFFIXES + JPEG_SUFFIXES if jpegs else PSD_SUFFIXES
    files: list[Path] = []
    for item in inputs:
        path = Path(item).expanduser()
        if path.is_dir():
            files += sorted(folder_images(path, recursive=recursive, suffixes=suffixes))
        else:
            files.append(path)
    wanted = contains.lower()
    lines: list[str] = []
    for path in files:
        try:
            if jpegs and not _has_layers(path):
                continue
            names = [layer.name for layer in psd_tools.PSDImage.open(path)]
        except Exception as error:  # psd-tools raises many types for damaged files
            if len(files) == 1:
                raise
            print(f"cannot read layers: {path}: {error or type(error).__name__}", file=sys.stderr)
            scan_failed.set(True)
            continue
        lines += [f"{path}: {name}" for name in names if wanted in name.lower()]
    return lines
