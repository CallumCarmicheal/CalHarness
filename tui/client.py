"""The connection to the server: the same requests as the page makes, and the session of the user."""

from __future__ import annotations

import json
import os
import ssl
import sys
import tempfile
import time
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx2

from .options import folder

ROOT = Path(__file__).resolve().parent.parent
PICTURE_MOST = 40 * 1024 * 1024
LOCAL = {"127.0.0.1", "localhost", "::1"}
AGENT = f"CalHarness-Terminal ({ {'win32': 'Windows', 'darwin': 'Mac OS'}.get(sys.platform, 'Linux') })"


class Failed(Exception):
    """What went wrong, in words for the user. `code` is 0 when nobody answered."""

    def __init__(self, text: str, code: int = 0):
        super().__init__(text)
        self.code = code


def _env() -> dict[str, str]:
    file = Path(os.environ.get("CALHARNESS_ENV", "").strip().strip('"') or ROOT / ".env")
    try:
        lines = file.read_text("utf-8-sig").splitlines()
    except OSError:
        return {}
    pairs = (
        line.strip().removeprefix("export ").partition("=")
        for line in lines
        if "=" in line and not line.lstrip().startswith("#")
    )
    return {k.strip(): v.strip().strip("\"'") for k, _, v in pairs}


def own_address() -> str:
    """Of the CalHarness in this folder, which can be started from here."""
    return f"http://127.0.0.1:{os.environ.get('CALHARNESS_PORT') or _env().get('CALHARNESS_PORT') or 8765}"


def given_address() -> str:
    """CALHARNESS_URL, or the CalHarness of this folder."""
    return os.environ.get("CALHARNESS_URL") or own_address()


def _chosen() -> Path:
    return folder() / "server.json"


def usual_address() -> str:
    """The one that was chosen in the app. One that is given anew, such as another CALHARNESS_URL, counts more."""
    given = given_address()
    try:
        kept = json.loads(_chosen().read_text("utf-8"))
        return tidy_address(kept["address"]) if kept["in_place_of"] == given else given
    except (OSError, ValueError, KeyError, TypeError, Failed):
        return given


def remember_address(address: str) -> None:
    """For the next start."""
    file, given = _chosen(), given_address()
    if address == tidy_address(given):
        return file.unlink(missing_ok=True)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"address": address, "in_place_of": given}), "utf-8")
    return None


def tidy_address(given: str) -> str:
    """Only what names the server: http://host:port."""
    parts = urlsplit(given if "://" in given else f"http://{given}")
    _ = parts.port  # Not a number: ValueError.
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
        raise Failed(f"{given!r} is no address of CalHarness. It looks like http://127.0.0.1:8765")
    return f"{parts.scheme}://{parts.netloc}".lower()


def put_in_place(new: Path, file: Path) -> None:
    """Windows refuses this for the moment in which another terminal reads the file."""
    for left in range(20, -1, -1):
        try:
            new.replace(file)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.02)


class Sessions:
    """The cookies of each server, never a password. A session can be ended from the page, under "Your account"."""

    def __init__(self) -> None:
        self.file = folder() / "sessions.json"

    def _all(self) -> dict[str, dict[str, str]]:
        try:
            found = json.loads(self.file.read_text("utf-8"))
            return found if isinstance(found, dict) else {}
        except (OSError, ValueError):
            return {}

    def of(self, address: str) -> dict[str, str]:
        found = self._all().get(address)
        return {str(k): str(v) for k, v in found.items()} if isinstance(found, dict) else {}

    def keep(self, address: str, cookies: dict[str, str]) -> None:
        kept = self._all()
        if kept.get(address, {}) == cookies:
            return
        kept.pop(address, None)
        if cookies:
            kept[address] = cookies
        self.file.parent.mkdir(parents=True, exist_ok=True)
        # Made for this user alone from the start, and with a name of its own, as another terminal may save too.
        at, name = tempfile.mkstemp(dir=self.file.parent, prefix="sessions-", suffix=".new")
        with os.fdopen(at, "w", encoding="utf-8") as out:
            json.dump(kept, out)
        try:
            put_in_place(Path(name), self.file)
        finally:
            Path(name).unlink(missing_ok=True)


