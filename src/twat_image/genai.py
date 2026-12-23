# this_file: src/twat_image/genai.py
"""Image generation and editing via the optional twat-genai public API."""

from __future__ import annotations

import json
import os
import shlex
import sys
from collections.abc import Iterable
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from twat_genai import MediaResult

_IMAGE_OPS = {"t2i", "i2i"}


def _load_genai() -> Any:
    try:
        return import_module("twat_genai")
    except ImportError as exc:
        msg = "Install twat-image[genai] for image generation and editing."
        raise RuntimeError(msg) from exc


def _image_backends() -> dict[str, set[str]]:
    return {
        entry["name"]: ops
        for entry in _load_genai().list_backends()
        if (ops := _IMAGE_OPS.intersection(entry["operations"]))
    }


def _backend(name: str | None, operation: str | None = None) -> str:
    if name is None:
        name = os.getenv("TWAT_IMAGE_BACKEND") or "gemini"
    suitable = [key for key, ops in _image_backends().items() if operation is None or operation in ops]
    if name not in suitable:
        msg = f"Backend {name!r} does not support {operation or 'image generation or editing'}. Choose from {', '.join(suitable)}."
        raise ValueError(msg)
    return name


def generate_image(prompt: str, *, backend: str | None = None, **params: Any) -> MediaResult:
    """Generate images and return the backend result unchanged."""
    return _load_genai().generate("t2i", prompt, backend=_backend(backend, "t2i"), **params)


def edit_image(
    images: str | Path | Iterable[str | Path], prompt: str, *, backend: str | None = None, **params: Any
) -> MediaResult:
    """Edit one or more local images or URLs and return the backend result."""
    return _load_genai().generate("i2i", prompt, images=images, backend=_backend(backend, "i2i"), **params)


def backends() -> None:
    """List image backends and their supported image operations."""
    for name, operations in _image_backends().items():
        print(name, *sorted(operations))


def _makes_images(model: dict[str, Any]) -> bool:
    """Use whichever label the backend supplies. Unlabelled models are kept."""
    operations = model.get("operations", model.get("operation"))
    if operations is not None:
        return bool(_IMAGE_OPS.intersection([operations] if isinstance(operations, str) else operations))
    if kind := model.get("kind"):
        return "image" in kind.lower()
    tool = str(model.get("tool") or model.get("command") or "").lower()
    return "video" not in tool and "audio" not in tool


def models(backend: str) -> None:
    """List image model IDs from one backend."""
    for model in _load_genai().list_models(_backend(backend)):
        if _makes_images(model):
            print(model["id"])


def _report(result: MediaResult) -> None:
    for path in result.files:
        print(path)
    failures = result.raw.get("failures", ())
    for failure in failures:
        print(failure, file=sys.stderr)
    if result.job_id:
        command = shlex.join(["twat-image", "query", result.backend, result.job_id])
        print(f"Job pending. Collect it with {command}", file=sys.stderr)
    elif not result.files:
        # Pika answers with a quote that needs approval. Other raw fields can hold credentials.
        reply = {key: result.raw[key] for key in ("quote", "request_id") if key in result.raw}
        print(f"{result.backend} returned no image. {json.dumps(reply) if reply else ''}".rstrip(), file=sys.stderr)
    if failures or not result.files:
        raise SystemExit(1)


def query(backend: str, job_id: str, *, output: str | None = None, overwrite: bool = False) -> None:
    """Check a job once and print any saved paths."""
    _report(_load_genai().query(_backend(backend), job_id, output=output, overwrite=overwrite))


def _run(images: tuple[str, ...] | None, prompt: str, params: dict[str, Any], **common: Any) -> None:
    if "operation" in params:
        msg = "Use generate or edit to select the operation instead of --operation."
        raise ValueError(msg)
    if images is not None and "images" in params:
        msg = "Pass edit images as positional arguments instead of --images."
        raise ValueError(msg)
    options = {key: value for key, value in common.items() if value is not None}
    if images is None:
        result = generate_image(prompt, **options, **params)
    else:
        result = edit_image(images, prompt, **options, **params)
    if options["dry_run"]:
        # Raw payloads, input URLs and arbitrary provider options can contain credentials.
        plan = {**options, "backend": result.backend, "operation": result.operation, "prompt": prompt}
        if images is not None:
            plan["image_count"] = len(images)
        print(json.dumps(plan, ensure_ascii=False), file=sys.stderr)
    else:
        _report(result)


def generate(
    prompt: str,
    *,
    backend: str | None = None,
    model: str | None = None,
    output: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    negative_prompt: str | None = None,
    size: str | None = None,
    ratio: str | None = None,
    seed: int | None = None,
    n: int | None = None,
    **params: Any,
) -> None:
    """Generate images from a prompt. Extra options go to the backend."""
    _run(
        None,
        prompt,
        params,
        backend=backend,
        model=model,
        output=output,
        overwrite=overwrite,
        dry_run=dry_run,
        negative_prompt=negative_prompt,
        size=size,
        ratio=ratio,
        seed=seed,
        n=n,
    )


def edit(
    *images: str,
    prompt: str,
    backend: str | None = None,
    model: str | None = None,
    output: str | None = None,
    overwrite: bool = False,
    dry_run: bool = False,
    negative_prompt: str | None = None,
    size: str | None = None,
    ratio: str | None = None,
    seed: int | None = None,
    n: int | None = None,
    **params: Any,
) -> None:
    """Edit one or more image paths or URLs using --prompt. Extra options go to the backend."""
    _run(
        images,
        prompt,
        params,
        backend=backend,
        model=model,
        output=output,
        overwrite=overwrite,
        dry_run=dry_run,
        negative_prompt=negative_prompt,
        size=size,
        ratio=ratio,
        seed=seed,
        n=n,
    )
