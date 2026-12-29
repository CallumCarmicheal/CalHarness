"""Builds the page in web/ into web/dist. start-web.bat, start-web.sh and publish.bat call it.

pnpm is what the exact versions are kept for. Without it npm is used, then yarn or bun. CALHARNESS_PAGE_TOOL in .env names another one.
When the build fails and there is a page from before, CalHarness starts with that one. With --strict it does not.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from server.config import env

WEB = ROOT / "web"
PAGE = WEB / "dist" / "index.html"
MODULES = WEB / "node_modules"
MADE = MODULES / ".calharness.json"  # Which tool put the packages there, and for which list of them.
ORDER = ("pnpm", "npm", "yarn", "bun")
# No package may run a program of its own while it is installed. One of them would report the installation to its makers.
# pnpm goes by web/pnpm-workspace.yaml. Only pnpm has a list of exact versions here, and the others are not to leave one.
INSTALL = {
    "pnpm": ["install", "--frozen-lockfile"],
    "npm": ["install", "--ignore-scripts", "--no-package-lock", "--no-audit", "--no-fund"],
    "yarn": ["install", "--ignore-scripts", "--no-lockfile"],
    "bun": ["install", "--ignore-scripts", "--no-save"],
}
QUIET = {
    "npm_config_ignore_scripts": "true",
    "OPENUI_TELEMETRY_DISABLED": "1",
    # For yarn from version 2 on, which has settings in place of those options.
    "YARN_ENABLE_SCRIPTS": "false",
    "YARN_NODE_LINKER": "node-modules",
}


class NotBuilt(Exception):
    pass


def usual_places() -> list[Path]:
    """A window can have an older PATH than the one that is saved, so these are looked at too."""
    if sys.platform != "win32":
        return []
    import winreg

    places = [os.environ.get("PNPM_HOME", "")]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            places.append(winreg.QueryValueEx(key, "PNPM_HOME")[0])
    except OSError:
        pass
    below = {
        "LOCALAPPDATA": ("pnpm", "pnpm/bin", "Volta/bin"),
        "APPDATA": ("npm",),
        "ProgramFiles": ("nodejs",),
        "USERPROFILE": ("scoop/shims", ".bun/bin"),
    }
    places += [str(Path(os.environ[k], name)) for k, names in below.items() if os.environ.get(k) for name in names]
    return [Path(p) for p in places if p]


def find(name: str) -> str | None:
    if found := shutil.which(name):
        return found
    return next((found for place in usual_places() if (found := shutil.which(name, path=str(place)))), None)


def tool() -> tuple[str, str]:
    """The name of the tool, and where it is."""
    if chosen := env("CALHARNESS_PAGE_TOOL", "").strip():
        if found := find(chosen):
            return Path(chosen).stem.lower(), found
        raise NotBuilt(f"CALHARNESS_PAGE_TOOL is {chosen!r}, and that was not found.")
    for name in ORDER:
        if found := find(name):
            return name, found
    raise NotBuilt(
        "Building the page needs pnpm (https://pnpm.io/installation), or npm, which comes with Node (https://nodejs.org).\n"
        "The releases have the page in them and need neither."
    )


def run(command: list[str]) -> None:
    if subprocess.run(command, cwd=WEB, env={**os.environ, **QUIET}, stdin=subprocess.DEVNULL).returncode:
        raise NotBuilt(f"{Path(command[0]).stem} {' '.join(command[1:])} did not work. The message above says why.")


def wanted() -> str:
    return hashlib.sha256((WEB / "package.json").read_bytes() + (WEB / "pnpm-lock.yaml").read_bytes()).hexdigest()


def install(name: str, program: str) -> None:
    """Only when the packages are not there yet or others are needed."""
    try:
        there = json.loads(MADE.read_text("utf-8"))
    except (OSError, ValueError):
        there = {"tool": "pnpm"} if (MODULES / ".modules.yaml").is_file() else {"tool": name}
    if there.get("for") == wanted():
        return
    if there["tool"] != name and MODULES.is_dir():
        print(f"The packages were put there by {there['tool']}, so {name} starts anew.", flush=True)
        shutil.rmtree(MODULES)
    more = INSTALL.get(name, ["install"])
    if name == "yarn" and not subprocess.run(
        [program, "--version"], cwd=WEB, capture_output=True, text=True, stdin=subprocess.DEVNULL
    ).stdout.startswith("1."):
        more = ["install"]
        (WEB / "yarn.lock").touch()  # Or it takes a package.json somewhere above for the project.
    run([program, *more])
    MADE.write_text(json.dumps({"tool": name, "for": wanted()}), "utf-8")


def main() -> int:
    try:
        name, program = tool()
        print(f"Building the page with {name} ...", flush=True)
        install(name, program)
        run([program, "run", "build"])
    except (NotBuilt, OSError) as error:
        print(f"\nThe page was not built. {error}", flush=True)
        if "--strict" in sys.argv[1:] or not PAGE.is_file():
            return 1
        print("CalHarness starts with the page from before, which may not fit the rest.\n", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
