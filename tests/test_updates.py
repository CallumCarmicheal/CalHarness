"""Newer versions: looking for them, who is told, putting one in place, and going back. GitHub is always a stand-in on this computer."""

import hashlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx2
import pytest

from server import starter, swap, updates
from server.config import Config, update_locks

from .conftest import PASSWORD, Client, free_port
from .test_compaction import wait_for

ROOT = Path(__file__).resolve().parent.parent


class GitHub:
    """Answers as GitHub does, with one release."""

    def __init__(self):
        self.port, self.files, self.asked = free_port(), {}, []
        me = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                me.asked.append(self.path)
                body = me.files.get(self.path)
                self.send_response(200 if body is not None else 404)
                self.end_headers()
                self.wfile.write(body or b"{}")

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.latest = f"http://127.0.0.1:{self.port}/latest"
        self.downloads = f"http://127.0.0.1:{self.port}/files/"

    def release(self, version: str, pack: bytes, digest: str | None = None, name: str = "", **more) -> None:
        name = name or f"CalHarness-{version}-abc1234.zip"
        said = {
            **more,
            "tag_name": f"v{version}",
            "published_at": "2026-12-31T10:00:00Z",
            "body": "## Better\n- Everything",
            "html_url": "https://github.com/CallumCarmicheal/CalHarness/releases/tag/v" + version,
            "assets": [
                {
                    "name": name,
                    "browser_download_url": self.downloads + name,
                    "size": len(pack),
                    "digest": digest or f"sha256:{hashlib.sha256(pack).hexdigest()}",
                }
            ],
        }
        self.files = {"/latest": json.dumps([said]).encode(), f"/files/{name}": pack}


@pytest.fixture
def github():
    here = GitHub()
    yield here
    here.server.shutdown()
    here.server.server_close()


def packed(files: dict[str, str]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as pack:
        for name, text in files.items():
            pack.writestr(name, text)
    return out.getvalue()


def version(number: str, **files: str) -> dict[str, str]:
    """The files of a small version. `a__py="x"` is the file a.py."""
    named = {k.replace("__", "."): v for k, v in files.items()}
    names = sorted([*named, swap.RELEASE])
    return {**named, swap.RELEASE: json.dumps({"version": number, "files": names})}


def put(folder: Path, files: dict[str, str]) -> None:
    for name, text in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text)


@pytest.fixture
def program(tmp_path):
    """A program folder with version 1.0.0, its data, and something of the user's own."""
    root = tmp_path / "program"
    put(root, version("1.0.0", main__py="old", gone__py="old", same__py="same"))
    put(root, {"plugins/mine/plugin.json": "mine", ".env": "mine", "data/note.txt": "mine"})
    with sqlite3.connect(root / "data" / "chat.db") as c:
        c.execute("CREATE TABLE t(x)")
        c.execute("INSERT INTO t VALUES ('old')")
    c.close()
    return root


def files_of(root: Path) -> dict[str, str]:
    return {
        p.relative_to(root).as_posix(): p.read_text()
        for p in root.rglob("*")
        if p.is_file() and p.suffix != ".db" and swap.FOLDER not in p.parts
    }


def in_database(root: Path) -> list[str]:
    c = sqlite3.connect(root / "data" / "chat.db")
    found = [x for (x,) in c.execute("SELECT x FROM t")]
    c.close()
    return found


def wanted(root: Path, files: dict[str, str], number: str = "1.1.0", **more) -> None:
    put(root / swap.FOLDER / "new", files)
    swap.write(root / swap.FOLDER / "go.json", {"version": number, "database": str(root / "data" / "chat.db"), **more})


NEW = version("1.1.0", main__py="new", more__py="new", same__py="same")


def test_the_new_files_come_in_and_what_is_the_users_stays(program):
    wanted(program, NEW)
    assert swap.begin(program) == "1.1.0"
    now = files_of(program)
    assert now["main.py"] == now["more.py"] == "new" and "gone.py" not in now
    assert now["plugins/mine/plugin.json"] == now[".env"] == now["data/note.txt"] == "mine"
    assert swap.on_trial(program) and (program / "data" / swap.COPY).is_file()
    assert swap.settle(program) is None  # It has started, so nothing of the old one is kept.
    assert not (program / swap.FOLDER).exists() and not (program / "data" / swap.COPY).exists()
    assert files_of(program) == now


