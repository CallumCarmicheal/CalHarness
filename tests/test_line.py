"""The order of what plugins make, and how long it takes."""

from __future__ import annotations

import asyncio
import sqlite3
from pathlib import Path

from server import times
from server.line import Lines, Place


def test_nobody_steps_on_the_toes_of_others():
    async def story():
        lines, done, go = Lines(), [], asyncio.Event()

        async def one(id, who):
            async with lines.turn("forge", Place(id, who), asyncio.Event()) as mine:
                assert mine
                if id == "a1":
                    await go.wait()
                done.append(id)

        jobs = []
        for id in ("a1", "a2", "b1", "a3", "b2"):
            jobs.append(asyncio.create_task(one(id, id[0])))
            await asyncio.sleep(0)
        order = lambda: [p.id for p in lines.waiting["forge"]]  # noqa: E731
        assert order() == ["a2", "b1", "a3", "b2"]
        assert lines.move("a", "a3", "") and order() == ["a3", "b1", "a2", "b2"]
        assert lines.move("b", "b2", "") and order() == ["a3", "b2", "a2", "b1"]
        assert not lines.move("a", "b1", "")  # Not theirs.
        assert lines.before("b1") == 4
        lines.pause("a", True)
        go.set()
        await asyncio.wait(jobs, timeout=0.1)
        assert done == ["a1", "b2", "b1"]
        jobs[3].cancel()
        lines.pause("a", False)
        await asyncio.wait(jobs, timeout=1)
        assert done[3:] == ["a2"] and not lines.at and not lines.waiting

    asyncio.run(story())


def test_odd_times_do_not_count():
    assert times.summary([]) is None
    plain = times.summary([40, 42, 41, 39, 43, 400, 3])
    assert (round(plain["avg"]), plain["min"], plain["max"], plain["of"]) == (41, 39, 43, 5)
    assert times.summary([10, 10, 10, 11])["of"] == 4  # The same each time does not make a small difference odd.


def test_only_the_last_times_are_kept():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript((Path(times.__file__).parent / "migrations" / "060_made_times.sql").read_text(encoding="utf-8"))
    assert times.usual(c, "forge", "x") is None
    for n in range(30):
        times.note(c, "forge", "x", 10 if n < 10 else 20)
    assert c.execute("SELECT count(*) FROM made_times").fetchone()[0] == times.KEEP
    assert times.usual(c, "forge", "x") == {"avg": 20, "min": 20, "max": 20, "of": 20}
    assert times.usual(c, "forge", "new")["rough"] and times.usual(c, "other", "x") is None
