"""Packs CalHarness for other people: publish.bat builds the page, then this writes release/CalHarness-<version>-<commit>.zip.

Only what is listed here goes in, so data, chats, settings, tests and plugins of your own can never slip into it. The files are then searched for
anything that belongs to whoever builds it, and nothing is written if something is found.
"""

from __future__ import annotations

import getpass
import json
import os
import re
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from server.version import from_git, number

SINGLE = [
    ".env.example",
    "start.bat",
    "start.sh",
    "calharness.bat",
    "calharness.sh",
    "requirements.txt",
    "requirements-live.txt",
    "docs/PLUGINS.md",
]
README = """CalHarness {version}
A chat for the models in LM Studio, on your own computer.

You need
- Python 3.11 or newer: https://www.python.org/downloads/
- LM Studio with its local server turned on: https://lmstudio.ai

Unpack everything into a folder of its own.

Start
- Windows: double-click start.bat
- Linux and macOS: sh start.sh
The first start downloads the Python packages it needs and takes about a minute. The page opens by itself, at http://127.0.0.1:8765

In the terminal, while CalHarness runs: calharness.bat, or sh calharness.sh. One question from a script: calharness ask "What is a haiku?"

If your LM Studio uses another port than 1234, change its address in the settings.

To change the port, where the data is kept or who can reach it, copy .env.example to .env and edit it.

Your chats, settings and images are in the folder "data", which is made at the first start. To update, unpack a newer version over this one, into the same folder. That
folder is not part of any version, so it stays. The program only listens on this computer, unless you change that in .env. Everyone signs in with a password.
"""


def run(*command: str, cwd: Path = ROOT) -> str:
    if command[0] == "pnpm" and os.environ.get("PNPM"):  # As publish.bat found it.
        command = " ".join([os.environ["PNPM"], *command[1:]])
    done = subprocess.run(
        command, cwd=cwd, capture_output=True, text=True, encoding="utf-8", shell=sys.platform == "win32"
    )
    if done.returncode:
        raise SystemExit(
            f"{command if isinstance(command, str) else ' '.join(command)} failed:\n{done.stdout}{done.stderr}"
        )
    return done.stdout


def files() -> list[str]:
    if not (ROOT / "web/dist/index.html").is_file():
        raise SystemExit("The page is not built. Run publish.bat, or pnpm build in web.")
    server = [
        p.relative_to(ROOT).as_posix()
        for part in ("server", "tui")
        for p in (ROOT / part).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.name != "release.json"
    ]
    page = [p.relative_to(ROOT).as_posix() for p in (ROOT / "web/dist").rglob("*") if p.is_file()]
    # Only plugins that belong to CalHarness. Others in this folder are yours.
    plugins = [f for f in run("git", "ls-files", "plugins").splitlines() if (ROOT / f).is_file()]
    return sorted([*SINGLE, *server, *page, *plugins])


def licences() -> str:
    """The licences of what is built into the page ask to be passed on with it."""
    out = ["CalHarness contains these packages in web/dist.\n"]
    for name, packages in sorted(
        json.loads(run("pnpm", "licenses", "list", "--prod", "--json", cwd=ROOT / "web")).items()
    ):
        for package in sorted(packages, key=lambda p: p["name"]):
            out.append(
                f"{'-' * 70}\n{package['name']} {', '.join(package['versions'])}: {name}\n{package.get('homepage') or ''}\n"
            )
            text = next(
                (
                    f
                    for path in package["paths"]
                    for f in sorted(Path(path).glob("[Ll][Ii][Cc][Ee][Nn][CcSs][Ee]*"))
                    if f.is_file()
                ),
                None,
            )
            out.append(
                text.read_text("utf-8", "replace").strip() + "\n"
                if text
                else "(The package comes without a licence text.)\n"
            )
    return "\n".join(out)


def personal(contents: dict[str, bytes]) -> list[str]:
    """Where a name, a mail address or a folder of whoever builds this stands in the files."""
    user, found = getpass.getuser(), []
    words = [
        str(Path.home()),
        Path.home().as_posix(),
        f"Users\\{user}",
        f"Users/{user}",
        f"/home/{user}",
        str(ROOT),
        ROOT.as_posix(),
    ]
    mail = subprocess.run(["git", "config", "user.email"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    pattern = re.compile(
        "|".join(re.escape(w.replace("\\", s)) for w in [*words, *([mail] if mail else [])] for s in ("\\", "\\\\")),
        re.I,
    )
    for name, data in contents.items():
        if hit := pattern.search(data.decode("utf-8", "replace")):
            found.append(f"{name}: {hit[0]}")
        if Path(name).suffix in (".db", ".log") or Path(name).name in ("mcp.json", ".env") or name.startswith("data/"):
            found.append(f"{name}: this kind of file does not belong in a release")
    return found


def main() -> None:
    known, built = from_git(), datetime.now(UTC).isoformat(timespec="seconds")
    if not known:
        raise SystemExit("A release needs the git repository, for its name says which commit it was made from.")
    version, commit = number(), known["commit"]
    contents = {name: (ROOT / name).read_bytes() for name in files()}
    contents["README.txt"] = README.format(version=f"{version} ({commit})").replace("\n", "\r\n").encode()
    contents["THIRD-PARTY-LICENCES.txt"] = licences().encode()
    contents["server/release.json"] = json.dumps(
        {"version": version, "commit": commit, "changed": known["changed"], "date": built}, indent=2
    ).encode()
    if found := personal(contents):
        raise SystemExit("Nothing was written, because these files hold something personal:\n  " + "\n  ".join(found))
    # "changed" keeps the hash honest: the commit alone would not give the same files.
    target = ROOT / "release" / f"CalHarness-{version}-{commit}{'-changed' if known['changed'] else ''}.zip"
    target.parent.mkdir(exist_ok=True)
    part = target.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for name, data in sorted(contents.items()):
            info = zipfile.ZipInfo(name, datetime.now().timetuple()[:6])
            info.compress_type, info.create_system = zipfile.ZIP_DEFLATED, 3
            info.external_attr = (0o100755 if name.endswith(".sh") else 0o100644) << 16
            out.writestr(info, data)
    part.replace(target)
    print(f"{target.relative_to(ROOT)}: {len(contents)} files, {target.stat().st_size / 1e6:.1f} MB")
    if known["changed"]:
        print("Some files are not committed, so the name ends with -changed.")


if __name__ == "__main__":
    main()
