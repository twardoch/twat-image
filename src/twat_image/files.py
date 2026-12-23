"""File handling shared by every verb: input expansion, output naming, safe saving."""
# this_file: src/twat_image/files.py

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Collection, Iterator, Sequence
from contextvars import ContextVar
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import IO

from PIL import Image, ImageColor, ImageOps, TiffImagePlugin
from twat.common.files import atomic_output, check_output

from twat_image.pixels import copy_metadata, is_opaque, to_8bit

ALPHA_SUFFIXES = (".png", ".webp", ".tif", ".tiff")
IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif"})
ALPHA_OUTPUT_ERROR = "alpha output requires PNG, WebP or TIFF"
JPEG_QUALITY = 95
scan_failed = ContextVar("scan_failed", default=False)

Inputs = Sequence[str | Path]
ColorValue = str | int | Sequence[int]


def coerce_color(value: ColorValue) -> tuple[int, int, int, int]:
    """Turn a colour (name, hex, int, tuple) into RGBA."""
    if isinstance(value, int):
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


def relative_parent(source: Path, roots: Inputs) -> Path:
    """Keep the directory below the first supplied folder that contains the file."""
    for item in roots:
        root = Path(item).expanduser()
        if source.parent.is_relative_to(root):
            relative = source.parent.relative_to(root)
            if ".." not in relative.parts:
                return relative
    return Path()


def folder_images(
    path: Path, *, recursive: bool, suffixes: Collection[str] = IMAGE_SUFFIXES, exclude: Path | None = None
) -> Iterator[Path]:
    """Scan real folders only. Path.walk lists directory symlinks among the file names."""
    if path.is_symlink():
        print(f"skipped symbolic link: {path}", file=sys.stderr)
        return
    if recursive and exclude and path.samefile(exclude):
        msg = "recursive output must differ from the input folder"
        raise ValueError(msg)

    def on_error(error: OSError) -> None:
        if not scanned_root:
            raise error
        print(f"Warning: skipped folder: {error}", file=sys.stderr)
        scan_failed.set(True)

    scanned_root = False
    for parent, directories, names in path.walk(on_error=on_error):
        scanned_root = True
        if recursive and exclude:
            directories[:] = [d for d in directories if not (parent / d).samefile(exclude)]
        for name in names:
            file = parent / name
            if file.is_symlink():
                print(f"skipped symbolic link: {file}", file=sys.stderr)
            elif file.suffix.lower() in suffixes and file.is_file():
                yield file
        if not recursive:
            break


def find_files(
    inputs: Inputs,
    *,
    recursive: bool = False,
    output: str | Path | None = None,
    suffixes: Collection[str] = IMAGE_SUFFIXES,
) -> list[Path]:
    """Expand files and folders into a list of files, each real file once."""
    paths: list[Path] = []
    destination = Path(output).expanduser() if output is not None else None
    exclude = destination if destination and destination.is_dir() else None
    for item in inputs:
        path = Path(item).expanduser()
        if path.is_dir():
            paths += sorted(folder_images(path, recursive=recursive, suffixes=suffixes, exclude=exclude))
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


def expand_inputs(inputs: Inputs, *, recursive: bool = False, output: str | Path | None = None) -> list[Path]:
    """Expand files and folders into a list of image files that Pillow can process."""
    sources = find_files(inputs, recursive=recursive, output=output)
    # A late animation must stop the batch before the first output is published.
    for source in sources:
        with Image.open(source) as image:
            require_supported(image)
    return sources


class UnsupportedSamplesError(ValueError):
    """Decoding or encoding would lose sample precision."""


