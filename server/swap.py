"""Puts a new version in the place of the old one, and the old one back when the new one does not start.

Only the starter calls `begin` and `back`, while no server runs. The server has unpacked the new files before, see updates.py,
and says with `settle` that it is up. Like starter.py this only needs what comes with Python, and little of that.

Everything is in the folder `.update` beside the program:
  new/         the files of the new version
  go.json      somebody wants it: {"version", "database", "auto"}
  old/         the files that were there before
  trial.json   the new files are in place, or are being put there, and have not started yet: go.json with "added"
  failed.json  what went wrong, for the server that is back

Each step can be done twice, so a computer that is switched off in the middle goes on with it at the next start.
"""

from __future__ import annotations

import contextlib
import filecmp
import json
import shutil
import sqlite3
import time
from pathlib import Path, PurePosixPath
from typing import Any

FOLDER, RELEASE = ".update", "server/release.json"
COPY = "before-update.backup.db"  # Beside the database, and only there until the new version has started.
KEPT = {"data", ".env", ".venv", ".git", FOLDER}  # Never part of a version.


def allowed(name: str) -> bool:
    """Whether a version may have a file of this name: one inside the program's folder, and nothing of the user's."""
    path = PurePosixPath(name)
    return bool(
        path.parts
        and not path.is_absolute()
        and not set(name) & set('\\:*?"<>|\0')
        and not any(part.strip(". ") == "" or part.endswith((".", " ")) for part in path.parts)
        and path.parts[0].lower() not in KEPT
    )


def read(file: Path) -> dict[str, Any] | None:
    try:
        said = json.loads(file.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return said if isinstance(said, dict) else None


def write(file: Path, said: dict[str, Any]) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    new = file.with_name(f"{file.name}.part")
    new.write_text(json.dumps(said), "utf-8")
    new.replace(file)


def _patient(do: Any, *given: Any) -> None:
    """Windows refuses for a moment while something looks at the file, such as a virus scanner."""
    for left in range(20, -1, -1):
        try:
            do(*given)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.1)


def _copy(source: Path, target: Path) -> None:
    """In one step, so that no file is ever half of each version."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f"{target.name}.part")
    shutil.copy(source, part)
    _patient(part.replace, target)


def _files(folder: Path) -> list[str]:
    return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())


def _remove(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


def wanted(root: Path) -> dict[str, Any] | None:
    return read(root / FOLDER / "go.json")


def on_trial(root: Path) -> bool:
    return (root / FOLDER / "trial.json").is_file()


def begin(root: Path) -> str:
    """Puts the new files in place and gives the new version. Raises OSError or sqlite3.Error when it cannot."""
    here = root / FOLDER
    go, new, old = wanted(root), here / "new", here / "old"
    assert go
    names = _files(new)
    if (read(new / RELEASE) or {}).get("version") != go["version"] or not all(map(allowed, names)):
        raise OSError("The new files are not complete")
    # What only the old version had. Plugins and files of the user's own are in no list, so they stay.
    gone = [
        n
        for n in (read(root / RELEASE) or {}).get("files", [])
        if isinstance(n, str) and allowed(n) and n not in set(names)
    ]
    if not on_trial(root):
        _remove(old)
        there = [n for n in [*names, *gone] if (root / n).is_file()]
        for name in there:
            _copy(root / name, old / name)
        _save_database(go.get("database"))
        write(here / "trial.json", {**go, "added": sorted(set(names) - set(there))})
    for name in names:
        _copy(new / name, root / name)
    for name in gone:
        with contextlib.suppress(OSError):
            (root / name).unlink()
    (here / "go.json").unlink()
    return go["version"]


def _save_database(path: str | None) -> None:
    """The new version may change it in a way that the old one does not know."""
    if not path or not Path(path).is_file():
        return
    copy = Path(path).with_name(COPY)
    copy.unlink(missing_ok=True)
    with contextlib.closing(sqlite3.connect(path)) as source, contextlib.closing(sqlite3.connect(copy)) as target:
        source.backup(target)


def back(root: Path, why: str) -> None:
    """The old version again, with the database as it was. The new one never answered, so nothing was written in it."""
    here = root / FOLDER
    trial = read(here / "trial.json") or {}
    for name in _files(here / "old"):
        # Only what was changed: a file that could not be written is still the old one, and cannot be written now either.
        if not (root / name).is_file() or not filecmp.cmp(here / "old" / name, root / name, shallow=False):
            _copy(here / "old" / name, root / name)
    for name in trial.get("added", []):
        if allowed(name):
            (root / name).unlink(missing_ok=True)
    if trial.get("database") and (copy := Path(trial["database"]).with_name(COPY)).is_file():
        for more in ("-wal", "-shm"):  # They belong to the one that goes.
            Path(f"{trial['database']}{more}").unlink(missing_ok=True)
        _patient(copy.replace, Path(trial["database"]))
    give_up(root, trial.get("version", ""), why)


def give_up(root: Path, version: str, why: str) -> None:
    write(root / FOLDER / "failed.json", {"version": version, "why": why})
    for name in ("go.json", "trial.json"):
        (root / FOLDER / name).unlink(missing_ok=True)


def settle(root: Path) -> dict[str, Any] | None:
    """The server is up, so nothing has to go back any more. Gives what failed, if the version before is back."""
    here = root / FOLDER
    trial, failed = read(here / "trial.json"), read(here / "failed.json")
    if trial:
        (here / "trial.json").unlink()
        if trial.get("database"):
            Path(trial["database"]).with_name(COPY).unlink(missing_ok=True)
    if (trial or failed) and not wanted(root):
        _remove(here)
    return failed
