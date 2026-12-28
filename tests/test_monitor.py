"""The monitor: LM Studio's log, our own requests, and how the two are put together."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import psutil

from server.hardware import Hardware
from server.lmlog import LogReader
from server.programs import Process, Program, Reader, Table, grouped


class EngineLog:
    """Writes what LM Studio's engine writes."""

    def __init__(self, home: Path):
        self.folder = home / "server-logs"
        self.file = self.folder / "2026-12" / "2026-12-26.1.log"
        self.file.parent.mkdir(parents=True)
        self.file.write_text("[2026-12-26 02:45:00][DEBUG] old\n")

    def write(self, *lines: str) -> None:
        with self.file.open("a", encoding="utf-8") as f:
            f.writelines(f"[{datetime.now():%Y-%m-%d %H:%M:%S}][DEBUG] 172.07.1 I slot {line}\n" for line in lines)

    def start(self, id: int, reused: int = 0) -> None:
        self.write(
            f"launch_slot_: id  1 | task {id} | processing task, is_child = 0",
            f"  operator(): id  1 | task {id} | cached n_tokens = {reused}, memory_seq_rm [{reused}, end)",
        )

    def progress(self, id: int, read: int, part: float, speed: float) -> None:
        self.write(
            f"print_timing: id  1 | task {id} | prompt processing, n_tokens =   {read}, progress = {part:.2f}, t =   3.11 s / {speed:.2f} tokens per second",
            f"  operator(): id  1 | task {id} | cached n_tokens = {read}, memory_seq_rm [{read}, end)",
        )

    def end(self, id: int, total: int, read: int, output: int) -> None:
        self.write(
            f"init_sampler: id  1 | task {id} | init sampler, took 0.75 ms, tokens: text = 9, total = {total}",
            f"print_timing: id  1 | task {id} | prompt eval time =    1000.00 ms /    {read} tokens (   12.88 ms per token,    {read:.2f} tokens per second)",
            f"print_timing: id  1 | task {id} |        eval time =    2000.00 ms /    {output} tokens (   76.86 ms per token,    {output / 2:.2f} tokens per second)",
            f"print_timing: id  1 | task {id} |       total time =    3000.00 ms /   {read + output} tokens",
            f"print_timing: id  1 | task {id} | draft acceptance = 0.75000 (   30 accepted /    40 generated), mean len =  2.59",
            f"     release: id  1 | task {id} | stop processing: n_tokens = {total + output}, truncated = 0",
        )


def test_log_reader(tmp_path):
    log = EngineLog(tmp_path)
    reader = LogReader(log.folder)
    log.start(5, reused=1000)
    log.progress(5, 3000, 0.30, 500)
    assert reader.poll() == []
    assert reader.active[5].reading() == {
        "read": 3000,
        "total": 10000,
        "reused": 1000,
        "speed": 500.0,
        "seconds_left": 14.0,
    }
    log.end(5, 10100, 9100, 90)
    log.write("print_timing: id  1 | task 99 | a line about nothing known")
    [task] = reader.poll()
    assert (task.total, task.reused, task.output, task.speed, task.seconds, task.accepted, task.drafted) == (
        10100,
        1000,
        90,
        45.0,
        3.0,
        30,
        40,
    )
    assert not reader.active and reader.poll() == []
    # A line that is only half there is read when the rest comes.
    with log.file.open("a") as f:
        f.write("[2026-12-26 02:46:00][DEBUG] 1 I slot launch_slot_: id  1 | ta")
    reader.poll()
    with log.file.open("a") as f:
        f.write("sk 6 | processing task, is_child = 0\n")
    reader.poll()
    assert list(reader.active) == [6]
    assert LogReader(None).poll() == [] and LogReader(tmp_path / "missing").poll() == []


def test_programs_are_counted_with_what_they_started():
    # In a virtual environment on Windows this is a small program that starts the real Python.
    started = subprocess.Popen(
        [sys.executable, "-c", "import time; print(1, flush=True); time.sleep(60)"], stdout=subprocess.PIPE
    )
    try:
        started.stdout.readline()
        table = Reader().table()
        found = {p.pid: p for p in table.with_children([table.by_id[started.pid]])}
        assert started.pid in found and sum(p.ram for p in found.values()) > 1_000_000
        folder = str(Path(sys.executable).parent)
        assert found.keys() <= {p.pid for p in table.find(folder=folder)}
        assert (
            not table.find(folder="")
            and not table.find(folder=folder + "-other")
            and not table.find(names=["no such program"])
        )
    finally:
        # Never by `found`: that is what is tested here, and a mistake in it would end programs of the user.
        for child in psutil.Process(started.pid).children(recursive=True):
            child.kill()
        started.kill()
        started.wait()


