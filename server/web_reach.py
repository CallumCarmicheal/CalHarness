"""Gets one page of the public internet, and nothing of this computer or the home network.

The model chooses the address, so it can be anything. Each name is looked up here, every address it has must be a public one, and the connection goes to
exactly the address that was checked: a name that answers differently a moment later gets nowhere. The same again after each redirect.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx2

SECONDS, REDIRECTS = 20, 5
LARGEST = 20_000_000  # Bytes, unpacked.
PORTS = {80, 443, 8080, 8443}
# What a common browser says, so that a page learns nothing about this program or its user.
AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:140.0) Gecko/20100101 Firefox/140.0"
HEADERS = {"User-Agent": AGENT, "Accept-Language": "en;q=0.8,*;q=0.5"}
INSIDE = [ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("2002::/16"), ipaddress.ip_network("2001::/32")]


class Unreachable(Exception):
    """The text says why, for the model."""


@dataclass
class Got:
    url: str  # Where it ended, after redirects.
    kind: str
    charset: str
    data: bytes


def public(address: str) -> bool:
    """Whether an IP address is one of the internet. Forms that can carry a private one inside are none."""
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and (ip.ipv4_mapped or any(ip in net for net in INSIDE)):
        return False
    return ip.is_global and not ip.is_multicast


def tidy(url: str) -> str:
    """The address as it is asked for and compared, or Unreachable when it is none of the web."""
    try:
        parts = urlsplit(url.strip())
        host, port = (parts.hostname or "").encode("idna").decode().lower().rstrip("."), parts.port
    except ValueError as error:
        raise Unreachable("This is not a web address.") from error
    if parts.scheme.lower() not in ("http", "https") or not host:
        raise Unreachable("Only full addresses that start with http:// or https:// can be opened.")
    if parts.username is not None or parts.password is not None:
        raise Unreachable("An address with a name or password in it is not opened.")
    if port is not None and port not in PORTS:
        raise Unreachable(f"Port {port} is not one of ordinary web pages.")
    at = f"[{host}]" if ":" in host else host
    usual = {"http": 80, "https": 443}[parts.scheme.lower()]
    return urlunsplit(
        (parts.scheme.lower(), at if port in (None, usual) else f"{at}:{port}", parts.path or "/", parts.query, "")
    )


async def look_up(host: str) -> str:
    """The address to connect to. One private address among several is enough to refuse all of them."""
    try:
        found = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except OSError as error:
        raise Unreachable(f"There is no site called {host}, or this computer is offline.") from error
    addresses = [str(f[4][0]) for f in found]
    if not addresses or not all(public(a) for a in addresses):
        raise Unreachable(f"{host} is on this computer or its network, not on the internet, so it is not opened.")
    return next((a for a in addresses if ":" not in a), addresses[0])


async def get(url: str) -> Got:
    """No cookies, no referrer, no proxy of the environment, and nothing is kept between two calls."""
    url = tidy(url)
    try:
        async with asyncio.timeout(SECONDS):
            for _ in range(REDIRECTS + 1):
                parts = urlsplit(url)
                host = parts.hostname or ""
                ip = await look_up(host)
                at = (f"[{ip}]" if ":" in ip else ip) + (f":{parts.port}" if parts.port else "")
                async with (
                    httpx2.AsyncClient(trust_env=False, follow_redirects=False, timeout=SECONDS) as client,
                    client.stream(
                        "GET",
                        urlunsplit((parts.scheme, at, parts.path, parts.query, "")),
                        headers={**HEADERS, "Host": parts.netloc},
                        extensions={"sni_hostname": host},
                    ) as answer,
                ):
                    if answer.status_code in (301, 302, 303, 307, 308) and "location" in answer.headers:
                        url = tidy(urljoin(url, answer.headers["location"]))
                        continue
                    if answer.status_code >= 400:
                        raise Unreachable(f"{host} answered with the error {answer.status_code}.")
                    data = bytearray()
                    async for piece in answer.aiter_bytes():
                        data += piece
                        if len(data) > LARGEST:
                            raise Unreachable("This is too large to be read.")
                    kind = answer.headers.get("content-type", "").split(";")[0].strip().lower()
                    return Got(url, kind, answer.charset_encoding or "", bytes(data))
    except TimeoutError as error:
        raise Unreachable("The site took too long to answer.") from error
    except httpx2.HTTPError as error:
        raise Unreachable(f"The site could not be reached ({type(error).__name__}).") from error
    except httpx2.InvalidURL as error:
        raise Unreachable("This is not a web address.") from error
    raise Unreachable("The site sends one from address to address without an end.")
