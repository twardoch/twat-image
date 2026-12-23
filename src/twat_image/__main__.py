# this_file: src/twat_image/__main__.py
"""Fire CLI entry point for twat-image."""

from __future__ import annotations

from pathlib import Path

import fire
from PIL import Image

from twat_image.__version__ import __version__
from twat_image.alpha import flatten, gray, matte
from twat_image.background import mask, rmbg, unibg
from twat_image.color import colormatch, normalize, repalette_files
from twat_image.dpi import dpi
from twat_image.geometry import border, crop, outcrop, quart, resize_canvas
from twat_image.gray2alpha import gray2alpha
from twat_image.operations import (
    convert_image,
    read_image_metadata,
)

from twat_image.optimize import optimize
from twat_image.printing import colsep, halftone
from twat_image.proxy import proxy_delta, proxy_merge, proxy_split
from twat_image.psd import psd_build, psd_layers
from twat_image.scale import scale
from twat_image.scanify import scanify
from twat_image.similarity import dedup, rename_match, sort


def _version() -> str:
    """Print the installed version of twat-image."""
    return __version__


def _info(path: str) -> dict:
    """Print metadata and perceptual fingerprint for an image file."""
    meta = read_image_metadata(Path(path))
    return {
        "path": str(meta.path),
        "width": meta.width,
        "height": meta.height,
        "mode": meta.mode,
        "format": meta.format,
        "fingerprint": meta.fingerprint,
    }


def _convert(input_path: str, output_path: str, *, fmt: str | None = None) -> None:
    """Convert an image file to another format."""
    convert_image(Path(input_path), Path(output_path), fmt=fmt)


# Genai functions use lazy imports — twat_genai is an optional dependency.
def _genai_generate(prompt: str, *, output_dir: str = "generated_images") -> None:
    """Generate an image via the configured twat_genai backend."""
    from twat_image.genai import generate_image  # noqa: PLC0415

    generate_image(prompt, output_dir=output_dir)


def _genai_edit(prompt: str, input_image: str, *, output_dir: str = "generated_images") -> None:
    """Edit an existing image via twat_genai image-to-image support."""
    from twat_image.genai import edit_image  # noqa: PLC0415

    edit_image(prompt, input_image, output_dir=output_dir)


GENAI_COMMANDS: dict[str, object] = {
    "generate": _genai_generate,
    "edit": _genai_edit,
}

# Explicit allow-list; never fire.Fire(module).
COMMANDS: dict[str, object] = {
    "version": _version,
    "gray2alpha": gray2alpha,
    "info": _info,
    "scale": scale,
    "dpi": dpi,
    "proxy-split": proxy_split,
    "proxy-delta": proxy_delta,
    "proxy-merge": proxy_merge,
    "psd-build": psd_build,
    "psd-layers": psd_layers,
    "rmbg": rmbg,
    "mask": mask,
    "unibg": unibg,
    "optimize": optimize,
    "dedup": dedup,
    "sort": sort,
    "rename-match": rename_match,
    "scanify": scanify,
    "halftone": halftone,
    "colsep": colsep,
    "gray": gray,
    "matte": matte,
    "flatten": flatten,
    "crop": crop,
    "outcrop": outcrop,
    "recanvas": resize_canvas,
    "border": border,
    "quart": quart,
    "normalize": normalize,
    "repalette": repalette_files,
    "colormatch": colormatch,
    "convert": _convert,
    "genai": GENAI_COMMANDS,
}


def main() -> None:
    """Run the twat-image CLI."""
    fire.Fire(COMMANDS, name="twat-image")


# Dashed-entry helpers — one per leaf and per group.
def cmd_version() -> None:
    """Entry point for twat-image-version."""
    fire.Fire(_version, name="twat-image-version")


def cmd_gray2alpha() -> None:
    """Entry point for twat-image-gray2alpha."""
    fire.Fire(gray2alpha, name="twat-image-gray2alpha")


def cmd_info() -> None:
    """Entry point for twat-image-info."""
    fire.Fire(_info, name="twat-image-info")


def cmd_scale() -> None:
    """Entry point for twat-image-scale."""
    fire.Fire(scale, name="twat-image-scale")


