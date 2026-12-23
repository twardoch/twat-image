# this_file: tests/test_genai.py
"""Exercise the image commands with the host launcher and an offline public API."""

import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest
from twat.common.cli import run_cli

from twat_image import edit_image, generate_image
from twat_image.__main__ import COMMANDS


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    catalogue = [
        {"name": "gemini", "route": "api", "operations": ["t2i", "i2i", "i2v"]},
        {"name": "paint", "route": "local", "operations": ["i2i"]},
        {"name": "movie", "route": "api", "operations": ["t2v"]},
    ]
    result = SimpleNamespace(backend="gemini", files=(Path("one.png"), Path("two.png")), job_id=None, raw={}, urls=())

    def generate(operation: str, prompt: str, **kwargs: Any) -> SimpleNamespace:
        fake.request = dict(operation=operation, prompt=prompt, **kwargs)
        result.operation = operation
        result.backend = kwargs["backend"]
        return result

    fake = SimpleNamespace(
        list_backends=lambda operation=None: [b for b in catalogue if not operation or operation in b["operations"]],
        list_models=Mock(
            return_value=[
                {"id": "still", "operations": ["t2i"]},
                {"id": "clip", "operations": ["t2v"]},
                {"id": "plain"},
            ]
        ),
        generate=Mock(side_effect=generate),
        query=Mock(return_value=result),
        result=result,
        BackendError=RuntimeError,
    )
    monkeypatch.setitem(sys.modules, "twat_genai", fake)
    monkeypatch.delenv("TWAT_IMAGE_BACKEND", raising=False)
    return fake


def cli(*args: str) -> None:
    run_cli(COMMANDS, name="twat-image", argv=args)


