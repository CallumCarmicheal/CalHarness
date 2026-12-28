"""The patch format, and going back from bytes to bytes."""

from __future__ import annotations

import random

import pytest

from server import patch, undo
from server.patch import PatchError, apply, parse

FILE = "def a():\n    x = 1\n    return x\n\n\ndef b():\n    x = 1\n    return x\n"


def one(text, body):
    steps = parse(f"*** Begin Patch\n*** Update File: P/a.py\n{body}\n*** End Patch")
    return apply(text, steps[0])


def test_a_change_with_lines_around_it():
    assert one(FILE, "@@ def b():\n     x = 1\n-    return x\n+    return x + 1") == FILE[:-13] + "    return x + 1\n"
    assert one(FILE, " def a():\n-    x = 1\n+    x = 2") == FILE.replace("x = 1", "x = 2", 1)
    # Several hunks, in the order of the file.
    assert one(FILE, "@@\n def a():\n-    x = 1\n@@\n def b():\n-    x = 1") == FILE.replace("    x = 1\n", "")


def test_nothing_is_guessed():
    with pytest.raises(PatchError, match="fits in 2 places, at lines 2, 7"):
        one(FILE, "-    x = 1\n+    x = 2")
    with pytest.raises(PatchError, match="nearest place, from line 1"):
        one(FILE, " def a():\n     x = 7\n-    return x\n+    return 2")
    with pytest.raises(PatchError, match="order of the file"):
        one(FILE, " def b():\n-    x = 1\n+    x = 2\n@@\n def a():\n-    x = 1\n+    x = 3")
    with pytest.raises(PatchError, match="no line"):
        one(FILE, "@@ def c():\n-    x = 1")


def test_what_is_let_pass():
    # Spaces at the end of a line. The line that stays is that of the file.
    assert one("a  \nb\nc\n", " a\n-b\n+B") == "a  \nB\nc\n"
    # An indentation that is off by the same amount everywhere. New lines get it too.
    assert (
        one("    if x:\n        y()\n", " if x:\n-    y()\n+    z()\n+\n+    w()")
        == "    if x:\n        z()\n\n        w()\n"
    )
    with pytest.raises(PatchError):  # Off by different amounts.
        one("    if x:\n          y()\n", " if x:\n-    y()\n+    z()")


def test_ends_and_insertions():
    assert one("a\nb\n", "@@ a\n+new") == "a\nnew\nb\n"
    assert one("a\nb\n", "+last") == "a\nb\nlast\n"
    assert one("a\nb", "-b\n+c") == "a\nc"  # Without a line end at the end, as before.
    assert one("x\na\nx\n", "@@\n-x\n+y\n*** End of File") == "x\na\ny\n"
    assert (
        one("a\nb\n", "@@ -1,2 +1,2 @@\n a\n-b\n+c") == "a\nc\n"
    )  # The numbers of an ordinary diff are not looked at.


def test_what_is_no_patch():
    steps = parse(
        "```\n*** Begin Patch\n*** Add File: P/n.txt\n+one\n+\n+two\n*** Delete File: P/o.txt\n*** Update File: P/a\n*** Move to: P/b\n*** End Patch\n```"
    )
    assert [(s.kind, s.path, s.to, s.text) for s in steps] == [
        ("add", "P/n.txt", "", "one\n\ntwo\n"),
        ("delete", "P/o.txt", "", ""),
        ("update", "P/a", "P/b", ""),
    ]
    for bad in (
        None,
        "",
        "hello",
        "*** Begin Patch\n*** End Patch",
        "*** Add File: P/a\nno plus",
        "*** Update File: P/a\n@@\n only",
        "*** Update File: P/a\nwhat",
    ):
        with pytest.raises(PatchError):
            parse(bad)


def test_going_back_gives_the_same_bytes():
    rng = random.Random(4)
    kinds = [b"line\r\n", b"other\n", b"\xff\x00", "é\n".encode("utf-16-le"), b"\n", b"", b"x" * 300 + b"\n"]
    for _ in range(300):
        a = b"".join(rng.choices(kinds, k=rng.randrange(40)))
        lines = a.split(b"\n")
        for _ in range(rng.randrange(6)):
            at = rng.randrange(len(lines) + 1)
            lines[at : at + rng.randrange(3)] = rng.choices([k.strip(b"\n") for k in kinds], k=rng.randrange(3))
        b = b"\n".join(lines)
        assert undo.patched(b, undo.difference(b, a)) == a
        assert undo.patched(a, undo.difference(a, b)) == b


def test_what_is_kept_is_small():
    big = b"".join(b"line %d with some words in it\n" % i for i in range(50_000))
    assert len(undo.difference(big, big.replace(b"line 777 ", b"line seven "))) < 150


def test_a_failed_write_puts_all_back(tmp_path, monkeypatch):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_bytes(b"1"), b.write_bytes(b"2")
    real = undo.replace_file
    monkeypatch.setattr(
        undo, "replace_file", lambda p, d: real(p, d) if p == a else (_ for _ in ()).throw(OSError("full"))
    )
    with pytest.raises(OSError):
        undo.write_all({str(a): b"1", str(b): b"2"}, {str(a): b"new", str(b): b"new"})
    assert a.read_bytes() == b"1" and b.read_bytes() == b"2" and len(list(tmp_path.iterdir())) == 2