def test_going_back_leaves_everything_as_it_was(program):
    before = files_of(program)
    wanted(program, NEW)
    swap.begin(program)
    c = sqlite3.connect(program / "data" / "chat.db")
    c.execute("INSERT INTO t VALUES ('of the new version')")
    c.commit()
    c.close()
    swap.back(program, "It did not start")
    assert files_of(program) == before and in_database(program) == ["old"]
    assert not swap.on_trial(program) and not swap.wanted(program)
    assert swap.settle(program) == {"version": "1.1.0", "why": "It did not start"}
    assert not (program / swap.FOLDER).exists()


def test_a_computer_that_goes_off_in_the_middle(program, monkeypatch):
    before = files_of(program)
    wanted(program, NEW)
    copy, left = swap._copy, [6]  # The old files are kept by then, and some of the new ones are in place.

    def breaks(source, target):
        left[0] -= 1
        if not left[0]:
            raise KeyboardInterrupt
        copy(source, target)

    monkeypatch.setattr(swap, "_copy", breaks)
    with pytest.raises(KeyboardInterrupt):
        swap.begin(program)
    monkeypatch.setattr(swap, "_copy", copy)
    assert swap.on_trial(program) and swap.wanted(program)
    swap.begin(program)  # The next start goes on with it.
    assert files_of(program)["more.py"] == "new"
    swap.back(program, "")
    assert files_of(program) == before


def test_a_file_that_cannot_be_written(program, monkeypatch, capsys):
    """Such as one that another program holds open on Windows. The version that is there starts all the same."""
    monkeypatch.setattr(starter, "ROOT", program)
    before = files_of(program)
    wanted(program, NEW)
    copy = swap._copy

    def refuses(source, target):
        if target == program / "more.py" or target == program / "same.py":
            raise PermissionError("held open")
        copy(source, target)

    monkeypatch.setattr(swap, "_copy", refuses)
    starter.update()
    assert files_of(program) == before and "held open" in swap.settle(program)["why"]


def test_names_that_no_version_may_have():
    for name in ("server/app.py", ".env.example", "web/dist/assets/a-b.js", "bin/calharness"):
        assert swap.allowed(name), name
    for name in ("", "/etc/x", "../x", "a/../../x", "C:/x", "a\\b", "data/chat.db", "DATA/x", ".env", ".venv/x", ".update/go.json", "a./x"):  # fmt: skip
        assert not swap.allowed(name), name


def test_the_starter_puts_it_in_place_and_goes_back(program, monkeypatch, capsys):
    """The server is a small program: version 1.1.0 ends at once with an error."""
    monkeypatch.setattr(starter, "ROOT", program)
    monkeypatch.setattr(starter.signal, "signal", lambda *_: None)
    server = "import sys, pathlib; pathlib.Path('log').open('a').write('{0} '); sys.exit({1})"
    (program / "main.py").write_text(server.format("old", 0))
    wanted(program, {**NEW, "main.py": server.format("new", 1)})
    assert starter.run([sys.executable, "main.py"], [], None) == 0
    assert (program / "log").read_text() == "new old "
    assert "did not start" in capsys.readouterr().out
    assert swap.settle(program)["version"] == "1.1.0"


def test_a_version_that_cannot_be_put_in_place(program, monkeypatch):
    monkeypatch.setattr(starter, "ROOT", program)
    before = files_of(program)
    wanted(program, NEW, number="1.2.0")  # Not what was unpacked.
    starter.update()
    assert files_of(program) == before and swap.settle(program)["version"] == "1.2.0"


