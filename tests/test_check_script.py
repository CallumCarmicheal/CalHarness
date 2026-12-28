from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.openui_lint import extract, lint

ROOT = Path(__file__).parent.parent


@pytest.mark.parametrize(
    "code, problem",
    [
        ('root = Card([t])\nt = TextContent("Hi")', None),
        ('root = Card([\n  TextContent("a \\"b\\""),\n])', None),
        ('root = Card([b])\nb = Button("Go", @ToAssistant("x", {id: 1}))', None),
        ("""root = Card([TextContent('13" and it\\'s')])""", None),
        ("root = Card([t])", "t is used but not defined"),
        ('root = Card([])\nt = TextContent("Hi")', "t is defined but never used"),
        ("root = Card([Tabel([])])", "unknown component Tabel"),
        ('root = Card([Callout("info")])', "Callout needs 3 arguments, got 1"),
        ('root = Card([TextContent(text: "x")])', "syntax: TextContent uses named arguments"),
        ('root = Card([TextContent("x")', "syntax: expected , or ] but found end of block"),
        ('x = TextContent("x")', "no root statement"),
    ],
)
def test_lint(code, problem):
    errors = lint(code)
    assert errors == [] if problem is None else problem in errors


def test_extract():
    assert extract("Hi\n```openui-lang\nroot = Card([])\n```\nBye") == (["root = Card([])\n"], [])
    assert extract("```\nroot = Card([])\n```")[1] == ["wrong fence label: none"]
    assert extract("root = Card([])")[1] == ["no code fence"]
    assert extract("```python\nx = 1\n```") == ([], [])


@pytest.mark.parametrize("name", ["compact", "full"])
def test_prompt_examples_are_valid(name):
    text = (ROOT / "server/prompts" / f"openui-{name}.txt").read_text(encoding="utf-8")
    blocks, _ = extract(text)
    assert len(blocks) == 5 and [lint(b) for b in blocks] == [[]] * 5
    assert "picsum" not in text and not re.search("plausible|realistic data", text)


@pytest.mark.parametrize("options, most", [([], 4), (["--parallel", "1"], 1)])
def test_script_runs_against_the_fake(fake, tmp_path, options, most):
    fake.app.state.most_active = 0
    run = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, pathlib, scripts.check_lmstudio as c; c.REPORT = pathlib.Path(sys.argv.pop()); c.main()",
            "--url",
            f"http://127.0.0.1:{fake.port}/v1",
            "--model",
            "fake-restart",
            *options,
            str(tmp_path / "report.txt"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert "Streaming: works" in run.stdout
    assert "prefill: RESTARTED the reply" in run.stdout and "instruction: continues" in run.stdout
    assert fake.app.state.most_active == most
    assert "did NOT call the tool" in run.stdout
    assert (tmp_path / "report.txt").read_text(encoding="utf-8").startswith("SUMMARY")