def test_programs_share_nothing():
    mb = 1024 * 1024
    table = Table(
        [
            Process(1, 0, "studio.exe", "", 900 * mb, 1),
            Process(2, 1, "engine.exe", "", 5000 * mb, 2),
            Process(3, 0, "browser.exe", "", 300 * mb, 1),
            Process(4, 0, "tiny.exe", "", mb, 1),
            Process(5, 2, "reused.exe", "", 0, 1),
        ]
    )
    shown = grouped(
        table,
        [Program("Studio", table.find(names=["Studio.EXE"])), Program("Engine", table.find(names=["engine.exe"]))],
    )
    assert [(p["name"], p["known"], (p["vram"] or 0) // mb, p["count"]) for p in shown] == [
        ("Studio", True, 5900, 2),
        ("Engine", True, 0, 0),
        ("browser", False, 300, 1),
        ("Smaller programs", False, 1, 1),
    ]


METER = """
import time
from server.plugins import Look, Reading

def monitor(look: Look) -> Reading:
    if look.settings["how"] == "fail":
        raise ValueError("no")
    if look.settings["how"] == "slow":
        time.sleep(4)
    return Reading([look.program("Meter", names=("no such program",))], {"Waiting": 3}, "All is well")
"""


def test_a_plugin_adds_to_the_monitor(client, tmp_path):
    folder = tmp_path / "plugins" / "meter"
    folder.mkdir(parents=True)
    (folder / "plugin.json").write_text(
        json.dumps({"name": "The meter", "settings": [{"key": "how", "label": "How", "type": "text", "default": ""}]}),
        encoding="utf-8",
    )
    (folder / "plugin.py").write_text(METER, encoding="utf-8")
    client.call("POST", "/api/plugins/reload")
    named = lambda event: {p["name"]: p for p in event.get("programs") or []}  # noqa: E731
    first = named(
        watch(client, lambda e: "LM Studio" in named(e))
    )  # Without one that runs here, it is there once the fake has answered.
    assert first["LM Studio"]["known"] and first["CalHarness"]["ram"] > 0 and "Meter" not in first
    listed = client.call("PATCH", "/api/plugins/meter", {"enabled": True})["plugins"]
    assert next(p for p in listed if p["id"] == "meter")["ready"]
    event = watch(client, lambda e: "Meter" in named(e))
    assert named(event)["Meter"] | {} == {
        "name": "Meter",
        "known": True,
        "vram": None,
        "ram": 0,
        "count": 0,
        "processes": [],
        "data": {"Waiting": 3},
        "note": "All is well",
    }
    assert event["point"]["programs"]["Meter"] == [None, 0]
    # One that fails or takes long says so, and the others are still measured.
    for how, said in (("fail", "could not measure: ValueError"), ("slow", "takes long")):
        client.call("PATCH", "/api/plugins/meter", {"settings": {"how": how}})
        event = watch(client, lambda e: said in named(e).get("The meter", {}).get("note", ""))
        assert named(event)["CalHarness"]["ram"] > 0


def test_hardware_never_fails():
    hardware = Hardware()
    hardware.sample()
    now = hardware.sample()
    assert 0 <= now["cpu"]["load"] <= 100 and 0 < now["ram"]["used"] < now["ram"]["total"]
    assert isinstance(now["gpus"], list)


def watch(client, done, seconds: float = 10) -> dict:
    deadline = time.time() + seconds
    with client.http.stream("GET", "/api/monitor/events") as r:
        for line in r.iter_lines():
            if line.startswith("data:") and done(event := json.loads(line[5:])):
                return event
            assert time.time() < deadline, "the monitor did not show it"
    raise AssertionError("the monitor stopped")


def test_progress_reaches_the_chat_and_the_table(client, tmp_path):
    log = EngineLog(tmp_path / "lm-studio")
    chat = client.new_chat()
    text = "hold on " + "lighthouse " * 700
    client.send(chat, text, wait=False)
    # Another program's request at the same time, of quite another size.
    log.start(70)
    log.progress(70, 40000, 0.5, 900)
    log.start(71, reused=100)
    log.progress(71, 1024, 0.5, 512)
    for _ in client.events(
        chat, lambda e: e.get("reading") or e["type"] == "state" and e["messages"][-1].get("reading")
    ):
        pass
    # Someone who opens the chat now sees it too.
    assert client.state(chat)["messages"][-1]["reading"] == {
        "read": 1024,
        "total": 2048,
        "reused": 100,
        "speed": 512.0,
        "seconds_left": 2.0,
    }
    event = watch(client, lambda e: any(r["what"] is None for r in e["running"]) and e["state"] == "reading")
    assert event["point"]["read"] >= 900
    assert sorted(str(r["what"]) for r in event["running"]) == ["None", "Reply"]
    client.wait(chat)
    prompt = client.state(chat)["messages"][-1]["usage"]["prompt_tokens"]
    log.end(71, prompt, prompt - 100, 60)
    log.end(70, 80000, 80000, 10)
    event = watch(client, lambda e: len(e.get("rows", [])) == 2 and all(r["reused"] is not None for r in e["rows"]))
    own = next(r for r in event["rows"] if r["what"] == "Reply")
    other = next(r for r in event["rows"] if r["what"] is None)
    assert (own["prompt"], own["reused"], own["speed"], own["status"], own["model"]) == (
        prompt,
        100,
        30.0,
        "done",
        "fake-good",
    )
    assert (other["prompt"], other["reused"], other["output"]) == (80000, 0, 10)
    assert "lighthouse" not in json.dumps(event)  # Numbers only, never what was written.


def test_own_requests_are_known_after_a_restart(client, start_app, tmp_path):
    log = EngineLog(tmp_path / "lm-studio")
    chat = client.new_chat()
    client.send(chat, "hello")
    prompt = client.state(chat)["messages"][-1]["usage"]["prompt_tokens"]
    log.start(7)
    log.end(7, prompt, prompt, 3)
    log.start(8)
    log.end(8, 5000, 5000, 3)
    ready = lambda e: len(e.get("rows", [])) == 2 and any(r["what"] and r["reused"] is not None for r in e["rows"])  # noqa: E731
    before = watch(client, ready)["rows"]
    client.served.stop()
    after = watch(start_app(), ready)["rows"]  # The log is read again, and nothing is there twice.
    assert sorted((r["what"] or "", r["id"]) for r in after) == sorted((r["what"] or "", r["id"]) for r in before)


def test_without_the_log(client, tmp_path):
    log = EngineLog(tmp_path / "lm-studio")
    client.call("PATCH", "/api/settings", {"monitor_log": False})
    log.start(5)
    chat = client.new_chat()
    client.send(chat, "hello")
    event = watch(client, lambda e: e.get("rows") and e["hardware"])
    assert not event["log"] and [r["what"] for r in event["rows"]] == ["Reply"] and event["rows"][0]["reused"] is None
    assert event["state"] == "idle" and event["running"] == []
    client.call("PATCH", "/api/settings", {"monitor_seconds": 0}, expect=400)


def test_electricity_is_measured_and_kept(client, start_app):
    monitor = client.served.app.state.api.monitor
    monitor.hardware.power = lambda: 360.0
    chat = client.new_chat()
    client.send(chat, "hold on please")
    [row] = watch(client, lambda e: e.get("rows"))["rows"]
    # 360 W is 0.1 Wh each second. The first moment passes before the first measurement.
    assert 0.6 * row["seconds"] * 0.1 < row["wh"] <= row["seconds"] * 0.1 + 0.02
    # Two at once share it, so together they cost no more than the time they took.
    started = time.monotonic()
    other = client.new_chat()
    client.send(chat, "hold on again", wait=False)
    client.send(other, "hold on too")
    client.wait(chat)
    took = time.monotonic() - started
    event = watch(client, lambda e: len(e.get("rows", [])) == 3)
    assert sum(r["wh"] for r in event["rows"][:2]) <= took * 0.1 + 0.01

    def total(energy):
        return {
            k: sum(d[k] for d in energy.values()) for k in ("requests", "tokens", "wh")
        }  # Two days when this runs at midnight.

    day = total(event["energy"])
    assert day["requests"] == 3 and day["tokens"] > 0 and abs(day["wh"] - sum(r["wh"] for r in event["rows"])) < 0.001
    client.served.stop()
    again = watch(start_app(), lambda e: e.get("rows"))
    assert abs(total(again["energy"])["wh"] - day["wh"]) < 0.0003


def test_without_a_power_meter_nothing_is_made_up(client):
    client.served.app.state.api.monitor.hardware.power = lambda: None
    client.send(client.new_chat(), "hello")
    event = watch(client, lambda e: e.get("rows"))
    assert event["rows"][0]["wh"] is None and event["energy"] == {}
    for bad in ({"energy_price": -1}, {"energy_price": "1"}, {"energy_currency": "euro"}):
        client.call("PATCH", "/api/settings", bad, expect=400)
    assert client.call("PATCH", "/api/settings", {"energy_price": 1, "energy_currency": "GBP"})["energy_price"] == 1.0
