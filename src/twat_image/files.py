"""File handling shared by every verb: input expansion, output naming, safe saving."""
# this_file: src/twat_image/files.py

from __future__ import annotations

import os
import tempfile
from collections.abc import Callable, Sequence
from importlib import import_module
from pathlib import Path
from types import ModuleType

from PIL import Image, ImageColor, ImageOps

IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif"})
JPEG_QUALITY = 95

Inputs = Sequence[str | Path | int]
ColorValue = str | int | Sequence[int]


def coerce_color(value: ColorValue) -> tuple[int, int, int, int]:
    """Turn a colour as Fire delivers it (name, hex, int, tuple) into RGBA."""
    if isinstance(value, int):  # Fire reads "000000" or "112233" as an int
        value = f"#{value:06d}"
    rgb: Sequence[int]
    if isinstance(value, str):
        if value.lower() == "transparent":
            return (0, 0, 0, 0)
        try:
            rgb = ImageColor.getrgb(value)
        except ValueError:
            rgb = ImageColor.getrgb(f"#{value}")
    else:
        rgb = tuple(int(part) for part in value)
    if len(rgb) not in (3, 4) or not all(0 <= part <= 255 for part in rgb):
        msg = f"invalid color: {value!r}"
        raise ValueError(msg)
    return (rgb[0], rgb[1], rgb[2], rgb[3] if len(rgb) == 4 else 255)


def expand_inputs(inputs: Inputs, *, recursive: bool = False) -> list[Path]:
    """Expand files and folders into a list of image files, each real file once."""
    paths: list[Path] = []
    for item in inputs:
        path = Path(str(item)).expanduser()
        if path.is_dir():
            found = path.rglob("*") if recursive else path.iterdir()
            paths += sorted(p for p in found if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
        elif path.is_file():
            paths.append(path)
        else:
            msg = f"input not found: {path}"
            raise FileNotFoundError(msg)
    if not paths:
        msg = "no input images"
        raise ValueError(msg)
    # A file reached twice (or through a symlink) must not count as its own duplicate; keep the real one.
    unique: dict[Path, Path] = {}
    for path in paths:
        key = path.resolve()
        if key not in unique or unique[key].is_symlink():
            unique[key] = path
    return list(unique.values())


def load_image(path: str | Path) -> Image.Image:
    """Read an image fully into memory, upright according to its EXIF orientation."""
    with Image.open(path) as image:
        upright = ImageOps.exif_transpose(image)
        upright.format = image.format
        return upright


def check_free(path: Path, *, overwrite: bool) -> None:
    """Refuse to replace an existing file unless asked."""
    if path.exists() and not overwrite:
        msg = f"output exists: {path} (use --overwrite)"
        raise FileExistsError(msg)


def refuse_inputs(outputs: Sequence[str | Path], sources: Sequence[str | Path]) -> None:
    """Never write onto an input, even with overwrite: aliases, symlinks and hard links count."""
    originals = [source for source in map(Path, map(str, sources)) if source.exists()]
    for output in map(Path, map(str, outputs)):
        if output.exists() and any(os.path.samefile(output, source) for source in originals):
            msg = f"output {output} is an input file; choose another name"
            raise ValueError(msg)


def save_image(image: Image.Image, path: str | Path, *, overwrite: bool = False, **options: object) -> Path:
    """Write through a temporary file, then rename; never clobber without overwrite."""
    target = Path(path)
    check_free(target, overwrite=overwrite)
    fmt = str(options.pop("format", "") or Image.registered_extensions().get(target.suffix.lower(), ""))
    if not fmt:
        msg = f"unknown image extension: {target.name}"
        raise ValueError(msg)
    fmt = {"JPG": "JPEG", "TIF": "TIFF"}.get(fmt.upper(), fmt.upper())
    if fmt == "JPEG" and image.mode not in ("RGB", "L", "CMYK"):
        rgba = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    if fmt == "JPEG":
        options.setdefault("quality", JPEG_QUALITY)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=".twat-", suffix=target.suffix)
    os.close(handle)
    temp = Path(name)
    try:
        image.save(temp, format=fmt, **options)
        temp.chmod(0o644)
        check_free(target, overwrite=overwrite)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target


def plan_outputs(
    sources: Sequence[Path],
    output: str | Path | None,
    tag: str,
    *,
    ext: str | None = None,
    overwrite: bool = False,
    joiner: str = "-",
    protect: Sequence[str | Path] = (),
) -> list[Path]:
    """Name one output per input and fail before writing anything if any is unusable.

    ``output`` may be a file (single input only) or a folder; without it the result
    goes next to the input as ``<stem>-<tag>.<ext>``.
    """
    target = None if output is None else Path(str(output)).expanduser()
    ext = f".{ext.lstrip('.')}" if ext else None
    if target and len(sources) == 1 and target.suffix.lower() in IMAGE_SUFFIXES and not target.is_dir():
        outputs = [target]
    elif target:
        outputs = [target / f"{src.stem}{ext or src.suffix}" for src in sources]
    else:
        outputs = [src.with_name(f"{src.stem}{joiner}{tag}{ext or src.suffix}") for src in sources]
    return check_outputs(outputs, [*sources, *protect], overwrite=overwrite)


def check_outputs(outputs: list[Path], sources: Sequence[str | Path], *, overwrite: bool = False) -> list[Path]:
    """Fail before writing anything if two results share a name or a file is in the way."""
    if len({str(p).lower() for p in outputs}) != len(outputs):
        msg = "several inputs map to the same output name"
        raise ValueError(msg)
    refuse_inputs(outputs, sources)
    for path in outputs:
        check_free(path, overwrite=overwrite)
    return outputs


def run_batch(
    inputs: Inputs,
    output: str | Path | None,
    tag: str,
    transform: Callable[[Image.Image], Image.Image],
    *,
    ext: str | None = None,
    overwrite: bool = False,
    protect: Sequence[str | Path] = (),
) -> list[str]:
    """Apply ``transform`` to every input image and return the written paths."""
    sources = expand_inputs(inputs)
    outputs = plan_outputs(sources, output, tag, ext=ext, overwrite=overwrite, protect=protect)
    return [
        str(save_image(transform(load_image(src)), dst, overwrite=overwrite))
        for src, dst in zip(sources, outputs, strict=True)
    ]


def require(module: str, extra: str) -> ModuleType:
    """Import an optional dependency, naming the extra that provides it."""
    try:
        return import_module(module)
    except ImportError as exc:
        msg = f"{module} is not available; install it with: pip install 'twat-image[{extra}]'"
        raise ImportError(msg) from exc


def write_bytes(data: bytes, path: str | Path, *, overwrite: bool = False) -> Path:
    """Write bytes through a temporary file, then rename; never clobber without overwrite."""
    target = Path(path)
    check_free(target, overwrite=overwrite)
    target.parent.mkdir(parents=True, exist_ok=True)
    handle, name = tempfile.mkstemp(dir=target.parent, prefix=".twat-", suffix=target.suffix)
    temp = Path(name)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        temp.chmod(0o644)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)
    return target