@pytest.mark.parametrize(
    ("lock", "auto", "done"),
    [
        ("CALHARNESS_DISABLE_AUTOUPDATE", True, False),
        ("CALHARNESS_DISABLE_AUTOUPDATE", False, True),
        ("CALHARNESS_DISABLE_UPDATES", True, False),
        ("CALHARNESS_DISABLE_UPDATES", False, False),
    ],
)
def test_what_the_env_file_says_counts_at_the_next_start_too(program, monkeypatch, lock, auto, done):
    monkeypatch.setattr(starter, "ROOT", program)
    monkeypatch.setenv(lock, "1")
    wanted(program, NEW, auto=auto)
    starter.update()
    assert (files_of(program)["main.py"] == "new") is done and not swap.wanted(program)


def test_the_two_lines_of_the_env_file(monkeypatch):
    assert update_locks() == (False, False)
    monkeypatch.setenv("CALHARNESS_DISABLE_AUTOUPDATE", "1")
    assert update_locks() == (False, True)
    monkeypatch.setenv("CALHARNESS_DISABLE_AUTOUPDATE", "0")
    monkeypatch.setenv("CALHARNESS_DISABLE_UPDATES", "1")
    assert update_locks() == (True, True)


def test_which_version_is_newer():
    assert updates.numbers("v0.10.0") > updates.numbers("0.9.1") > updates.numbers("0.9")
    assert updates.numbers("1.0") == updates.numbers("1.0.0")
    assert updates.numbers("nightly") == updates.numbers("1.0-beta") == ()


def test_the_newest_of_each_channel():
    def one(tag: str, **more) -> dict:
        return {"tag_name": tag, "html_url": "https://github.com/x", "assets": [], **more}

    said = [one("nightly"), one("v0.9.1"), one("v0.10.0", prerelease=True), one("v0.11.0", draft=True)]
    assert {k: v["version"] for k, v in updates.newest(said).items()} == {"stable": "0.9.1", "prerelease": "0.10.0"}
    said.append(one("v1.0.0"))  # Newer than any pre-release, so it is for both.
    assert {v["version"] for v in updates.newest(said).values()} == {"1.0.0"}
    assert updates.newest([]) == updates.newest([one("nightly")]) == {}


# --- in the app -----------------------------------------------------------


@pytest.fixture
def told(client, github, program):
    """The updates of the running app, as those of a release 1.0.0 in the folder `program`."""
    u = client.served.app.state.api.updates
    u.root, u.latest_at, u.downloads, u.can_restart = program, github.latest, github.downloads, True
    u.about = lambda: {"version": "1.0.0", "release": True}
    github.release("1.1.0", packed(NEW))
    return u


def look(client, u=None):
    if u:
        u.known["looked"] = 0
    return client.call("POST", "/api/updates/look")


def test_the_notice_and_its_answers(client, github, told):
    assert client.call("GET", "/api/updates")["newer"] is None and not github.asked  # Nobody looked yet.
    said = look(client)
    assert said["newer"]["version"] == "1.1.0" and said["notice"] and "Everything" in said["newer"]["notes"]
    look(client)
    assert len(github.asked) == 1  # Not again within a few seconds.

    assert not client.call("POST", "/api/updates/answer", {"answer": "later"})["notice"]
    told.known["later"] = 0  # The next day.
    assert client.call("GET", "/api/updates")["notice"]
    said = client.call("POST", "/api/updates/answer", {"answer": "ignore"})
    assert said["ignored"] and not said["notice"] and said["newer"]
    assert client.call("POST", "/api/updates/answer", {"answer": "show"})["notice"]
    client.call("POST", "/api/updates/answer", {"answer": "ignore"})
    github.release("1.2.0", packed(NEW))
    assert look(client, told)["notice"]  # That was another version.

    github.release("1.0.0", packed(NEW))
    assert look(client, told)["newer"] is None
    github.files = {}
    said = look(client, told)
    assert said["newer"] is None and not said["error"]
    github.files = {"/latest": b"{}"}
    assert "does not understand" in look(client, told)["error"]


def test_only_an_administrator_is_told(client, told):
    client.call("POST", "/api/users", {"name": "Bob", "email": "bob@example.com", "password": PASSWORD})
    bob = Client(client.served.port)
    bob.call("POST", "/api/session", {"login": "bob@example.com", "password": PASSWORD})
    bob.call("GET", "/api/updates", expect=403)
    bob.call("POST", "/api/updates", {"version": "1.1.0"}, expect=403)
    bob.call("POST", "/api/updates/answer", {"answer": "later"}, expect=403)
    assert look(bob)["newer"]["version"] == "1.1.0"  # But everyone may look.


