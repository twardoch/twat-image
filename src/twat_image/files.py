"""File handling shared by every verb: input expansion, output naming, safe saving."""
# this_file: src/twat_image/files.py

from __future__ import annotations

import os
import stat
import uuid
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from importlib import import_module
from pathlib import Path
from types import ModuleType
from typing import IO

from PIL import Image, ImageColor, ImageOps

from twat_image.pixels import copy_metadata, to_8bit

ALPHA_SUFFIXES = (".png", ".webp", ".tif", ".tiff")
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


def relative_parent(source: Path, roots: Inputs) -> Path:
    """Keep the directory below the first supplied folder that contains the file."""
    for item in roots:
        root = Path(str(item)).expanduser()
        if source.parent.is_relative_to(root):
            relative = source.parent.relative_to(root)
            if ".." not in relative.parts:
                return relative
    return Path()


def _folder_images(path: Path, *, recursive: bool, exclude: Path | None) -> Iterator[Path]:
    for parent, directories, names in path.walk():
        if recursive and exclude:
            directories[:] = [d for d in directories if not (parent / d).samefile(exclude)]
        for name in names:
            file = parent / name
            if file.suffix.lower() not in IMAGE_SUFFIXES or not file.is_file():
                continue
            if exclude and file.is_symlink() and any(p.samefile(exclude) for p in file.resolve().parents):
                continue
            yield file
        if not recursive:
            break


def expand_inputs(inputs: Inputs, *, recursive: bool = False, output: str | Path | None = None) -> list[Path]:
    """Expand files and folders into a list of image files, each real file once."""
    paths: list[Path] = []
    destination = Path(str(output)).expanduser() if output is not None else None
    exclude = destination if destination and destination.is_dir() else None
    for item in inputs:
        path = Path(str(item)).expanduser()
        if path.is_dir():
            if recursive and exclude and path.samefile(exclude):
                msg = "recursive output must differ from the input folder"
                raise ValueError(msg)
            paths += sorted(_folder_images(path, recursive=recursive, exclude=exclude))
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
    # A late animation must stop the batch before the first output is published.
    for source in unique.values():
        with Image.open(source) as image:
            require_supported(image)
    return list(unique.values())


def require_supported(image: Image.Image) -> None:
    """Reject extra frames and multichannel samples that Pillow would silently truncate."""
    if getattr(image, "n_frames", 1) > 1:
        msg = f"{getattr(image, 'filename', '')}: animated or multi-page images are unsupported"
        raise ValueError(msg)
    # Inspect the decoder before load() clears its raw sample format.
    if image.format in ("PNG", "TIFF") and len(image.getbands()) > 1:
        for tile in getattr(image, "tile", ()):
            raw = tile[3] if isinstance(tile[3], str) else tile[3][0]
            if ";16" in raw:
                msg = "Pillow cannot preserve 16-bit multichannel samples"
                raise ValueError(msg)


def load_image(path: str | Path | IO[bytes]) -> Image.Image:
    """Read an image fully into memory, upright according to its EXIF orientation."""
    with Image.open(path) as image:
        require_supported(image)
        upright = ImageOps.exif_transpose(image)
        upright.format = image.format
        return upright


def check_free(path: Path, *, overwrite: bool) -> None:
    """Refuse to replace an existing file unless asked."""
    if path.is_dir():
        raise IsADirectoryError(path)
    if os.path.lexists(path) and not overwrite:
        msg = f"output exists: {path} (use --overwrite)"
        raise FileExistsError(msg)


def refuse_inputs(outputs: Sequence[str | Path], sources: Sequence[str | Path]) -> None:
    """Never write onto an input, even with overwrite: aliases, symlinks and hard links count."""
    originals = [source for source in map(Path, map(str, sources)) if source.exists()]
    for output in map(Path, map(str, outputs)):
        if output.exists() and any(os.path.samefile(output, source) for source in originals):
            msg = f"output {output} is an input file; choose another name"
            raise ValueError(msg)


@contextmanager
def _publication(target: Path, *, overwrite: bool, mode: int | None = None) -> Iterator[Path]:
    """Publish a complete file. Linking atomically refuses even a late directory entry."""
    check_free(target, overwrite=overwrite)
    target.parent.mkdir(parents=True, exist_ok=True)
    previous = stat.S_IMODE(target.stat().st_mode) if overwrite and target.is_file() else None
    temp = target.with_name(f".twat-{uuid.uuid4().hex}{target.suffix}")
    fd = os.open(
        temp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600 if previous is not None else (0o666 if mode is None else mode)
    )
    try:
        os.close(fd)
        yield temp
        if previous is not None:
            temp.chmod(previous)
        if overwrite:
            temp.replace(target)
        else:
            os.link(temp, target)
    finally:
        temp.unlink(missing_ok=True)


