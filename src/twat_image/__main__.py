# this_file: src/twat_image/__main__.py
"""CLI entry point for twat-image."""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial

from twat.common.cli import run_cli

from twat_image.__version__ import __version__
from twat_image.alpha import flatten, gray, matte
from twat_image.background import mask, rmbg, unibg
from twat_image.color import colormatch, normalize, repalette_files
from twat_image.dpi import dpi
from twat_image.files import scan_failed
from twat_image.genai import backends, edit, generate, models, query
from twat_image.geometry import border, crop, outcrop, quart, resize_canvas
from twat_image.gray2alpha import gray2alpha
from twat_image.operations import convert, info
from twat_image.optimize import optimize
from twat_image.printing import colsep, halftone
from twat_image.proxy import proxy_delta, proxy_merge, proxy_split
from twat_image.psd import psd_build, psd_layers
from twat_image.scale import scale
from twat_image.scanify import scanify
from twat_image.similarity import dedup, rename_match, sort
from twat_image.svg import svg_mono


def _version() -> str:
    """Print the installed version of twat-image."""
    return __version__


COMMANDS: dict[str, object] = {
    "version": _version,
    "info": info,
    "convert": convert,
    "scale": scale,
    "dpi": dpi,
    "crop": crop,
    "outcrop": outcrop,
    "recanvas": resize_canvas,
    "border": border,
    "quart": quart,
    "gray2alpha": gray2alpha,
    "gray": gray,
    "matte": matte,
    "flatten": flatten,
    "normalize": normalize,
    "repalette": repalette_files,
    "colormatch": colormatch,
    "halftone": halftone,
    "colsep": colsep,
    "scanify": scanify,
    "dedup": dedup,
    "sort": sort,
    "rename-match": rename_match,
    "optimize": optimize,
    "rmbg": rmbg,
    "mask": mask,
    "unibg": unibg,
    "psd-build": psd_build,
    "psd-layers": psd_layers,
    "svg-mono": svg_mono,
    "proxy-split": proxy_split,
    "proxy-delta": proxy_delta,
    "proxy-merge": proxy_merge,
    "generate": generate,
    "edit": edit,
    "backends": backends,
    "models": models,
    "query": query,
}


def _run(commands: object, *, name: str, argv: Sequence[str] | None = None) -> None:
    """Print results from readable folders before reporting an incomplete scan."""
    token = scan_failed.set(False)
    try:
        run_cli(commands, name=name, argv=argv)
        if scan_failed.get():
            raise SystemExit(1)
    finally:
        scan_failed.reset(token)


def main() -> None:
    """Run the twat-image CLI."""
    _run(COMMANDS, name="twat-image")


# cmd_crop, cmd_psd_build, ...: targets of [project.scripts]
for name, command in COMMANDS.items():
    globals()[f"cmd_{name.replace('-', '_')}"] = partial(_run, command, name=f"twat-image-{name}")


if __name__ == "__main__":
    main()