class Client:
    def __init__(self, address: str = "", certificate: str = ""):
        self.address = tidy_address(address or usual_address())
        self.sessions = Sessions()
        parts = urlsplit(self.address)
        self.local = parts.hostname in LOCAL
        self.own = self.address == own_address()
        self.open_to_others = parts.scheme == "http" and not self.local
        self.certificate = certificate = certificate or os.environ.get("CALHARNESS_CERTIFICATE", "")
        try:
            verify: Any = ssl.create_default_context(cafile=certificate) if certificate else True
        except (OSError, ssl.SSLError) as error:
            raise Failed(f"The certificate {certificate} cannot be used: {error}") from None
        self.http = httpx2.AsyncClient(
            base_url=self.address,
            trust_env=False,
            verify=verify,
            cookies=self.sessions.of(self.address),
            follow_redirects=False,
            headers={"Origin": self.address, "User-Agent": AGENT},
            timeout=httpx2.Timeout(30, connect=5),
        )

    async def close(self) -> None:
        await self.http.aclose()

    def _keep(self, response: httpx2.Response | None = None) -> None:
        # One from the file has no host, and would stay beside the new one or after it was taken back.
        for said in response.headers.get_list("set-cookie") if response else []:
            name = said.partition("=")[0].strip()
            for c in [c for c in self.http.cookies.jar if c.name == name and not c.domain]:
                self.http.cookies.jar.clear(c.domain, c.path, c.name)
        self.sessions.keep(self.address, {c.name: c.value for c in self.http.cookies.jar if c.value})

    @staticmethod
    def _problem(response: httpx2.Response) -> Failed:
        try:
            said = response.json().get("error")
        except (ValueError, AttributeError):
            said = None
        return Failed(str(said or f"The request failed ({response.status_code})."), response.status_code)

    def _unreachable(self, error: Exception) -> Failed:
        if "CERTIFICATE_VERIFY_FAILED" in str(error):
            return Failed(
                f"The certificate of {self.address} is not trusted here. Save it from {self.address}/calharness.crt, make sure that it is yours, and name the file with --certificate."
            )
        return Failed(f"CalHarness does not answer at {self.address}.")

    async def call(self, method: str, path: str, body: Any = None, wait: float = 30) -> Any:
        try:
            response = await self.http.request(
                method,
                f"/api{path}",
                **({} if method == "GET" else {"json": body if body is not None else {}}),
                timeout=httpx2.Timeout(wait, connect=5),
            )
        except httpx2.HTTPError as error:
            raise self._unreachable(error) from None
        if response.has_redirect_location:
            raise Failed(
                f"This address leads elsewhere: {tidy_address(response.headers['location'])}. Start with --server and that one.",
                response.status_code,
            )
        if response.status_code >= 400:
            raise self._problem(response)
        if "set-cookie" in response.headers:
            self._keep(response)
        try:
            return response.json()
        except ValueError:
            raise Failed(f"What answers at {self.address} is not CalHarness.") from None

    async def load(self, method: str, path: str, body: Any, file: Path) -> int:
        """Writes what comes into a file, never over one that is there, and gives its size. Nothing stays of one that broke off."""
        try:
            async with self.http.stream(
                method,
                f"/api{path}",
                **({} if method == "GET" else {"json": body}),
                timeout=httpx2.Timeout(600, connect=5),
            ) as response:
                if response.status_code != 200:
                    await response.aread()
                    raise self._problem(response)
                with file.open("xb") as out:
                    try:
                        async for more in response.aiter_bytes():
                            out.write(more)
                        return out.tell()
                    except BaseException:
                        out.close()
                        file.unlink(missing_ok=True)
                        raise
        except httpx2.HTTPError as error:
            raise self._unreachable(error) from None

    async def live_page(self) -> tuple[str, str]:
        """The empty page for the HTML of a reply, and the rules it comes with."""
        try:
            response = await self.http.get("/live")
        except httpx2.HTTPError as error:
            raise self._unreachable(error) from None
        if response.status_code != 200:
            raise self._problem(response)
        return response.text, response.headers.get("content-security-policy", "")

    async def picture(self, url: str) -> bytes:
        """A picture of the server, never one from elsewhere."""
        try:
            async with self.http.stream("GET", url) as response:
                if response.status_code != 200:
                    await response.aread()
                    raise self._problem(response)
                data = bytearray()
                async for more in response.aiter_bytes():
                    data += more
                    if len(data) > PICTURE_MOST:
                        raise Failed("It is too large to show here.", 413)
                return bytes(data)
        except httpx2.HTTPError as error:
            raise self._unreachable(error) from None

    async def events(self, path: str) -> AsyncIterator[dict[str, Any]]:
        """Server-sent events. Split by hand, since a chat can contain characters that other splitters take for the end of a line."""
        try:
            # There is a sign of life every 15 seconds.
            async with self.http.stream("GET", f"/api{path}", timeout=httpx2.Timeout(45, connect=5)) as response:
                if response.status_code != 200:
                    await response.aread()
                    raise self._problem(response)
                rest = bytearray()
                async for more in response.aiter_bytes():
                    rest += more
                    *lines, rest = rest.split(b"\n")
                    for line in lines:
                        if line.startswith(b"data:"):
                            yield json.loads(line[5:])
        except httpx2.HTTPError as error:
            raise self._unreachable(error) from None

    # --- users ---

    async def me(self) -> dict[str, Any]:
        return await self.call("GET", "/me")

    async def sign_in(self, login: str, password: str) -> None:
        await self.call("POST", "/session", {"login": login, "password": password})

    async def sign_out(self) -> None:
        await self.call("DELETE", "/session")  # Its cookie goes with the answer. Others who are signed in here stay.

    async def lock(self) -> None:
        """Nothing is answered to this terminal until the password is given."""
        await self.call("POST", "/session/lock")

    async def unlock(self, password: str) -> None:
        await self.call("POST", "/session/unlock", {"password": password})

    async def park(self) -> None:
        """Makes room for someone else, and stays signed in."""
        await self.call("POST", "/session/park")

    async def resume(self, user: str) -> None:
        await self.call("POST", "/session/resume", {"user": user})