def require_supported(image: Image.Image) -> None:
    """Reject extra frames and multichannel samples that Pillow would silently truncate."""
    if getattr(image, "n_frames", 1) > 1:
        msg = f"{getattr(image, 'filename', '')}: animated or multi-page images are unsupported"
        raise ValueError(msg)
    if image.mode in ("I", "F"):
        msg = "signed or 32-bit samples are unsupported"
        raise UnsupportedSamplesError(msg)
    if isinstance(image, TiffImagePlugin.TiffImageFile):
        # Planar TIFF decoder tiles name individual bands without their bit depth.
        tags = image.tag_v2
        depth = max(tags.get(258, (1,)))
        if tags.get(277, 1) > len(image.getbands()) or set(tags.get(339, (1,))) != {1} or depth > 16:
            msg = "unsupported TIFF samples"
            raise UnsupportedSamplesError(msg)
        high_depth = depth > 8
    else:
        high_depth = image.format == "PNG" and any(";16" in tile[3] for tile in getattr(image, "tile", ()))
    if high_depth and len(image.getbands()) > 1:
        msg = "Pillow cannot preserve 16-bit multichannel samples"
        raise UnsupportedSamplesError(msg)


def load_image(path: str | Path | IO[bytes]) -> Image.Image:
    """Read an image fully into memory, upright according to its EXIF orientation."""
    with Image.open(path) as image:
        require_supported(image)
        transpose = image.getexif().get(274) in (5, 6, 7, 8)
        upright = ImageOps.exif_transpose(image)
        if transpose and "dpi" in upright.info:
            upright.info["dpi"] = upright.info["dpi"][::-1]
        upright.format = image.format
        return upright


def save_image(
    image: Image.Image, path: str | Path, *, inputs: Inputs = (), overwrite: bool = False, **options: object
) -> Path:
    """Encode an image and publish it through the shared output guard."""
    require_supported(image)
    target = Path(path)
    fmt = str(options.pop("format", None) or Image.registered_extensions().get(target.suffix.lower(), ""))
    if not fmt:
        msg = f"unknown image extension: {target.name}"
        raise ValueError(msg)
    fmt = {"JPG": "JPEG", "TIF": "TIFF"}.get(fmt.upper(), fmt.upper())
    if (image.mode == "CMYK" and fmt not in ("JPEG", "TIFF")) or (
        image.mode.startswith("I;16") and fmt != "PNG" and (fmt != "TIFF" or image.has_transparency_data)
    ):
        image = copy_metadata(image, to_8bit(image))
    if fmt == "JPEG" and image.mode not in ("RGB", "L", "CMYK"):
        rgba = image.convert("RGBA")
        flat = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
        image = copy_metadata(image, flat)
    if fmt == "WEBP" and Image.getmodebase(image.mode) == "L":
        # Pillow encodes grayscale WebP as RGB or RGBA.
        options.setdefault("icc_profile", None)
    for key in ("icc_profile", "dpi"):
        if key in image.info:
            options.setdefault(key, image.info[key])
    if fmt == "JPEG":
        options.setdefault("quality", JPEG_QUALITY)
    with atomic_output(target, inputs=inputs, overwrite=overwrite) as temp:
        image.save(temp, format=fmt, **options)
    return target


def output_names(
    sources: Sequence[Path],
    output: str | Path | None,
    tag: str,
    *,
    ext: str | None = None,
    joiner: str = "-",
    roots: Inputs = (),
    alpha: bool = False,
) -> tuple[list[Path], Path | None]:
    """Return primary names and their output folder for a single combined preflight.

    ``output`` may be a file (single input only) or a folder; without it the result
    goes next to the input as ``<stem>-<tag>.<ext>``.
    """
    target = None if output is None else Path(output).expanduser()
    ext = f".{ext.lstrip('.')}" if ext else None
    if target and len(sources) == 1 and target.suffix.lower() in IMAGE_SUFFIXES and not target.is_dir():
        if alpha and target.suffix.lower() not in ALPHA_SUFFIXES:
            raise ValueError(ALPHA_OUTPUT_ERROR)
        outputs = [target]
        target = None
    elif target:
        outputs = [target / relative_parent(src, roots) / f"{src.stem}{ext or src.suffix}" for src in sources]
    else:
        outputs = [src.with_name(f"{src.stem}{joiner}{tag}{ext or src.suffix}") for src in sources]
    return outputs, target