def cmd_crop() -> None:
    """Entry point for twat-image-crop."""
    fire.Fire(crop, name="twat-image-crop")


def cmd_outcrop() -> None:
    """Entry point for twat-image-outcrop."""
    fire.Fire(outcrop, name="twat-image-outcrop")


def cmd_recanvas() -> None:
    """Entry point for twat-image-recanvas."""
    fire.Fire(resize_canvas, name="twat-image-recanvas")


def cmd_border() -> None:
    """Entry point for twat-image-border."""
    fire.Fire(border, name="twat-image-border")


def cmd_quart() -> None:
    """Entry point for twat-image-quart."""
    fire.Fire(quart, name="twat-image-quart")


def cmd_dpi() -> None:
    """Entry point for twat-image-dpi."""
    fire.Fire(dpi, name="twat-image-dpi")


def cmd_gray() -> None:
    """Entry point for twat-image-gray."""
    fire.Fire(gray, name="twat-image-gray")


def cmd_matte() -> None:
    """Entry point for twat-image-matte."""
    fire.Fire(matte, name="twat-image-matte")


def cmd_flatten() -> None:
    """Entry point for twat-image-flatten."""
    fire.Fire(flatten, name="twat-image-flatten")


def cmd_repalette() -> None:
    """Entry point for twat-image-repalette."""
    fire.Fire(repalette_files, name="twat-image-repalette")


def cmd_colormatch() -> None:
    """Entry point for twat-image-colormatch."""
    fire.Fire(colormatch, name="twat-image-colormatch")


def cmd_halftone() -> None:
    """Entry point for twat-image-halftone."""
    fire.Fire(halftone, name="twat-image-halftone")


def cmd_colsep() -> None:
    """Entry point for twat-image-colsep."""
    fire.Fire(colsep, name="twat-image-colsep")


def cmd_scanify() -> None:
    """Entry point for twat-image-scanify."""
    fire.Fire(scanify, name="twat-image-scanify")


def cmd_dedup() -> None:
    """Entry point for twat-image-dedup."""
    fire.Fire(dedup, name="twat-image-dedup")


def cmd_sort() -> None:
    """Entry point for twat-image-sort."""
    fire.Fire(sort, name="twat-image-sort")


def cmd_rename_match() -> None:
    """Entry point for twat-image-rename-match."""
    fire.Fire(rename_match, name="twat-image-rename-match")


def cmd_optimize() -> None:
    """Entry point for twat-image-optimize."""
    fire.Fire(optimize, name="twat-image-optimize")


def cmd_rmbg() -> None:
    """Entry point for twat-image-rmbg."""
    fire.Fire(rmbg, name="twat-image-rmbg")


def cmd_mask() -> None:
    """Entry point for twat-image-mask."""
    fire.Fire(mask, name="twat-image-mask")


def cmd_unibg() -> None:
    """Entry point for twat-image-unibg."""
    fire.Fire(unibg, name="twat-image-unibg")


def cmd_psd_build() -> None:
    """Entry point for twat-image-psd-build."""
    fire.Fire(psd_build, name="twat-image-psd-build")


def cmd_psd_layers() -> None:
    """Entry point for twat-image-psd-layers."""
    fire.Fire(psd_layers, name="twat-image-psd-layers")


def cmd_proxy_split() -> None:
    """Entry point for twat-image-proxy-split."""
    fire.Fire(proxy_split, name="twat-image-proxy-split")


def cmd_proxy_delta() -> None:
    """Entry point for twat-image-proxy-delta."""
    fire.Fire(proxy_delta, name="twat-image-proxy-delta")


def cmd_proxy_merge() -> None:
    """Entry point for twat-image-proxy-merge."""
    fire.Fire(proxy_merge, name="twat-image-proxy-merge")


def cmd_normalize() -> None:
    """Entry point for twat-image-normalize."""
    fire.Fire(normalize, name="twat-image-normalize")


def cmd_convert() -> None:
    """Entry point for twat-image-convert."""
    fire.Fire(_convert, name="twat-image-convert")


def cmd_genai() -> None:
    """Entry point for twat-image-genai."""
    fire.Fire(GENAI_COMMANDS, name="twat-image-genai")


if __name__ == "__main__":
    main()
