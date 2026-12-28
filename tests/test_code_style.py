"""All code is laid out and checked by the same programs, see scripts/lint/run.py."""

from __future__ import annotations

import shutil
import subprocess
import sys

import pytest

from server.config import ROOT


@pytest.mark.skipif(
    not (ROOT / "web/node_modules/oxlint").is_dir() or not shutil.which("pnpm"),
    reason="The tools are not installed: `pnpm install` in web",
)
def test_all_code_is_in_order():
    """If this fails, `python scripts/lint/run.py` puts most of it right and names the rest."""
    done = subprocess.run(
        [sys.executable, "scripts/lint/run.py", "--check"],
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    assert done.returncode == 0, done.stdout + done.stderr
