"""Packs CalHarness for other people: publish.bat builds the page, then this writes release/CalHarness-<version>-<commit>.zip.

Only what is listed here goes in, so data, chats, settings, tests and plugins of your own can never slip into it. The files are then searched for
anything that belongs to whoever builds it, and nothing is written if something is found.
"""

from __future__ import annotations

import getpass
import json
import re
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts import notices
from server.version import from_git, number

SINGLE = [
    ".env.example",
    "start-web.bat",
    "start-web.sh",
    "start-terminal.bat",
    "start-terminal.sh",
    "start-server.bat",
    "start-server.sh",
    "stop.bat",
    "stop.sh",
    "bin/calharness.bat",
    "bin/calharness",
    "requirements.txt",
    "requirements-tui.txt",
    "requirements-live.txt",
    "docs/PLUGINS.md",
    "THIRD-PARTY-NOTICES.md",
    "SECURITY.md",
]
README = """CalHarness {version}
A chat for the models in LM Studio, on your own computer.

You need
- Python 3.11 or newer: https://www.python.org/downloads/
- LM Studio with its local server turned on: https://lmstudio.ai

Unpack everything into a folder of its own.

Start
- Windows: double-click start-web.bat for the browser, or start-terminal.bat for the terminal
- Linux and macOS: sh start-web.sh, or sh start-terminal.sh
- start-server.bat or start-server.sh runs only the server, in a window that shows what it does. T opens the terminal there, B the browser. Closing the window ends it.
The first start downloads the Python packages it needs and takes about a minute. The page opens by itself, at http://127.0.0.1:8765

Started with start-web, CalHarness goes on without a window, with an icon beside the clock where there is one. "Exit" in its menu ends it, and so does stop.bat or stop.sh. They only stop the CalHarness of their own folder.
Opened in the terminal only, it ends by itself soon after the last terminal is closed.

The folder "bin" has the command calharness, which opens the terminal. "calharness --help" says what else it can do. Add that folder to your PATH to use it from everywhere.

If your LM Studio uses another port than 1234, change its address in the settings.

To change the port, where the data is kept or who can reach it, copy .env.example to .env and edit it.

Your chats, settings and images are in the folder "data", which is made at the first start. CalHarness tells an administrator when there is a newer version, and
Settings, About CalHarness installs it. Or unpack it over this one, into the same folder. "data" is not part of any version, so it stays. The program only listens on this computer, unless you change that in .env. Everyone signs in with a password.
"""


def run(*command: str, cwd: Path = ROOT) -> str:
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
        raise SystemExit("The page is not built. Run publish.bat, or scripts/build_page.py.")
    server = [
        p.relative_to(ROOT).as_posix()
        for part in ("server", "tui")
        for p in (ROOT / part).rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.name != "release.json"
    ]
    page = [p.relative_to(ROOT).as_posix() for p in (ROOT / "web/dist").rglob("*") if p.is_file()]
    # Only plugins that belong to CalHarness. Others in this folder are yours.
    plugins = [f for f in run("git", "ls-files", "plugins").splitlines() if (ROOT / f).is_file()]
    licence = ["LICENSE"] if (ROOT / "LICENSE").is_file() else []
    return sorted([*SINGLE, *licence, *server, *page, *plugins])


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
    if not notices.current():
        raise SystemExit("THIRD-PARTY-NOTICES.md is older than the packages. Run scripts/notices.py.")
    version, commit = number(), known["commit"]
    contents = {name: (ROOT / name).read_bytes() for name in files()}
    contents["README.txt"] = README.format(version=f"{version} ({commit})").replace("\n", "\r\n").encode()
    contents["server/release.json"] = json.dumps(
        {
            "version": version,
            "commit": commit,
            "changed": known["changed"],
            "date": built,
            # An update takes away what the next version no longer has, see server/swap.py.
            "files": sorted([*contents, "server/release.json"]),
        },
        indent=2,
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
            info.external_attr = (0o100755 if name.endswith((".sh", "bin/calharness")) else 0o100644) << 16
            out.writestr(info, data)
    part.replace(target)
    print(f"{target.relative_to(ROOT)}: {len(contents)} files, {target.stat().st_size / 1e6:.1f} MB")
    if known["changed"]:
        print("Some files are not committed, so the name ends with -changed.")


if __name__ == "__main__":
    main()
