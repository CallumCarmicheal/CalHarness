"""HTTPS with a certificate of our own: what it says, that a device which trusts the authority gets in, and that plain HTTP is only for this computer."""

from __future__ import annotations

import datetime
import os
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

import httpx2
import pytest
from cryptography import x509

from server import certificate
from server.config import Config

from .conftest import MAIL, PASSWORD, free_port
from .test_browser import SHOTS, browser, expect, page
from .test_doors import DESK, ask, door

WANTED = ["localhost", "127.0.0.1", "desk", "desk.local", "192.168.1.5"]


def test_the_certificate_is_kept_until_it_has_to_change(tmp_path, monkeypatch):
    first = certificate.ready(tmp_path, WANTED)
    kept = lambda: ((tmp_path / "server.crt").read_bytes(), (tmp_path / "authority.crt").read_bytes())  # noqa: E731
    was = kept()
    assert first.new and first.fingerprint.count(":") == 31 and b"PRIVATE" not in was[1]
    assert not certificate.ready(tmp_path, WANTED).new and kept() == was
    # Another address: a new certificate, which devices trust already.
    again = certificate.ready(tmp_path, [*WANTED, "10.0.0.7"])
    assert not again.new and again.fingerprint == first.fingerprint and kept()[0] != was[0] and kept()[1] == was[1]
    # Soon over.
    was, now = kept(), certificate._now()
    monkeypatch.setattr(
        certificate, "_now", lambda: now + datetime.timedelta(days=certificate.DAYS - certificate.EARLY + 1)
    )
    assert not certificate.ready(tmp_path, WANTED).new and kept()[0] != was[0] and kept()[1] == was[1]
    # A name that the authority may not sign needs another one.
    assert certificate.ready(tmp_path, [*WANTED, "chat.example.com"]).new
    # A broken file is made anew.
    (tmp_path / "server.key").write_text("nothing")
    assert not certificate.ready(tmp_path, WANTED).new and certificate._read(tmp_path / "server.crt")
    top = x509.load_pem_x509_certificate((tmp_path / "authority.crt").read_bytes())
    limits = top.extensions.get_extension_for_class(x509.NameConstraints)
    assert limits.critical and "chat.example.com" in {str(s.value) for s in limits.value.permitted_subtrees}


@pytest.fixture(
    params=[{"HOST": "0.0.0.0"}, {"HTTP_HOST": "127.0.0.1", "HTTPS_HOST": "0.0.0.0"}], ids=["both", "https"]
)
def running(tmp_path, request):
    """The whole program, as start-web.bat has it, listening to the network with both, or with HTTPS alone."""
    port, tls = free_port(), free_port()
    out = open(tmp_path / "out.txt", "w+", encoding="utf-8")
    env = {
        **os.environ,
        "PYTHONIOENCODING": "utf-8",
        "CALHARNESS_DATA": str(tmp_path / "data"),
        "CALHARNESS_PORT": str(port),
        "CALHARNESS_HTTPS_PORT": str(tls),
        "CALHARNESS_HTTPS": "1",
        **{f"CALHARNESS_{k}": v for k, v in request.param.items()},
    }
    program = subprocess.Popen(
        [sys.executable, "-m", "server", "--child"],
        cwd=Path(__file__).parent.parent,
        env=env,
        stdin=subprocess.PIPE,
        stdout=out,
        stderr=subprocess.STDOUT,
    )
    said = lambda: (tmp_path / "out.txt").read_text("utf-8")  # noqa: E731
    until = time.time() + 40
    while "#setup=" not in said() and program.poll() is None and time.time() < until:
        time.sleep(0.1)
    try:
        yield port, tls, tmp_path / "data" / "https", said, program
    finally:
        program.stdin.close()
        try:
            program.wait(15)
        finally:
            program.kill()
            out.close()


