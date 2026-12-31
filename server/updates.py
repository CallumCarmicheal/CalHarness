"""Looks on GitHub whether there is a newer version, says so to administrators, and makes it ready when it is wanted.

Nobody has to update. The new files are fetched and checked here, and the starter puts them in place while no server runs, see
swap.py. That happens when an administrator presses "Update", or at the next start with the setting `auto_update`, off by default.

CALHARNESS_DISABLE_UPDATES ends all of it but looking by hand. CALHARNESS_DISABLE_AUTOUPDATE only ends `auto_update`.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import shutil
import time
import zipfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx2

from . import store, swap
from .config import DEFAULT_SETTINGS, ROOT, Config
from .version import about

log = logging.getLogger("calharness")
LATEST = "https://api.github.com/repos/CallumCarmicheal/CalHarness/releases?per_page=100"  # "/latest" would leave out the pre-releases.
CHANNELS = ("stable", "prerelease")
DOWNLOADS = "https://github.com/CallumCarmicheal/CalHarness/releases/download/"
HEADERS = {"User-Agent": "CalHarness", "Accept": "application/vnd.github+json"}
FIRST, HOUR, DAY = 20, 3600, 86400  # Seconds. The first look waits until the start is over.
BY_HAND = 10  # As long an answer is used again, whoever asks.
MOST, UNPACKED = 200_000_000, 1_000_000_000  # Bytes. A version has a few million.
NOTES = 20_000


def numbers(version: str) -> tuple[int, ...]:
    """ "v0.2.0" as (0, 2, 0). Empty when it is something else, which is never newer."""
    found = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})", version.strip())
    parts = [int(n) for n in found[1].split(".")] if found else []
    return tuple(parts + [0] * (4 - len(parts))) if parts else ()


def read_release(said: Any) -> dict[str, Any]:
    """What we need of GitHub's answer."""
    try:
        version = said["tag_name"].strip().removeprefix("v")
        found = next(
            (a for a in said["assets"] if re.fullmatch(r"CalHarness-[\w.-]+\.zip", a["name"])),
            {"browser_download_url": "", "size": 0},
        )
        return {
            "version": version,
            "date": str(said.get("published_at") or ""),
            "notes": str(said.get("body") or "")[:NOTES],
            "page": str(said["html_url"]) if str(said["html_url"]).startswith("https://github.com/") else "",
            "file": str(found["browser_download_url"]),
            "size": int(found["size"]),
            "digest": str(found.get("digest") or ""),
        }
    except (KeyError, TypeError, AttributeError, ValueError) as error:
        raise store.Invalid("GitHub gave an answer that CalHarness does not understand.") from error


def newest(said: Any) -> dict[str, Any]:
    """For each channel the release with the highest version. "prerelease" has the stable ones too. Whatever is not named after a version does not count."""
    if not isinstance(said, list) or not all(isinstance(r, dict) for r in said):
        raise store.Invalid("GitHub gave an answer that CalHarness does not understand.")
    found = [r for r in said if not r.get("draft") and numbers(str(r.get("tag_name")))]
    channels = {"stable": [r for r in found if not r.get("prerelease")], "prerelease": found}
    return {
        channel: read_release(max(those, key=lambda r: numbers(r["tag_name"])))
        for channel, those in channels.items()
        if those
    }


def unpack(file: Path, target: Path, version: str) -> None:
    """Only files that a version may have, and only when it is the one that was promised."""
    shutil.rmtree(target, ignore_errors=True)
    with zipfile.ZipFile(file) as pack:
        inside = [i for i in pack.infolist() if not i.is_dir()]
        if wrong := next((i.filename for i in inside if not swap.allowed(i.filename)), None):
            raise store.Invalid(f"The release has a file that it must not have: {wrong[:80]}")
        if sum(i.file_size for i in inside) > UNPACKED:
            raise store.Invalid("The release is too large.")
        for info in inside:
            place = target / info.filename
            place.parent.mkdir(parents=True, exist_ok=True)
            place.write_bytes(pack.read(info))
            place.chmod(0o755 if info.external_attr >> 16 & 0o100 else 0o644)
    if (swap.read(target / swap.RELEASE) or {}).get("version") != version:
        raise store.Invalid("The file of this release is of another version.")