def plan_outputs(
    sources: Sequence[Path],
    output: str | Path | None,
    tag: str,
    *,
    ext: str | None = None,
    overwrite: bool = False,
    joiner: str = "-",
    protect: Inputs = (),
    roots: Inputs = (),
    alpha: bool = False,
) -> list[Path]:
    """Name and check one output per input before writing anything."""
    outputs, root = output_names(sources, output, tag, ext=ext, joiner=joiner, roots=roots, alpha=alpha)
    return check_outputs(outputs, [*sources, *protect], overwrite=overwrite, root=root)


def check_outputs(
    outputs: list[Path],
    sources: Inputs,
    *,
    overwrite: bool = False,
    root: str | Path | None = None,
    inplace: bool = False,
) -> list[Path]:
    """Fail before writing anything if two results share a name or a file is in the way."""
    planned = [p.resolve() for p in outputs]
    folder = Path(root).expanduser().resolve() if root is not None else None
    new_names: set[str] = set()
    seen: set[tuple[int, int]] = set()
    for path, target in zip(outputs, planned, strict=True):
        if inplace and path in sources:
            check_output(path, [src for src in sources if src != path], overwrite=True)
        else:
            parent = path.parent.resolve()
            boundary = folder or parent
            if not parent.is_relative_to(boundary) or not target.parent.is_relative_to(boundary):
                msg = f"destination outside output folder: {path}"
                raise ValueError(msg)
            check_output(path, sources, overwrite=overwrite)
        if target.exists():
            info = target.stat()
            identity = (info.st_dev, info.st_ino)
            if identity in seen:
                msg = f"several results map to the same output file: {path}"
                raise ValueError(msg)
            seen.add(identity)
        else:
            name = str(target).casefold()
            if name in new_names:
                msg = "several inputs map to the same output name"
                raise ValueError(msg)
            new_names.add(name)
        for parent in path.parents:
            if os.path.lexists(parent):
                if not parent.is_dir():
                    raise NotADirectoryError(parent)
                break
    if any(str(parent).casefold() in new_names and not parent.exists() for p in planned for parent in p.parents):
        msg = "a planned output file is also an output folder"
        raise ValueError(msg)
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
    recursive: bool = False,
    alpha: bool | None = False,
    joiner: str = "-",
    preflight: Callable[[list[Path]], None] | None = None,
) -> list[str]:
    """Apply ``transform`` to every input image and return the written paths.

    ``alpha=None`` refuses formats without transparency only for results that are not fully opaque.
    ``preflight`` receives all sources before anything is written.
    """
    sources = expand_inputs(inputs, recursive=recursive, output=output)
    roots = inputs if recursive else ()
    outputs = plan_outputs(
        sources,
        output,
        tag,
        ext=ext,
        overwrite=overwrite,
        protect=protect,
        roots=roots,
        alpha=bool(alpha),
        joiner=joiner,
    )
    if preflight:
        preflight(sources)
    originals = [*sources, *protect]
    written = []
    for src, dst in zip(sources, outputs, strict=True):
        image = load_image(src)
        result = copy_metadata(image, transform(image))
        if alpha is None and dst.suffix.lower() not in ALPHA_SUFFIXES and not is_opaque(result):
            raise ValueError(ALPHA_OUTPUT_ERROR)
        written.append(str(save_image(result, dst, inputs=originals, overwrite=overwrite)))
    return written


def require(module: str, extra: str) -> ModuleType:
    """Import an optional dependency, naming the extra that provides it."""
    try:
        return import_module(module)
    except ImportError as exc:
        msg = f"{module} is not available; install it with: pip install 'twat-image[{extra}]'"
        raise ImportError(msg) from exc


def write_bytes(
    data: bytes, path: str | Path, *, inputs: Inputs = (), overwrite: bool = False, mode: int | None = None
) -> Path:
    """Publish pre-encoded image bytes using the same rules as save_image."""
    with atomic_output(path, inputs=inputs, overwrite=overwrite) as temp:
        if mode is not None and temp.stat().st_mode & 0o777 & ~mode:
            msg = "JPEG permissions would be wider than the original. Use a stricter umask."
            raise PermissionError(msg)
        temp.write_bytes(data)
    return Path(path)
