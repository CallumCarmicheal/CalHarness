"""Formats and checks all code.

    python scripts/lint/run.py            puts everything in order, and says what has to be done by hand
    python scripts/lint/run.py --check    changes nothing, and fails when something is not in order
    python scripts/lint/run.py --copies   lists code that is there twice, to be brought together by hand

Prettier and Oxlint are for TypeScript and JavaScript, Ruff is for Python, and jscpd finds copies in both. What they are
told is in `.prettierrc.json`, `.oxlintrc.json`, `ruff.toml` and `.jscpd.json`. They are only needed for development:
`pnpm install` in `web`, and `pip install -r requirements-dev.txt`.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
FORMATTED = ["web/**/*.{ts,tsx,mjs,json}", "plugins/**/*.js", "scripts/lint/*.mjs", ".prettierrc.json"]
CHECKED = ["web", "plugins", "scripts/lint"]


def find_node() -> str:
    """The Node that pnpm keeps for this project. There may be none on the path."""
    pnpm = shutil.which("pnpm")

    if not pnpm:
        sys.exit("This needs pnpm, see https://pnpm.io/installation")

    command = [pnpm, "exec", "node", "-p", "process.execPath"]
    found = subprocess.run(command, cwd=WEB, check=True, capture_output=True, text=True)
    return found.stdout.strip().splitlines()[-1]


def main() -> int:
    only_check = "--check" in sys.argv[1:]
    node = find_node()
    modules = WEB / "node_modules"
    oxlint = [node, str(modules / "oxlint/bin/oxlint"), "--quiet", *CHECKED]
    prettier = [node, str(modules / "prettier/bin/prettier.cjs"), "--log-level", "warn", *FORMATTED]
    copies = [node, str(modules / "jscpd/run-jscpd.js")]
    ruff = [sys.executable, "-m", "ruff"]

    if "--copies" in sys.argv[1:]:
        return subprocess.run(copies, cwd=ROOT, stdin=subprocess.DEVNULL).returncode

    if only_check:
        commands = [[*prettier, "--check"], oxlint, [*ruff, "format", "--check", "."], [*ruff, "check", "."]]
        commands.append([*copies, "--reporters", "threshold", "--silent"])
    else:
        # The fixes of the linters come first, since the formatters then lay out what they wrote.
        commands = [[*oxlint, "--fix"], [*prettier, "--write"], [*ruff, "check", "--fix", "."], [*ruff, "format", "."]]

    # All of them run, so that everything there is to do is known at once.
    results = [subprocess.run(command, cwd=ROOT).returncode for command in commands]
    return int(any(results))


if __name__ == "__main__":
    sys.exit(main())
