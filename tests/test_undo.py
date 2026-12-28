"""What the model must have seen before it changes a file, patches, taking changes back, and what the project says."""

from __future__ import annotations

import random

import pytest

from .conftest import path_of
from .test_asking import call
from .test_workfiles import ask_of, end, project, result  # noqa: F401


def policy(client, *tools):
    for tool in tools:
        client.call("PUT", "/api/permissions", {"server": "files", "tool": tool, "policy": "allow"})


def undo_on(client):
    client.call("PATCH", "/api/settings", {"undo_files": True})
    policy(client, "write", "edit", "patch")


def last(client):
    return path_of(client.state(client.chat))[-1]


def patch_text(*lines):
    return "\n".join(["*** Begin Patch", *lines, "*** End Patch"])


def test_only_what_was_seen_is_changed(client, project):
    policy(client, "write", "edit", "patch")
    assert "You have not read Project/notes.txt" in result(client, "edit", path="notes.txt", find="a", replace="b")
    assert "You have not read" in result(client, "write", path="notes.txt", text="b")
    assert "Created" in result(client, "write", path="new.txt", text="one\ntwo\nthree\n")
    assert "Changed" in result(client, "edit", path="new.txt", find="two", replace="2")  # It wrote that itself.
    assert "Changed" in result(client, "write", path="new.txt", text="one\n2\n3\n")
    # Someone else changes it: the model is told what, and can go on with that.
    (project / "new.txt").write_bytes(b"zero\none\n2\n3\n")
    told = result(client, "write", path="new.txt", text="mine")
    assert (
        "Nothing was written" in told and "+zero" in told and (project / "new.txt").read_bytes() == b"zero\none\n2\n3\n"
    )
    assert "Changed" in result(client, "edit", path="new.txt", find="zero", replace="0")
    # A part of a file is enough to change that part, but not to replace all of it.
    result(client, "read", path="src/main.py", from_line=2, lines=1)
    assert "only seen a part" in result(client, "write", path="src/main.py", text="x")
    assert "Changed" in result(client, "edit", path="src/main.py", find="'hi'", replace="'ho'")
    result(client, "read", path="src/main.py", from_line=1, lines=1)
    result(client, "read", path="src/main.py", from_line=2)
    assert "Changed" in result(client, "write", path="src/main.py", text="x")


def test_another_branch_has_not_seen_it(client, project):
    policy(client, "edit")
    result(client, "read", path="notes.txt")
    first = path_of(client.state(client.chat))[0]
    client.call(
        "PATCH",
        f"/api/messages/{first['id']}",
        {"texts": {"0": call("files__edit", path="notes.txt", find="a ", replace="the ")}, "regenerate": True},
    )
    client.wait(client.chat)
    assert (
        "have not read" in last(client)["parts"][0]["result"]
        and (project / "notes.txt").read_bytes() == b"a treasure\n"
    )


def test_a_patch_is_whole_or_nothing(client, project):
    policy(client, "patch")
    result(client, "read", path="notes.txt")
    result(client, "read", path="src/main.py")
    both = [
        "*** Update File: Project/notes.txt",
        "-a treasure",
        "+a map",
        "*** Update File: Project/src/main.py",
        " def hello():",
        "-    return 'no'",
        "+    return 'x'",
    ]
    told = result(client, "patch", patch=patch_text(*both))
    assert (
        "does not fit" in told
        and "Nothing was changed" in told
        and (project / "notes.txt").read_bytes() == b"a treasure\n"
    )
    both[5] = "-    return 'hi'"
    told = result(client, "patch", patch=patch_text(*both, "*** Add File: Project/deep/new.txt", "+hello"))
    part = last(client)["parts"][0]
    assert (
        "Created Project/deep/new.txt" in told
        and part["data"]["path"] == "3 files"
        and "=== Project/notes.txt" in part["data"]["diff"]
    )
    assert (project / "src/main.py").read_bytes() == b"def hello():\r\n    return 'x'\r\n" and (
        project / "deep/new.txt"
    ).read_bytes() == b"hello\n"
    # To delete is always asked about, and so is a file that matters.
    part = ask_of(client, "patch", patch=patch_text("*** Delete File: Project/notes.txt"))
    assert part["ask"]["text"] == "Delete Project/notes.txt?" and part["ask"]["always"] is False
    end(client, part)
    assert not (project / "notes.txt").exists()
    # Moved, and known under its new name.
    assert "Moved Project/src/main.py to Project/src/start.py" in result(
        client,
        "patch",
        patch=patch_text(
            "*** Update File: Project/src/main.py",
            "*** Move to: Project/src/start.py",
            "-    return 'x'",
            "+    return 'y'",
        ),
    )
    assert not (project / "src/main.py").exists() and "Changed" in result(
        client, "patch", patch=patch_text("*** Update File: Project/src/start.py", "-    return 'y'", "+    return 'z'")
    )
    assert "Error" in result(client, "patch", patch=patch_text("*** Add File: ../out.txt", "+x"))