def restarts(client) -> list:
    asked = []
    client.served.app.state.restart = lambda: asked.append(True)
    return asked


def test_update_fetches_and_restarts(client, github, told, program):
    asked = restarts(client)
    look(client)
    assert not swap.wanted(program)  # Never by itself.
    client.call("POST", "/api/chats", {"temporary": True}, expect=None)
    answer = client.call("POST", "/api/updates", {"version": "1.1.0"})
    assert answer["lost"]["temporary"] and not asked and not swap.wanted(program)
    client.call("POST", "/api/updates", {"version": "1.1.0", "force": True}, expect=202)
    wait_for(lambda: asked, "the restart")
    assert sum("/files/" in path for path in github.asked) == 1  # It was there already.
    assert swap.wanted(program)["version"] == "1.1.0" and files_of(program)["main.py"] == "old"
    swap.begin(program)
    assert files_of(program)["main.py"] == "new"


@pytest.mark.parametrize("what", ["checksum", "none", "outside", "version", "damaged", "name"])
def test_a_release_that_is_not_right_is_not_used(client, github, told, program, what):
    asked = restarts(client)
    files, digest, name = NEW, None, ""
    if what == "checksum":
        digest = "sha256:" + "0" * 64
    if what == "none":
        digest = "-"
    if what == "outside":
        files = {**NEW, "../outside.txt": "x"}
    if what == "version":
        files = version("9.9.9", main__py="new")
    if what == "name":
        name = "something-else.zip"
    github.release("1.1.0", b"no zip" if what == "damaged" else packed(files), digest, name)
    look(client)
    client.call("POST", "/api/updates", {"version": "1.1.0", "force": True}, expect=400)
    assert not asked and not swap.wanted(program) and files_of(program)["main.py"] == "old"
    assert not (program / "outside.txt").exists() and not (program / swap.FOLDER / "outside.txt").exists()


def test_what_cannot_update_itself_says_so(client, github, told):
    asked = restarts(client)
    for changes, why in (({"off": True}, "off"), ({"can_restart": False}, "start")):
        before = {k: getattr(told, k) for k in changes}
        for k, v in changes.items():
            setattr(told, k, v)
        said = look(client, told)
        assert said["newer"] and said["hindered"] == why and said["notice"] is (why != "off")
        client.call("POST", "/api/updates", {"version": "1.1.0", "force": True}, expect=400)
        for k, v in before.items():
            setattr(told, k, v)
    told.about = lambda: {"version": "1.0.0", "release": False}
    assert look(client, told)["hindered"] == "source"
    client.call("POST", "/api/updates", {"version": "1.1.0", "force": True}, expect=400)
    assert not asked


def test_by_itself_only_when_turned_on(client, told, program):
    assert client.call("GET", "/api/settings")["auto_update"] is False
    asked = restarts(client)
    look(client)
    assert not told.ready()
    client.call("PATCH", "/api/settings", {"auto_update": True})
    wait_for(told.ready, "the new version")
    assert client.call("GET", "/api/updates")["ready"] == "1.1.0" and not asked  # It never restarts for that.
    client.call("PATCH", "/api/settings", {"auto_update": False})
    wait_for(lambda: not told.ready(), "that it is taken back")
    client.call("PATCH", "/api/settings", {"auto_update": True})
    wait_for(told.ready, "the new version")
    client.call("POST", "/api/updates/answer", {"answer": "ignore"})
    look(client, told)
    assert not told.ready()
    client.call("POST", "/api/updates/answer", {"answer": "show"})
    told.auto_off = True
    look(client, told)
    assert not told.ready()
    told.auto_off = False
    told.known["failed"] = {"version": "1.1.0", "why": ""}
    look(client, told)
    assert not told.ready()  # Not over and over.


