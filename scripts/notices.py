"""Writes THIRD-PARTY-NOTICES.md: what CalHarness is built with, and the licences that ask to be passed on.

Run it after a change of the packages, with the Python of the tests, which has all of them: python scripts/notices.py
Needs pnpm, for its list of packages has the folder of each. A test and publish.bat notice when the file is out of date.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = ROOT / "THIRD-PARTY-NOTICES.md"
SOURCES = ("web/pnpm-lock.yaml", "requirements.txt", "requirements-tui.txt", "requirements-live.txt")
# What these packages say of themselves is no name of a licence, or nothing.
NAMED = {
    "colorama": "BSD-3-Clause",
    "markdown-it-py": "MIT",
    "mdit-py-plugins": "MIT",
    "mdurl": "MIT",
    "nvidia-ml-py": "BSD-3-Clause",
    "pywin32": "PSF-2.0",
    "ultralight-py": "Not open source, see below",
}
START = """# Third-party notices

CalHarness is built with the work of many others. This file lists it, with the licences that ask to be passed on.
It is made by `scripts/notices.py`. Please do not edit it by hand.

- [Programs that CalHarness can use](#programs-that-calharness-can-use)
- [Python packages](#python-packages)
- [Packages in the web page](#packages-in-the-web-page)
- [Licence texts](#licence-texts)

## Programs that CalHarness can use

None of these are part of CalHarness or its releases.

| Program | What for | Licence |
|---|---|---|
| [cloudflared](https://github.com/cloudflare/cloudflared) | Opens a shared link to the internet. Fetched from Cloudflare's releases when you first ask for it. | Apache-2.0 |
| [Ultralight](https://ultralig.ht) | Draws live HTML in the terminal. Installed with the package `ultralight-py` when the terminal is opened for the first time. | Its own terms: free for non-commercial use and small companies. Read them before you use it at work. |
"""


def made_from() -> str:
    """Changes with the packages, so that an old file is noticed."""
    return hashlib.sha256(b"".join((ROOT / f).read_bytes().replace(b"\r\n", b"\n") for f in SOURCES)).hexdigest()[:16]


def current() -> bool:
    return FILE.is_file() and f"Made from {made_from()}" in FILE.read_text("utf-8")


def python_packages() -> list[tuple[str, str, str]]:
    found: dict[str, tuple[str, str, str]] = {}

    def add(wanted: str) -> None:
        name = re.split(r"[\s<>=!~;\[(]", wanted.strip())[0]
        key = re.sub(r"[-_.]+", "-", name).lower()
        if key in found:
            return
        try:
            package = distribution(name)
        except PackageNotFoundError:
            return  # Only for another system.
        licence = NAMED.get(key) or package.metadata.get("License-Expression") or package.metadata.get("License") or "?"
        found[key] = (key, package.version, licence)
        for other in package.requires or []:
            if "extra ==" not in other:
                add(other)

    for file in ("requirements.txt", "requirements-tui.txt", "requirements-live.txt"):
        for line in (ROOT / file).read_text("utf-8").splitlines():
            if line.strip() and not line.startswith("#"):
                add(line)
    return sorted(found.values())


def page_packages() -> list[tuple[str, str, str, str, str]]:
    """Name, version, licence, address and text of each package that the page is built from."""
    pnpm = shutil.which("pnpm")
    if not pnpm:
        raise SystemExit("This needs pnpm, see https://pnpm.io/installation")
    listed = subprocess.run(
        [pnpm, "licenses", "list", "--prod", "--json"],
        cwd=ROOT / "web",
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    out = []
    for licence, packages in json.loads(listed.stdout).items():
        for package in packages:
            files = (f for p in package["paths"] for f in sorted(Path(p).iterdir()) if f.is_file())
            text = next((f.read_text("utf-8", "replace") for f in files if re.match(r"licen[cs]e", f.name, re.I)), "")
            text = "\n".join(line.rstrip() for line in text.strip().splitlines())
            versions = ", ".join(sorted(package["versions"]))
            out.append((package["name"], versions, licence, package.get("homepage") or "", text))
    return sorted(out)


def main() -> None:
    page = page_packages()
    out = [START, "## Python packages\n"]
    out.append(
        "Installed from [PyPI](https://pypi.org) at the first start, each with its licence. Which ones depends on the system.\n"
    )
    out += ["| Package | Version | Licence |", "|---|---|---|"]
    out += [f"| [{n}](https://pypi.org/project/{n}/) | {v} | {licence} |" for n, v, licence in python_packages()]
    out += ["\n## Packages in the web page\n", "The page is built from these, so parts of them are in each release.\n"]
    out += ["| Package | Version | Licence |", "|---|---|---|"]
    out += [f"| {f'[{n}]({h})' if h.startswith('http') else n} | {v} | {licence} |" for n, v, licence, h, _ in page]
    out.append("\n## Licence texts\n")
    texts: dict[str, list[str]] = {}
    for name, _, _, _, text in page:
        texts.setdefault(text, []).append(name)
    if without := texts.pop("", []):
        out.append(f"These come without a text of their own, under the licence in the table: {', '.join(without)}.\n")
    for text, names in sorted(texts.items(), key=lambda x: x[1]):
        fence = "`" * max(3, 1 + max(map(len, re.findall(r"`+", text)), default=0))
        out.append(f"<details>\n<summary>{', '.join(names)}</summary>\n\n{fence}text\n{text}\n{fence}\n\n</details>\n")
    out.append(f"<!-- Made from {made_from()} -->")
    FILE.write_text("\n".join(out) + "\n", "utf-8", newline="\n")
    print(f"{FILE.name}: {len(page)} packages of the page, {len(without)} without a text")


if __name__ == "__main__":
    main()