def rows(client):
    return client.call("GET", "/api/file-changes")["changes"]


def test_nothing_is_kept_unless_asked_for(client, project):
    policy(client, "write")
    result(client, "write", path="n.txt", text="x")
    assert rows(client) == 0 and client.state(client.chat)["changes"] == []
    client.call("POST", f"/api/messages/{last(client)['id']}/files", {}, expect=400)


def test_back_and_again(client, project):
    undo_on(client)
    result(client, "read", path="src/main.py")
    was = (project / "src/main.py").read_bytes()
    result(client, "edit", path="src/main.py", find="'hi'", replace="'ho'")
    one = last(client)
    result(
        client,
        "patch",
        patch=patch_text(
            "*** Update File: Project/src/main.py",
            "-    return 'ho'",
            "+    return 'hey'",
            "*** Add File: Project/more.txt",
            "+x",
        ),
    )
    two, now = last(client), (project / "src/main.py").read_bytes()
    assert [c["path"] for c in client.state(client.chat)["changes"]] == [
        "Project/src/main.py",
        "Project/src/main.py",
        "Project/more.txt",
    ]
    # The first change alone cannot go: the second came after it.
    told = client.call("POST", f"/api/messages/{one['id']}/files", {})
    assert told == {"files": [], "left": [{"path": "Project/src/main.py", "why": "it has been changed again since"}]}
    # To look changes nothing.
    told = client.call("POST", f"/api/messages/{one['id']}/files", {"below": True, "look": True})
    assert (
        told["files"]
        == [{"path": "Project/more.txt", "what": "deleted"}, {"path": "Project/src/main.py", "what": "changed"}]
        and (project / "more.txt").exists()
    )
    client.call("POST", f"/api/messages/{one['id']}/files", {"below": True})
    assert (project / "src/main.py").read_bytes() == was and not (project / "more.txt").exists()
    assert all(c["undone"] for c in client.state(client.chat)["changes"])
    # The model notices, because the file is not as it left it.
    assert "not as you last saw it" in result(client, "edit", path="src/main.py", find="def", replace="DEF")
    client.call("POST", f"/api/messages/{one['id']}/files", {"below": True, "again": True})
    assert (project / "src/main.py").read_bytes() == now and (project / "more.txt").read_bytes() == b"x\n"
    # What someone else changed since is left alone, the rest goes back.
    (project / "more.txt").write_text("precious")
    told = client.call("POST", f"/api/messages/{two['id']}/files", {"call_id": two["parts"][0]["call_id"]})
    assert (
        [f["path"] for f in told["left"]] == ["Project/more.txt"]
        and (project / "more.txt").read_text() == "precious"
        and b"'ho'" in (project / "src/main.py").read_bytes()
    )
    # They go with the chat, or all at once.
    assert rows(client) == 3
    client.call("DELETE", f"/api/chats/{client.chat}")
    assert rows(client) == 0


def test_a_move_and_a_deletion_go_back(client, project):
    undo_on(client)
    result(client, "read", path="notes.txt")
    result(client, "read", path="src/main.py")
    end(
        client,
        ask_of(
            client,
            "patch",
            patch=patch_text(
                "*** Delete File: Project/notes.txt",
                "*** Update File: Project/src/main.py",
                "*** Move to: Project/m.py",
                "-    return 'hi'",
                "+    return 1",
            ),
        ),
    )
    id, was = last(client)["id"], b"def hello():\r\n    return 'hi'\r\n"
    assert (
        not (project / "notes.txt").exists() and (project / "m.py").exists() and not (project / "src/main.py").exists()
    )
    client.call("POST", f"/api/messages/{id}/files", {})
    assert (
        (project / "notes.txt").read_bytes() == b"a treasure\n"
        and (project / "src/main.py").read_bytes() == was
        and not (project / "m.py").exists()
    )
    client.call("POST", f"/api/messages/{id}/files", {"again": True})
    assert not (project / "notes.txt").exists() and (project / "m.py").read_bytes() == was.replace(b"'hi'", b"1")


