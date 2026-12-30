"""Unpacks the release into an empty folder and starts it with start-web.bat, without opening a browser. Stops only what it started.

Call: python scripts/dev/outofbox.py <folder with the release zips>. It must say 'new': True, and 401 for each route."""

import json
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

import psutil

d = pathlib.Path(tempfile.mkdtemp(prefix="release "))
zipfile.ZipFile(max(pathlib.Path(sys.argv[1]).glob("*.zip"), key=os.path.getmtime)).extractall(d)
app = d
with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
(app / ".env").write_text(
    (app / ".env.example").read_text().replace("#CALHARNESS_PORT=8765", f"CALHARNESS_PORT={port}")
)
env = {k: v for k, v in os.environ.items() if not k.startswith(("CALHARNESS", "VIRTUAL_ENV", "PYTHON"))}
env["BROWSER"] = "cmd.exe /c rem %s"
t = time.time()
p = subprocess.Popen(
    ["cmd.exe", "/c", str(app / "start-web.bat")],
    cwd=d,
    env=env,
    stdin=subprocess.DEVNULL,
    stdout=open(d / "out.txt", "w"),
    stderr=subprocess.STDOUT,
)


def get(path):
    return urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5).read()


try:
    while time.time() - t < 240:
        try:
            page = get("/")
            break
        except OSError:
            time.sleep(0.5)
        assert not p.poll(), (d / "out.txt").read_text()
    print(f"answers after {time.time() - t:.0f} s on port {port}; page {len(page)} bytes")
    print("me:", json.loads(get("/api/me")))
    for path in ("/api/settings", "/api/chats", "/api/plugins", "/api/about"):
        try:
            get(path)
            print("OPEN!", path)
        except urllib.error.HTTPError as e:
            print(path, e.code)
    js = page.decode().split('src="')[1].split('"')[0]
    print(js, len(get(js)))
    packages = {x.name.lower() for x in (app / ".venv" / "Lib" / "site-packages").iterdir()}
    assert "starlette" in packages and "textual" not in packages, "Only the terminal needs textual"
    print("made:", sorted(x.name for x in app.iterdir()), "| data:", sorted(x.name for x in (app / "data").iterdir()))
finally:
    # It goes on without a window, so this also tries the command that ends it.
    done = subprocess.run(
        ["cmd.exe", "/c", str(app / "bin" / "calharness.bat"), "stop"],
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    print("stop:", done.stdout.strip(), done.stderr.strip())
    stopped = "has stopped" in done.stdout
    if p.poll() is None:
        for c in psutil.Process(p.pid).children(recursive=True):
            c.kill()
        p.kill()
    print((d / "out.txt").read_text()[:600])
assert stopped, "calharness stop did not stop it"
# Alone it says what it can do, and fetches nothing. The terminal gets its own packages when it is asked for.
done = subprocess.run(
    ["cmd.exe", "/c", str(app / "bin" / "calharness.bat")],
    env=env,
    stdin=subprocess.DEVNULL,
    capture_output=True,
    text=True,
)
assert "serve" in done.stdout and not (app / ".venv" / "Lib" / "site-packages" / "textual").exists(), done
fetch = "from tui import packages; packages.fetch(); import tui.app"
done = subprocess.run(
    [str(app / ".venv" / "Scripts" / "python.exe"), "-c", fetch],
    cwd=app,
    env=env,
    stdin=subprocess.DEVNULL,
    capture_output=True,
    text=True,
)
print("terminal:", done.returncode, done.stderr.strip())
assert (app / ".venv" / "Lib" / "site-packages" / "textual").is_dir() and not done.returncode
