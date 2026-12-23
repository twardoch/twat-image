"""Read and set DPI metadata without resampling."""
# this_file: src/twat_image/dpi.py

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from PIL import Image
from twat.common.files import check_output

from twat_image.files import expand_inputs, plan_outputs, require_supported, save_image

DEFAULT_DPI = 72
DPI_FORMATS = frozenset({"JPEG", "PNG", "TIFF", "BMP"})


@contextmanager
def _open_capable(path: Path) -> Iterator[Image.Image]:
    with Image.open(path) as image:
        require_supported(image)
        if image.format not in DPI_FORMATS:
            msg = f"{path.name}: this format has no DPI metadata; use {', '.join(sorted(DPI_FORMATS))}"
            raise ValueError(msg)
        image.load()
        yield image


def get_dpi(path: str | Path) -> tuple[float, float] | None:
    """Return the stored DPI, or None when the file has none."""
    with _open_capable(Path(path)) as image:
        stored = image.info.get("dpi")
    return None if stored is None else (float(stored[0]), float(stored[1]))


def set_dpi(source: str | Path, target: str | Path, value: float, *, overwrite: bool = False) -> Path:
    """Copy an image with new DPI, keeping the ICC profile and the JPEG/TIFF compression."""
    if value <= 0:
        msg = "dpi must be positive"
        raise ValueError(msg)
    check_output(target, [source], overwrite=overwrite)
    with _open_capable(Path(source)) as image:
        options: dict[str, object] = {"format": image.format, "dpi": (float(value), float(value))}
        if image.format in ("JPEG", "PNG"):
            exif = image.getexif()
            exif[282] = exif[283] = float(value)
            exif[296] = 2  # inches
            options["exif"] = exif.tobytes()
        if image.format == "JPEG":
            options["quality"] = "keep"
        elif image.format == "TIFF" and "compression" in image.info:
            options["compression"] = image.info["compression"]
        return save_image(image, target, inputs=[source], overwrite=overwrite, **options)


def dpi(
    *inputs: str,
    set: float | None = None,  # noqa: A002 - the CLI flag is --set
    output: str | Path | None = None,
    overwrite: bool = False,
    recursive: bool = False,
) -> list[str]:
    """Report DPI, or with ``--set N`` write copies carrying that DPI."""
    sources = expand_inputs(inputs, recursive=recursive, output=output)
    if set is None:
        report = []
        for src in sources:
            found = get_dpi(src)
            x, y = found or (DEFAULT_DPI, DEFAULT_DPI)
            report.append(f"{src}: {x:g} x {y:g}{'' if found else ' (unset)'}")
        return report
    targets = plan_outputs(sources, output, "dpi", overwrite=overwrite, roots=inputs if recursive else ())
    return [str(set_dpi(src, dst, set, overwrite=overwrite)) for src, dst in zip(sources, targets, strict=True)]
