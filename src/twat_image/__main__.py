# this_file: src/twat_image/__main__.py
"""Fire CLI entry point for twat-image."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable
from typing import Any

import fire

from twat_image.__version__ import __version__
from twat_image.alpha import flatten, gray, matte
from twat_image.background import mask, rmbg, unibg
from twat_image.color import colormatch, normalize, repalette_files
from twat_image.dpi import dpi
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


def _version() -> str:
    """Print the installed version of twat-image."""
    return __version__


# Genai functions use lazy imports — twat_genai is an optional dependency.
def _genai_generate(prompt: str, *, output_dir: str = "generated_images") -> None:
    """Generate an image via the configured twat_genai backend."""
    from twat_image.genai import generate_image  # noqa: PLC0415

    generate_image(prompt, output_dir=output_dir)


def _genai_edit(prompt: str, input_image: str, *, output_dir: str = "generated_images") -> None:
    """Edit an existing image via twat_genai image-to-image support."""
    from twat_image.genai import edit_image  # noqa: PLC0415

    edit_image(prompt, input_image, output_dir=output_dir)


GENAI_COMMANDS: dict[str, Any] = {
    "generate": _genai_generate,
    "edit": _genai_edit,
}

# Explicit allow-list; never fire.Fire(module).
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
    "proxy-split": proxy_split,
    "proxy-delta": proxy_delta,
    "proxy-merge": proxy_merge,
    "genai": GENAI_COMMANDS,
}


def _to_bool(name: str, value: object) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).lower()
    if text in ("true", "false"):
        return text == "true"
    msg = f"--{name} takes true or false, got {value!r}"
    raise ValueError(msg)


def _strict_booleans(command: Callable[..., object]) -> Callable[..., object]:
    """Fire hands ``--flag=false`` over as a truthy string; convert or reject before the call."""
    signature = inspect.signature(command)
    flags = {name for name, parameter in signature.parameters.items() if parameter.annotation == "bool"}
    if not flags:
        return command

    @functools.wraps(command)
    def checked(*args: object, **kwargs: object) -> object:
        kwargs.update({name: _to_bool(name, kwargs[name]) for name in flags & kwargs.keys()})
        return command(*args, **kwargs)

    checked.__signature__ = signature  # type: ignore[attr-defined]
    return checked


COMMANDS.update({name: _strict_booleans(command) for name, command in COMMANDS.items() if callable(command)})


def main() -> None:
    """Run the twat-image CLI."""
    fire.Fire(COMMANDS, name="twat-image")


def _script(name: str) -> Callable[[], None]:
    """Build the ``twat-image-<name>`` entry point."""

    def run() -> None:
        fire.Fire(COMMANDS[name], name=f"twat-image-{name}")

    return run


# cmd_crop, cmd_psd_build, ...: targets of [project.scripts]
globals().update({f"cmd_{name.replace('-', '_')}": _script(name) for name in COMMANDS})


if __name__ == "__main__":
    main()