def test_adapters_when_backend_changes_then_use_current_default_or_override(
    api: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert generate_image("sky") is api.result
    assert api.request["operation"] == "t2i" and api.request["backend"] == "gemini"
    monkeypatch.setenv("TWAT_IMAGE_BACKEND", "paint")
    settings = {"weights": [0.2, 0.8]}
    assert edit_image(["a", "b"], "mix", style=settings) is api.result
    assert api.request["operation"] == "i2i" and api.request["backend"] == "paint"
    assert tuple(api.request["images"]) == ("a", "b") and api.request["style"] == settings
    generate_image("sky", backend="gemini")
    assert api.request["backend"] == "gemini"


def test_generate_when_given_options_then_forward_types_and_print_paths(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    cli(
        "generate",
        "--prompt",
        "2024_01",
        "--model=007",
        "--output=out",
        "--overwrite=false",
        "--dry_run=false",
        "--negative-prompt=false",
        "--size=1024x768",
        "--seed=0",
        "--n=2",
        "--wait=false",
        '--style={"weight":0.5}',
    )
    request = api.request
    assert request["operation"] == "t2i" and request["prompt"] == "2024_01"
    assert request["model"] == "007" and str(request["output"]) == "out"
    assert request["overwrite"] is False and request["dry_run"] is False
    assert request["negative_prompt"] == "false" and request["size"] == "1024x768"
    assert request["seed"] == 0 and request["n"] == 2
    assert request["wait"] is False and request["style"] == {"weight": 0.5}
    assert capsys.readouterr().out == "one.png\ntwo.png\n"


def test_edit_when_dry_run_then_preview_without_credentials(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    api.result.files = ()
    api.result.raw = {"headers": {"Authorization": "private-token"}}
    url = "https://example.invalid/ref?signature=private-signature"
    cli(
        "edit",
        "a,b.jpg",
        url,
        "--prompt",
        "match lighting",
        "--backend=paint",
        "--dry-run=TrUe",
        "--api-key=private-key",
    )
    assert api.request["dry_run"] is True and api.request["operation"] == "i2i"
    assert tuple(api.request["images"]) == ("a,b.jpg", url)
    assert api.request["api_key"] == "private-key"
    out, err = capsys.readouterr()
    assert not out and "paint" in err and "match lighting" in err and "private-" not in err


@pytest.mark.parametrize("flag", ["--overwrite=yes", "--dry_run=0", "--seed=abc", "--n=abc"])
def test_generate_when_invalid_flag_then_no_submission(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str], flag: str
) -> None:
    with pytest.raises(SystemExit, match=r"^2$"):
        cli("generate", "--prompt=test", flag)
    assert flag.partition("=")[0] in capsys.readouterr().err
    api.generate.assert_not_called()


def test_discovery_when_mixed_catalogue_then_only_image_entries(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    cli("backends")
    out, err = capsys.readouterr()
    assert not err and "gemini" in out and "paint" in out and "movie" not in out
    cli("models", "gemini")
    out, err = capsys.readouterr()
    assert not err and "still" in out and "plain" in out and "clip" not in out


@pytest.mark.parametrize(
    "args", [("generate", "--backend=paint", "--prompt=test"), ("models", "movie"), ("query", "movie", "job")]
)
def test_command_when_unsupported_then_suggest_image_backend(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    with pytest.raises(SystemExit, match=r"^1$"):
        cli(*args)
    assert "gemini" in capsys.readouterr().err
    api.generate.assert_not_called()
    api.list_models.assert_not_called()
    api.query.assert_not_called()


@pytest.mark.parametrize(
    "args", [("generate", "--prompt=test"), ("query", "gemini", "007", "--output=out", "--overwrite=false")]
)
def test_job_when_pending_then_show_collection_command(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    api.result.files = ()
    api.result.job_id = "007"
    with pytest.raises(SystemExit, match=r"^1$"):
        cli(*args)
    out, err = capsys.readouterr()
    assert not out and "twat-image query gemini 007" in err
    if args[0] == "query":
        api.generate.assert_not_called()
        api.query.assert_called_once()
        assert api.query.call_args.args == ("gemini", "007")
        assert str(api.query.call_args.kwargs["output"]) == "out" and api.query.call_args.kwargs["overwrite"] is False


def test_query_when_partly_finished_then_keep_paths_and_collection_command(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    api.result.job_id = "t2i:next?part=2&key=a"
    cli("query", "gemini", "first", "--overwrite=TRUE")
    api.query.assert_called_once_with("gemini", "first", output=None, overwrite=True)
    out, err = capsys.readouterr()
    assert out == "one.png\ntwo.png\n"
    assert "twat-image query gemini 't2i:next?part=2&key=a'" in err


@pytest.mark.parametrize("args", [("generate", "--operation=i2v"), ("edit", "a.png", "--images=b.png")])
def test_reserved_option_when_conflicting_then_refuse_before_submission(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str], args: tuple[str, ...]
) -> None:
    with pytest.raises(SystemExit, match=r"^1$"):
        cli(*args, "--prompt=test")
    assert args[-1].partition("=")[0] in capsys.readouterr().err
    api.generate.assert_not_called()


def test_backend_when_explicitly_empty_then_reject_instead_of_using_default(
    api: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TWAT_IMAGE_BACKEND", "gemini")
    with pytest.raises(ValueError, match="does not support"):
        generate_image("sky", backend="")
    api.generate.assert_not_called()


def test_models_when_labelled_by_kind_or_tool_then_list_only_image_models(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    api.list_models.return_value = [
        {"id": "a", "kind": "images"},
        {"id": "b", "kind": "video"},
        {"id": "c", "kind": "image"},
        {"id": "d", "tool": "create-video"},
        {"id": "e", "tool": "create-audio"},
        {"id": "f", "tool": "create-image"},
        {"id": "g"},
        {"id": "h", "command": "text_to_image"},
        {"id": "i", "command": "image_to_video"},
    ]
    cli("models", "gemini")
    assert capsys.readouterr().out.split() == ["a", "c", "f", "g", "h"]


def test_generate_when_backend_only_quotes_then_print_quote_and_fail(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str]
) -> None:
    api.result.files = ()
    api.result.raw = {"quote": {"credits": 20}, "request_id": "quote-001", "token": "hidden"}
    with pytest.raises(SystemExit) as stop:
        cli("generate", "sky")
    streams = capsys.readouterr()
    assert stop.value.code == 1 and not streams.out
    assert "quote-001" in streams.err and '"credits": 20' in streams.err and "hidden" not in streams.err


@pytest.mark.parametrize("job_id", [None, "t2i:next"])
@pytest.mark.parametrize("command", ["generate", "query"])
def test_job_when_part_failed_then_keep_paths_report_and_fail(
    api: SimpleNamespace, capsys: pytest.CaptureFixture[str], command: str, job_id: str | None
) -> None:
    result = api.result
    result.job_id, result.raw = job_id, {"failures": ["Job 2: policy"], "token": "hidden"}
    with pytest.raises(SystemExit, match=r"^1$"):
        cli(*{"generate": ("generate", "--prompt=test"), "query": ("query", "gemini", "first")}[command])
    out, err = capsys.readouterr()
    assert out == "one.png\ntwo.png\n" and "Job 2: policy" in err and "hidden" not in err
    assert ("twat-image query gemini t2i:next" in err) is bool(job_id)
