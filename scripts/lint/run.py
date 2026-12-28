"""Formats and checks all code.

    python scripts/lint/run.py            puts everything in order, and says what has to be done by hand
    python scripts/lint/run.py --check    changes nothing, and fails when something is not in order

Prettier and ESLint are for TypeScript and JavaScript, Ruff is for Python. They are only needed for development:
`pip install -r requirements-dev.txt`, and `pnpm install` in this folder, which happens by itself the first time.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FORMATTED = ["web/**/*.{ts,tsx,mjs,json}", "plugins/**/*.js", "scripts/lint/*.{mjs,json}", ".prettierrc.json"]
CHECKED = ["web/src", "web/scripts", "web/*.ts", "plugins", "scripts/lint"]


def find_node() -> str:
    """The Node that pnpm keeps for this project. There may be none on the path."""
    pnpm = shutil.which("pnpm")

    if not pnpm:
        sys.exit("This needs pnpm, see https://pnpm.io/installation")

    if not (HERE / "node_modules").is_dir():
        subprocess.run([pnpm, "install", "--frozen-lockfile", "--ignore-scripts"], cwd=HERE, check=True)

    command = [pnpm, "exec", "node", "-p", "process.execPath"]
    found = subprocess.run(command, cwd=HERE, check=True, capture_output=True, text=True)
    return found.stdout.strip().splitlines()[-1]


def main() -> int:
    only_check = "--check" in sys.argv[1:]
    node = find_node()
    modules = HERE / "node_modules"
    eslint = [node, str(modules / "eslint/bin/eslint.js"), "--config", str(HERE / "eslint.config.mjs"), *CHECKED]
    prettier = [node, str(modules / "prettier/bin/prettier.cjs"), "--log-level", "warn", *FORMATTED]
    ruff = [sys.executable, "-m", "ruff"]

    if only_check:
        commands = [[*prettier, "--check"], eslint, [*ruff, "format", "--check", "."], [*ruff, "check", "."]]
    else:
        # The fixes of the linters come first, since the formatters then lay out what they wrote.
        commands = [[*eslint, "--fix"], [*prettier, "--write"], [*ruff, "check", "--fix", "."], [*ruff, "format", "."]]

    # All of them run, so that everything there is to do is known at once.
    results = [subprocess.run(command, cwd=ROOT).returncode for command in commands]
    return int(any(results))


if __name__ == "__main__":
    sys.exit(main())