def test_the_whole_program(running, request):
    apart = "https" in request.node.callspec.id
    port, tls, folder, said, program = running
    assert "#setup=" in said(), said()
    code = said().split("#setup=")[1].split()[0]
    authority = x509.load_pem_x509_certificate((folder / "authority.crt").read_bytes())
    assert authority.fingerprint(certificate.hashes.SHA256()).hex(":").upper() in said()
    trusting = ssl.create_default_context(cafile=str(folder / "authority.crt"))
    here = f"https://127.0.0.1:{tls}"
    with httpx2.Client(verify=trusting, trust_env=False) as web, httpx2.Client(trust_env=False) as plain:
        assert web.get(f"{here}/api/me").json()["setup"] and "cafile" not in said()
        made = web.post(
            f"{here}/api/setup",
            json={"code": code, "name": "Me", "email": MAIL, "password": PASSWORD},
            headers={"Origin": here},
        )
        assert made.is_success and "secure" not in made.headers["set-cookie"].lower()
        # By a name of this computer the cookie is for HTTPS only.
        name = f"https://{socket.gethostname().lower()}:{tls}"
        entered = web.post(
            f"{here}/api/session",
            json={"login": MAIL, "password": PASSWORD},
            headers={"Origin": name, "Host": name[8:]},
        )
        assert entered.is_success and "; Secure" in entered.headers["set-cookie"]
        told = web.get(f"{here}/api/https").json()
        assert told["on"] and told["network"] and not told["own"] and name in told["addresses"]
        # A live stream comes through as well.
        with web.stream("GET", f"{here}/api/tasks/events") as events:
            assert events.status_code in (200, 404)
        assert plain.get(f"http://127.0.0.1:{port}/api/me").status_code == 200  # This computer still gets in as before.
        lan = next((a.split("//")[1].rsplit(":", 1)[0] for a in told["addresses"][1:]), None)
        if lan and lan[0].isdigit():
            if apart:
                with pytest.raises(httpx2.TransportError):
                    plain.get(f"http://{lan}:{port}/s/abc?x=1", timeout=3)
                assert f"open https://{lan}:{tls}/calharness.crt there" in said()
            else:
                sent = plain.get(f"http://{lan}:{port}/s/abc?x=1")
                assert sent.status_code == 307 and sent.headers["location"] == f"https://{lan}:{tls}/s/abc?x=1"
                assert (
                    plain.get(f"http://{lan}:{port}/calharness.crt").content == (folder / "authority.crt").read_bytes()
                )
            assert web.get(f"https://{lan}:{tls}/calharness.crt").content == (folder / "authority.crt").read_bytes()
            assert web.get(f"https://{lan}:{tls}/api/me").status_code == 200
        with pytest.raises(httpx2.ConnectError):  # A device that does not trust it.
            plain.get(f"{here}/api/me")
        for path in ("/https/authority.key", "/data/https/authority.key", "/authority.key"):
            assert b"PRIVATE" not in web.get(here + path).content
    program.stdin.close()
    assert program.wait(15) == 0


def test_without_it_nothing_changes(door):
    start, seen = door
    port, owner = start(host="0.0.0.0")
    seen.update(server=DESK)
    assert ask(port, host=DESK).status_code == 200 and ask(port, path="/calharness.crt").status_code == 404
    assert owner.call("GET", "/api/https") == {
        "on": False,
        "network": True,
        "own": False,
        "fingerprint": "",
        "addresses": [],
    }


def test_the_settings(monkeypatch, tmp_path):
    (tmp_path / ".env").write_text("")
    monkeypatch.setenv("CALHARNESS_ENV", str(tmp_path / ".env"))  # Not the one of whoever runs the tests.

    def config(**given):
        for key in (
            "HOST",
            "HTTP_HOST",
            "HTTPS_HOST",
            "HTTPS",
            "HTTPS_PORT",
            "HTTPS_NAMES",
            "HTTPS_CERT",
            "HTTPS_KEY",
            "PORT",
        ):
            monkeypatch.setenv(f"CALHARNESS_{key}", given.get(key, ""))
        return Config()

    plain = config()
    assert not plain.https and plain.https_port == plain.port + 1 and plain.https_files is None
    assert config(HTTPS="1", HTTPS_NAMES="Chat.lan, 100.1.1.1").https_names == ["chat.lan", "100.1.1.1"]
    # An address for each, or one for both.
    at = lambda c: (c.host, c.https_host, c.reached)  # noqa: E731
    assert at(plain) == ("127.0.0.1",) * 3 and at(config(HOST="0.0.0.0", HTTPS="1")) == ("0.0.0.0",) * 3
    assert at(config(HTTP_HOST="localhost", HTTPS_HOST="0.0.0.0", HTTPS="1")) == ("127.0.0.1", "0.0.0.0", "0.0.0.0")
    assert (
        at(config(HOST="0.0.0.0", HTTP_HOST="127.0.0.1", HTTPS="1")) == ("127.0.0.1", "0.0.0.0", "0.0.0.0")
        and config(HTTPS_HOST="0.0.0.0").reached == "127.0.0.1"
    )
    for wrong in ({"HTTP_HOST": "0.0.0.0", "HTTPS": "1"}, {"HTTPS_HOST": "x"}):
        with pytest.raises(SystemExit, match="HTTPS_HOST"):
            config(**wrong)
    (tmp_path / "a.pem").write_text("x")
    for wrong in (
        {"HTTPS_PORT": "8765", "PORT": "8765"},
        {"HTTPS_PORT": "x"},
        {"HTTPS_CERT": str(tmp_path / "a.pem")},
        {"HTTPS_CERT": str(tmp_path / "a.pem"), "HTTPS_KEY": str(tmp_path / "none.pem")},
    ):
        with pytest.raises(SystemExit):
            config(**wrong)


def test_the_page_says_how_to_trust_it(page, client):
    page.goto(client.base)
    page.route(
        "**/api/https",
        lambda r: r.fulfill(
            json={
                "on": True,
                "network": True,
                "own": False,
                "fingerprint": ":".join(["AB"] * 32),
                "addresses": ["https://desk:8766", "https://192.168.1.5:8766"],
            }
        ),
    )
    page.get_by_role("button", name="Settings", exact=True).click()
    group = page.get_by_role("dialog", name="Settings")
    group.locator(".fingerprint").scroll_into_view_if_needed()
    expect(group.get_by_role("link", name="Certificate")).to_have_attribute("href", "/calharness.crt")
    expect(group).to_contain_text("https://192.168.1.5:8766")
    page.wait_for_timeout(400)
    page.screenshot(path=SHOTS / "settings-https.png")