def test_stable_or_pre_release(client, github, told):
    channel = lambda to: client.call("PATCH", "/api/settings", {"update_channel": to})  # noqa: E731
    newer = lambda: client.call("GET", "/api/updates")["newer"]  # noqa: E731
    client.call("PATCH", "/api/settings", {"update_channel": "nightly"}, expect=400)
    github.release("1.1.0", packed(NEW), prerelease=True)
    client.call("PATCH", "/api/settings", {"auto_update": True})
    assert look(client)["newer"]["version"] == "1.1.0"
    wait_for(told.ready, "the new version")
    channel("stable")
    assert newer() is None
    wait_for(lambda: not told.ready(), "that the pre-release is not put in place")
    channel("prerelease")
    assert newer()["version"] == "1.1.0" and len([p for p in github.asked if p == "/latest"]) == 1
    wait_for(told.ready, "the new version again")


def test_the_env_file_ends_the_looking(tmp_path, monkeypatch):
    monkeypatch.setenv("CALHARNESS_DISABLE_UPDATES", "1")
    u = updates.Updates(Config(data_dir=tmp_path / "data"), None)
    u.root = tmp_path
    u.start()
    assert u._task is None and u.shown()["hindered"] == "off"


# --- all of it ------------------------------------------------------------


@pytest.mark.parametrize("works", [True, False])
def test_a_real_update(tmp_path, github, works):
    """A copy of this program as version 1.0.0 updates itself, once to one that starts and once to one that does not."""
    root = tmp_path / "program"
    for part in ("server", "plugins/forge"):
        shutil.copytree(ROOT / part, root / part, ignore=shutil.ignore_patterns("__pycache__", "*.zip"))
    put(root, {"requirements.txt": "", "web/dist/index.html": "<p>old"})
    code = (root / "server/updates.py").read_text("utf-8")
    code = code.replace(updates.LATEST, github.latest).replace(updates.DOWNLOADS, github.downloads)
    (root / "server/updates.py").write_text(code, "utf-8")
    names = sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
    files = {n: (root / n).read_text("utf-8") for n in names if Path(n).suffix not in (".png", ".ico")}
    (root / swap.RELEASE).write_text(json.dumps({"version": "1.0.0", "commit": "old", "files": names}))
    files |= {swap.RELEASE: json.dumps({"version": "1.1.0", "commit": "new"}), "web/dist/index.html": "<p>new"}
    if not works:
        files["server/app.py"] = "raise RuntimeError('broken')\n"
    github.release("1.1.0", packed(files))

    port, data = free_port(), tmp_path / "data"
    env = {**os.environ, "CALHARNESS_PORT": str(port), "CALHARNESS_DATA": str(data), "PYTHONIOENCODING": "utf-8"}
    out = tmp_path / "out.txt"
    with out.open("wb") as file:
        runs = subprocess.Popen(
            [sys.executable, "-m", "server"], cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=file, stderr=file
        )
    client = Client(port)

    def about():
        try:
            return client.call("GET", "/api/about")
        except (httpx2.HTTPError, AssertionError):
            return None

    try:
        wait_for(lambda: "If the page asks" in out.read_text("utf-8"), "the server")
        shown = next(line for line in out.read_text("utf-8").splitlines() if line.startswith("If the page asks"))
        client.enter(shown.split(": ")[1].strip())
        chat = client.call("POST", "/api/chats", {"title": "Kept"})["id"]
        first = about()
        assert first["version"] == "1.0.0"
        assert client.call("POST", "/api/updates/look")["newer"]["version"] == "1.1.0"
        client.call("POST", "/api/updates", {"version": "1.1.0", "force": True}, expect=202)
        until = time.time() + 60
        while not (now := about()) or now["started"] == first["started"]:
            assert time.time() < until and runs.poll() is None, out.read_text("utf-8")
            time.sleep(0.2)
        assert now["version"] == ("1.1.0" if works else "1.0.0"), out.read_text("utf-8")
        assert ("new" if works else "old") in client.http.get("/").text
        assert client.state(chat)
        failed = client.call("GET", "/api/updates")["failed"]
        assert failed is None if works else failed["version"] == "1.1.0"
        assert not (root / swap.FOLDER).exists() and not (data / swap.COPY).exists()
    finally:
        runs.kill()  # The server notices that its starter is gone.
    wait_for(lambda: about() is None, "the end")