class Updates:
    def __init__(self, config: Config, settings: Callable[[], Awaitable[dict[str, Any]]]):
        self.config, self.settings, self.root = config, settings, ROOT
        self.about, self.latest_at, self.downloads = about, LATEST, DOWNLOADS
        self.off, self.auto_off = config.update_locks
        self.can_restart = False  # Whether a starter waits for the end of this server. See main in app.py.
        self.error = ""
        self._file = config.data_dir / "updates.json"
        self.known: dict[str, Any] = {
            "looked": 0,
            "releases": {},  # The newest of each channel.
            "channel": DEFAULT_SETTINGS[
                "update_channel"
            ],  # As in the settings, kept here since those take waiting for.
            "ignored": "",
            "later": 0,
            "failed": None,
            **(swap.read(self._file) or {}),
        }
        self._looking, self._fetching = asyncio.Lock(), asyncio.Lock()
        self._task: asyncio.Task | None = None

    # --- what there is ---

    def newer(self) -> dict[str, Any] | None:
        latest = self.known["releases"].get(self.known["channel"])
        return latest if latest and numbers(latest["version"]) > numbers(self.about()["version"]) else None

    def hindered(self) -> str:
        """Why it cannot be done from inside the app: "off", "source" or "start"."""
        if self.off:
            return "off"
        if not self.about()["release"]:
            return "source"
        return "" if self.can_restart else "start"

    def ready(self) -> str:
        """The version that the next start puts in place."""
        return (swap.wanted(self.root) or {}).get("version", "")

    def shown(self) -> dict[str, Any]:
        latest = self.newer()
        version = latest["version"] if latest else ""
        return {
            "version": self.about()["version"],
            "newer": latest and {k: latest[k] for k in ("version", "date", "notes", "page")},
            "notice": bool(
                latest and not self.off and version != self.known["ignored"] and time.time() >= self.known["later"]
            ),
            "ignored": bool(latest) and version == self.known["ignored"],
            "hindered": self.hindered(),
            "auto_off": self.auto_off,
            "ready": self.ready(),
            "failed": self.known["failed"],
            "looked": self.known["looked"],
            "error": self.error,
        }

    def _keep(self, **changes: Any) -> None:
        self.known |= changes
        with contextlib.suppress(OSError):  # It is only asked again then.
            swap.write(self._file, self.known)

    # --- looking ---

    async def look(self) -> None:
        async with self._looking:
            if time.time() - self.known["looked"] < BY_HAND and not self.error:
                return
            self.error = ""
            try:
                async with httpx2.AsyncClient(trust_env=False, timeout=15, headers=HEADERS) as client:
                    answer = await client.get(self.latest_at, follow_redirects=True)
                if answer.status_code == 404:  # Nothing was released yet.
                    releases = {}
                elif answer.status_code != 200:
                    raise store.Invalid(f"GitHub answered with the error {answer.status_code}. Try again later.")
                else:
                    releases = newest(answer.json())
            except httpx2.HTTPError:
                self.error = "GitHub cannot be reached."
            except json.JSONDecodeError:
                self.error = "GitHub gave an answer that CalHarness does not understand."
            except store.Invalid as error:
                self.error = str(error)
            else:
                self._keep(looked=int(time.time()), releases=releases)

    async def _watch(self) -> None:
        """Soon after the start, and then once a day."""
        await asyncio.sleep(FIRST)
        await self.by_itself()
        pause = HOUR  # Whoever restarts often does not ask GitHub each time.
        while True:
            if time.time() - self.known["looked"] >= pause:
                await self.look()
                await self.by_itself()
            pause = DAY
            await asyncio.sleep(HOUR)

    def start(self) -> None:
        with contextlib.suppress(OSError):
            if failed := swap.settle(self.root):
                self._keep(failed=failed)
            elif self.known["failed"] and not self.newer():  # It worked in the end.
                self._keep(failed=None)
        if not self.off:
            self._task = asyncio.create_task(self._watch())

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    def choose(self, channel: str) -> None:
        """What GitHub said counts for both, so nobody has to be asked again."""
        if channel != self.known["channel"]:
            self._keep(channel=channel)

    # --- answers to the notice ---

    def answer(self, said: Any) -> None:
        """ "later": it comes back the next day. "ignore": with the next version. "show": not ignored any more."""
        if not (latest := self.newer()):
            return
        if said == "later":
            self._keep(later=int(time.time()) + DAY)
        elif said == "ignore":
            self._keep(ignored=latest["version"], failed=None)
            self.forget(only_auto=True)
        elif said == "show":
            self._keep(ignored="", later=0)
        else:
            raise store.Invalid("Unknown answer")

    # --- making it ready ---

    async def fetch(self, version: str) -> None:
        """The files of the new version, checked and unpacked beside the program. Nothing of the program is touched."""
        latest = self.newer()
        if why := self.hindered():
            raise store.Invalid(
                {
                    "off": "Updating is turned off for this CalHarness (CALHARNESS_DISABLE_UPDATES). Whoever hosts it can update it by hand.",
                    "source": "This CalHarness runs from its source code. Get the new version with git pull.",
                    "start": "CalHarness was not started in a way that lets it restart itself.",
                }[why]
            )
        if not latest or latest["version"] != version:
            raise store.Invalid("There is another version now. Look at it first.")
        async with self._fetching:
            here = self.root / swap.FOLDER
            if (swap.read(here / "new" / swap.RELEASE) or {}).get("version") == version and (here / "whole").is_file():
                return
            kind, _, wanted = latest["digest"].partition(":")
            if not latest["file"].startswith(self.downloads):
                raise store.Invalid("This release has no file to update with.")
            if kind != "sha256" or not wanted:
                raise store.Invalid("GitHub gives no checksum for this release, so it is not used.")
            pack = here / "new.zip"
            try:
                here.mkdir(exist_ok=True)
                self.forget()  # Not while the files are only half there.
                (here / "whole").unlink(missing_ok=True)
                if await self._download(latest["file"], pack) != wanted.lower():
                    raise store.Invalid("The file is not the one that GitHub has the checksum of, so it is not used.")
                await asyncio.to_thread(unpack, pack, here / "new", version)
                (here / "whole").touch()
            except httpx2.HTTPError as error:
                raise store.Invalid("The new version could not be fetched from GitHub.") from error
            except zipfile.BadZipFile as error:
                raise store.Invalid("The file of this release is damaged.") from error
            except OSError as error:
                raise store.Invalid(f"The new version could not be written to {here}: {error}") from error
            finally:
                with contextlib.suppress(OSError):
                    pack.unlink(missing_ok=True)

    async def _download(self, url: str, target: Path) -> str:
        found, size = hashlib.sha256(), 0
        async with (
            httpx2.AsyncClient(trust_env=False, timeout=60, headers={"User-Agent": "CalHarness"}) as client,
            client.stream("GET", url, follow_redirects=True) as answer,
        ):
            if answer.status_code != 200:
                raise store.Invalid(f"GitHub answered with the error {answer.status_code}. Try again later.")
            with target.open("wb") as out:
                async for part in answer.aiter_bytes():
                    size += len(part)
                    if size > MOST:
                        raise store.Invalid("The release is too large.")
                    found.update(part)
                    out.write(part)
        return found.hexdigest()

    def go(self, version: str, auto: bool = False) -> None:
        """From now on the next start puts it in place."""
        swap.write(
            self.root / swap.FOLDER / "go.json",
            {"version": version, "database": str(self.config.db_path.resolve()), "auto": auto},
        )

    def forget(self, only_auto: bool = False) -> None:
        go = swap.wanted(self.root)
        if go and (go.get("auto") or not only_auto):
            (self.root / swap.FOLDER / "go.json").unlink(missing_ok=True)

    async def by_itself(self) -> None:
        """With `auto_update`: the newer version is ready for the next start. Not one that is ignored or did not work."""
        settings = await self.settings()
        self.choose(settings["update_channel"])
        latest = self.newer()
        if self.auto_off or not settings["auto_update"] or self.ready() != (latest or {}).get("version"):
            self.forget(only_auto=True)
        if self.auto_off or not settings["auto_update"]:
            return
        if not latest or self.hindered():
            return
        version = latest["version"]
        if version in (self.known["ignored"], (self.known["failed"] or {}).get("version"), self.ready()):
            return
        try:
            await self.fetch(version)
            self.go(version, auto=True)
        except (store.Invalid, OSError) as error:
            log.warning("CalHarness %s could not be made ready: %s", version, error)
        return