def test_all_of_it_has_a_limit(client, project, tmp_path):
    undo_on(client)
    noise = random.Random(1)
    client.call("PATCH", "/api/settings", {"undo_mb": 1})
    sizes = []
    for i in range(5):  # Replacing 0.4 MB that cannot be made smaller, each time.
        (project / f"big{i}.txt").write_text(noise.randbytes(400_000).hex())
        result(client, "search", text="0", path=f"Project/big{i}.txt")
        result(client, "read", path=f"big{i}.txt")
        result(client, "write", path=f"big{i}.txt", text="small")
        sizes.append(client.call("GET", "/api/file-changes"))
    assert sizes[0]["bytes"] > 350_000 and max(s["bytes"] for s in sizes) <= 1_000_000 and sizes[-1]["changes"] == 2
    client.call("POST", f"/api/messages/{last(client)['id']}/files", {})  # The newest is still there.
    assert (project / "big4.txt").stat().st_size == 800_000
    assert client.call("DELETE", "/api/file-changes") == {"changes": 0, "bytes": 0}


def test_what_the_project_says(client, project, requests):
    (project / "AGENTS.md").write_text("Use tabs.", encoding="utf8")
    (project / "CLAUDE.md").write_text("Not this one.")
    client.send(client.chat, "hello")
    system = requests[-1]["messages"][0]["content"]
    assert (
        "## Project instructions" in system
        and "Use tabs." in system
        and "Not this one" not in system
        and "Project/AGENTS.md" in system
    )
    # A change in the middle of the chat changes nothing by itself.
    (project / "AGENTS.md").write_text("Use spaces.")
    client.send(client.chat, "again")
    assert requests[-1]["messages"][0]["content"] == system
    told = client.call("GET", f"/api/chats/{client.chat}/project")
    assert told == {"on": True, "used": "Project/AGENTS.md", "there": "Project/AGENTS.md", "changed": True}
    branch = client.call("POST", f"/api/messages/{last(client)['id']}/branch")["id"]
    client.send(branch, "x")
    assert "Use tabs." in requests[-1]["messages"][0]["content"]
    assert client.call("POST", f"/api/chats/{client.chat}/project")["changed"] is False
    client.send(client.chat, "again")
    assert "Use spaces." in requests[-1]["messages"][0]["content"]
    client.call("PATCH", f"/api/chats/{client.chat}", {"overrides": {"project_notes": False}})
    client.send(client.chat, "again")
    assert "Use spaces." not in requests[-1]["messages"][0]["content"]


@pytest.mark.parametrize("case", ["closed", "outside"])
def test_no_project_to_read(client, project, requests, case):
    (project / "AGENTS.md").write_text("Use tabs.")
    chat = client.new_chat(**({} if case == "outside" else {"mount_id": client.mount}))
    if case == "closed":
        client.call("PATCH", f"/api/chats/{chat}", {"access": {client.mount: ""}})
    client.send(chat, "hello")
    assert "Use tabs." not in str(requests[-1]["messages"][0])


def test_a_temporary_chat_keeps_its_own(client, project, requests):
    undo_on(client)
    (project / "AGENTS.md").write_text("Use tabs.")
    client.chat = client.new_chat(mount_id=client.mount, temporary=True)
    result(client, "write", path="t.txt", text="x")
    assert len(client.state(client.chat)["changes"]) == 1 and rows(client) == 0
    client.call("POST", f"/api/chats/{client.chat}/keep")
    assert rows(client) == 1 and client.call("GET", f"/api/chats/{client.chat}/project")["used"] == "Project/AGENTS.md"
    client.call("POST", f"/api/messages/{last(client)['id']}/files", {})
    assert not (project / "t.txt").exists()


def test_a_chat_that_moves_follows_the_new_project(client, project, requests, tmp_path):
    from .test_workspaces import make

    (project / "AGENTS.md").write_text("Use tabs.")
    other = tmp_path / "Second"
    other.mkdir()
    (other / "CLAUDE.md").write_text("Use commas.")
    second = make(client, "workspaces/default/mounts", {"path": str(other), "access": "r"})
    client.send(client.chat, "hello")
    client.call(
        "PATCH", f"/api/chats/{client.chat}", {"workspace_id": "default", "mount_id": second, "folder_id": None}
    )
    client.send(client.chat, "again")
    system = requests[-1]["messages"][0]["content"]
    assert "Use commas." in system and "Use tabs." not in system
    client.call("PATCH", f"/api/chats/{client.chat}", {"workspace_id": "default", "mount_id": None, "folder_id": None})
    client.send(client.chat, "again")
    assert "Project instructions" not in requests[-1]["messages"][0]["content"]