def save_image(image: Image.Image, path: str | Path, *, overwrite: bool = False, **options: object) -> Path:
    """Write through a temporary file, then rename; never clobber without overwrite."""
    target = Path(path)
    fmt = str(options.pop("format", "") or Image.registered_extensions().get(target.suffix.lower(), ""))
    if not fmt:
        msg = f"unknown image extension: {target.name}"
        raise ValueError(msg)
    fmt = {"JPG": "JPEG", "TIF": "TIFF"}.get(fmt.upper(), fmt.upper())
    if (image.mode == "CMYK" and fmt not in ("JPEG", "TIFF")) or (
        image.mode.startswith("I;16") and fmt not in ("PNG", "TIFF")
    ):
        image = copy_metadata(image, to_8bit(image))
    for key in ("icc_profile", "dpi"):
        if key in image.info:
            options.setdefault(key, image.info[key])
    if fmt == "JPEG" and image.mode not in ("RGB", "L", "CMYK"):
        rgba = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba).convert("RGB")
    if fmt == "JPEG":
        options.setdefault("quality", JPEG_QUALITY)
    with _publication(target, overwrite=overwrite) as temp:
        image.save(temp, format=fmt, **options)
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
    roots: Inputs = (),
    alpha: bool = False,
) -> list[Path]:
    """Name one output per input and fail before writing anything if any is unusable.

    ``output`` may be a file (single input only) or a folder; without it the result
    goes next to the input as ``<stem>-<tag>.<ext>``.
    """
    target = None if output is None else Path(str(output)).expanduser()
    ext = f".{ext.lstrip('.')}" if ext else None
    if target and len(sources) == 1 and target.suffix.lower() in IMAGE_SUFFIXES and not target.is_dir():
        if alpha and target.suffix.lower() not in ALPHA_SUFFIXES:
            msg = "alpha output requires PNG, WebP or TIFF"
            raise ValueError(msg)
        outputs = [target]
    elif target:
        outputs = [target / relative_parent(src, roots) / f"{src.stem}{ext or src.suffix}" for src in sources]
    else:
        outputs = [src.with_name(f"{src.stem}{joiner}{tag}{ext or src.suffix}") for src in sources]
    return check_outputs(outputs, [*sources, *protect], overwrite=overwrite)


def check_outputs(outputs: list[Path], sources: Sequence[str | Path], *, overwrite: bool = False) -> list[Path]:
    """Fail before writing anything if two results share a name or a file is in the way."""
    planned = [p.parent.resolve() / p.name for p in outputs]
    names = {str(p).casefold() for p in planned}
    if len(names) != len(outputs):
        msg = "several inputs map to the same output name"
        raise ValueError(msg)
    if any(str(parent).casefold() in names for p in planned for parent in p.parents):
        msg = "a planned output file is also an output folder"
        raise ValueError(msg)
    refuse_inputs(outputs, sources)
    for path in outputs:
        check_free(path, overwrite=overwrite)
        for parent in path.parents:
            if os.path.lexists(parent):
                if not parent.is_dir():
                    raise NotADirectoryError(parent)
                break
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
    alpha: bool = False,
    joiner: str = "-",
) -> list[str]:
    """Apply ``transform`` to every input image and return the written paths."""
    sources = expand_inputs(inputs, recursive=recursive, output=output)
    outputs = plan_outputs(
        sources,
        output,
        tag,
        ext=ext,
        overwrite=overwrite,
        protect=protect,
        roots=inputs if recursive else (),
        alpha=alpha,
        joiner=joiner,
    )
    written = []
    for src, dst in zip(sources, outputs, strict=True):
        image = load_image(src)
        result = copy_metadata(image, transform(image))
        written.append(str(save_image(result, dst, overwrite=overwrite)))
    return written


def require(module: str, extra: str) -> ModuleType:
    """Import an optional dependency, naming the extra that provides it."""
    try:
        return import_module(module)
    except ImportError as exc:
        msg = f"{module} is not available; install it with: pip install 'twat-image[{extra}]'"
        raise ImportError(msg) from exc


def write_bytes(data: bytes, path: str | Path, *, overwrite: bool = False, mode: int | None = None) -> Path:
    """Publish pre-encoded image bytes using the same rules as save_image."""
    target = Path(path)
    with _publication(target, overwrite=overwrite, mode=mode) as temp:
        temp.write_bytes(data)
    return target
