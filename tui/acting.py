"""What can be done with a message, its files, the plan and the goal. A part of the app, apart from app.py only for its length."""

from __future__ import annotations

import asyncio
import contextlib
import json
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import quote

from textual import events, on, work
from textual.app import App, ComposeResult
from textual.containers import Vertical
from textual.content import Content
from textual.message import Message as Event
from textual.widgets import Static

from . import files as local
from . import named
from .aside import Aside
from .box import Box
from .chat import (
    Message,
    brief,
    clean,
    goal_state,
    goes_with,
    one_line,
    plan_of,
    plan_text,
    read_plan,
    text_of,
    tokens,
    versions_of,
)
from .client import Failed
from .commands import Command
from .making import Making, name_of, running, titled
from .parts import Log, MessageView, about_page, diff_of, pages_of
from .pictures import Gallery, Picture, Shown, of_extra, of_message
from .themes import mix, tone
from .viewer import Viewer
from .windows import Bar, Choose, Line, Menu, Palette, Reader, UndoFiles, Write

START = 4000  # Characters of a long text that go along, as in server/attachments.py.


MOST = 4  # Suggestions at once.


class Suggest(Vertical):
    """What one could say next, a line for each, so that the mouse marks only the one below it."""

    class Taken(Event):
        def __init__(self, at: int):
            super().__init__()
            self.at = at

    def compose(self) -> ComposeResult:
        for _ in range(MOST):
            yield Static()

    def show(self, said: list[str], sign: str) -> None:
        for n, row in enumerate(self.query(Static)):
            row.display = n < len(said)
            if row.display:
                row.update(Content.assemble((f"{sign} Alt+{n + 1} ", "$accent"), one_line(said[n], 300)))

    def on_click(self, event: events.Click) -> None:
        if event.widget in self.children:
            self.post_message(self.Taken(self.children.index(event.widget)))


def counted(n: int, one: str) -> str:
    return f"{n} {one}" + ("" if n == 1 else "s")


def has_prompt(part: dict[str, Any]) -> bool:
    """A picture that says how it was made. The server knows it by its id."""
    return part.get("type") == "image" and bool(part.get("prompt") and part.get("id"))


def told_or_not(picture: dict[str, Any]) -> str:
    return "The model gets its prompt" if picture.get("told") else "Has a prompt"


def shareable(extras: list[dict[str, Any]]) -> list[tuple[dict[str, Any], bool]]:
    """Pictures the model can still get or not, and whether it does. While one is made only what the user chose counts."""
    return [
        (e, bool(e.get("wanted") if e["status"] == "running" else e.get("shared")))
        for e in extras
        if not e.get("attached") and (e["status"] == "running" or e["status"] == "done" and e.get("images"))
    ]


class Acting(App[int]):
    """The other half of Terminal, which has the connection, the chat and the screen."""

    def _begin_work(self: Any) -> None:
        self.chosen: str | None = None  # The message the keys are for.
        self.files: list[dict[str, Any]] = []  # What goes along with the next message.
        self.marks: dict[str, dict[str, bool]] = {}  # For texts of the Library that it names: whole, keep.
        self.library: list[dict[str, Any]] = []
        self.library_of: tuple[str, float] = ("", 0.0)
        self.finder = local.Finder()
        # What was chosen after an @, by how it is written. Other words with an @ are only words.
        self.picked: dict[str, Path] = {}
        self.asides: dict[str, str] = {}
        self.folded = False
        self.uploading = 0
        self.kept_drafts: dict[tuple[str, str | None], tuple[str, str]] = {}  # As the server has them.
        self.unsaved: tuple[str, str | None, str, list[Any]] | None = None
        self.draft_timer: Any = None
        self.drafting = False  # The box changes because a draft is put into it.

    # --- choosing a message ---

    def choose(self: Any, id: str | None = None) -> None:
        path = self.chat.path
        if not path:
            return self.tell("There is no message yet.")
        self.chosen = id or path[-1]["id"]
        self.mark(True)
        self.say()
        return None

    def leave_message(self: Any) -> None:
        self.chosen = None
        self.mark()
        self.say()

    def mark(self: Any, go: bool = False) -> None:
        log = self.main.query_one(Log)
        for view in log.views:
            view.set_class(view.message["id"] == self.chosen and not self.inside, "chosen")
            if go and view.message["id"] == self.chosen:
                log.release_anchor()
                tall = view.virtual_region.height > log.size.height
                log.scroll_to_widget(view, animate=False, top=tall, force=True)

    async def _move(self: Any, way: int) -> None:
        path, log = [m["id"] for m in self.chat.path], self.main.query_one(Log)
        if self.chosen not in path:
            return self.leave_message()
        at = max(0, path.index(self.chosen) + way)
        if at >= len(path):
            return self.main.query_one(Log).follow_end()  # Its last lines, and it stays chosen.
        while at < log.hidden:
            before = log.hidden
            await log.older(self.chat.path, versions_of(self.chat.messages))
            for _ in range(20):  # It is put in its place after the next drawing.
                if not log._loading:
                    break
                await asyncio.sleep(0.02)
            if log.hidden == before:
                break
        self.widths()
        self.chosen = path[at]
        self.mark(True)
        return None

    def _message_key(self: Any, key: str) -> bool:
        """True when the key was for the chosen message."""
        m = next((m for m in self.chat.path if m["id"] == self.chosen), None)
        if not m or key == "escape":
            self.leave_message()
            return bool(m)
        moves = {"up": -1, "k": -1, "down": 1, "j": 1, "home": -len(self.chat.path)}
        if key in moves:
            self.run_worker(self._move(moves[key]), exclusive=True, group="moving")
        elif key == "end":
            self.chosen = self.chat.path[-1]["id"]
            self.mark(True)
        elif key == "enter":
            self.message_menu(m)
        elif key == "tab" and self.visuals(m["id"]):
            self.go_inside(m["id"])
        elif key in ("pageup", "pagedown"):
            self.main.query_one(Log).page(-1 if key == "pageup" else 1)
        elif c := next(
            (
                c
                for c in self.message_commands(m)
                if c.keys and c.keys.lower() == {"left": "←", "right": "→", "delete": "x"}.get(key, key)
            ),
            None,
        ):
            self.start(c)
        elif len(key) > 1 and key not in ("space", "left", "right", "delete", "backspace"):
            self.leave_message()  # A key for something else.
            return False
        return True

    def message_menu(self: Any, m: Message) -> None:
        title = (
            f"{'Your message' if m['role'] == 'user' else 'Reply'}: {one_line(self.named(text_of(m)) or 'No text', 70)}"
        )
        self.push_screen(Palette(self.message_commands(m), title=title), lambda c: self.start(c) if c else None)

    @on(MessageView.Menu)
    def _menu(self: Any, event: MessageView.Menu) -> None:
        if len(self.screen_stack) == 1:
            self.choose(event.message["id"])
            self.push_screen(
                Menu(self.message_commands(event.message), event.at), lambda c: self.start(c) if c else None
            )

    def to_end(self: Any) -> None:
        self.leave_message()
        self.main.query_one(Log).follow_end()

    def message_commands(self: Any, m: Message) -> list[Command]:
        """The buttons and the menu of a message on the page, each with its letter."""
        mine, last, path = m["role"] == "user", self.chat.path[-1]["id"] == m["id"], f"/messages/{m['id']}"
        live = m["status"] == "streaming"
        busy = "Wait for the reply" if self.chat.running else ""
        text = text_of(m)
        versions = versions_of(self.chat.messages).get(m["id"], [m["id"]])
        at = versions.index(m["id"])
        changes = m.get("changes") or []
        done, undone = ({c["path"] for c in changes if c["undone"] is was} for was in (False, True))
        blocks = re.findall(r"^ {0,3}(```+|~~~+)([^\n]*)\n(.*?)^ {0,3}\1", text + "\n", re.M | re.S)

        def again(model: str | None = None) -> None:
            self.to_end()
            self.do("POST", f"{path}/regenerate", {"model": model} if model else {})

        def turn(way: int) -> None:
            self.chosen = versions[at + way]
            self.do("POST", f"/messages/{self.chosen}/activate")

        def on_with() -> None:
            self.to_end()
            self.do("POST", f"{path}/continue")

        def as_goal() -> None:
            self.leave_message()
            self.main.query_one(Box).put(f"/goal {self.named(text).strip()}")

        out = [
            *self.making_commands(m),
            *(
                [Command("inside", "", "Into the visual reply", lambda: self.go_inside(m["id"]), keys="Tab")]
                if self.visuals(m["id"])
                else []
            ),
            Command(
                "copy",
                "",
                "Copy",
                lambda: self.copy(clean(self.named(text)), "Copied"),
                keys="C",
                off="" if text.strip() else "It has no text",
            ),
            *(
                [
                    Command(
                        "block",
                        "",
                        "Copy one block of code…",
                        list=lambda: [
                            Command(
                                str(i),
                                "",
                                one_line(code, 200) or "Empty",
                                lambda x=code: self.copy(clean(x).rstrip("\n"), "The code is copied"),
                                hint=one_line(kind, 20),
                            )
                            for i, (_, kind, code) in enumerate(blocks)
                        ],
                        keys="B",
                    )
                ]
                if blocks
                else []
            ),
            Command("edit", "", "Edit", lambda: self.edit_message(m), keys="E", off=busy),
            *(
                [Command("again", "", "Get a reply" if mine else "Regenerate", again, keys="R", off=busy)]
                if not mine or last
                else []
            ),
            *(
                [
                    Command(
                        "again-with",
                        "",
                        "Regenerate with another model…",
                        keys="M",
                        off=busy,
                        list=lambda: [
                            Command(
                                x["id"],
                                "",
                                clean(x["name"]),
                                lambda id=x["id"]: again(id),
                                hint="Loaded" if x.get("loaded") else "",
                                words=x["id"],
                            )
                            for x in self.models
                        ],
                    )
                ]
                if (not mine or last) and self.models
                else []
            ),
            *([Command("continue", "", "Continue", on_with, keys="G", off=busy)] if not mine and last else []),
            *(
                [
                    Command(
                        "undo-continue",
                        "",
                        "Undo continue",
                        lambda: self.do("POST", f"{path}/undo-continue"),
                        keys="Z",
                        off=busy,
                    )
                ]
                if m.get("undo")
                else []
            ),
            *(
                [Command("before", "", f"Version {at} of {len(versions)}", lambda: turn(-1), keys="←", off=busy)]
                if at
                else []
            ),
            *(
                [Command("next", "", f"Version {at + 2} of {len(versions)}", lambda: turn(1), keys="→", off=busy)]
                if at + 1 < len(versions)
                else []
            ),
            Command(
                "pin",
                "",
                "Unpin" if m.get("pinned") else "Pin, so the model always gets it as it is",
                lambda: self.do("PUT", f"{path}/pin", {"pinned": not m.get("pinned")}),
                keys="P",
            ),
            Command("fork", "", "Branch into a new chat", lambda: self.fork(m["id"]), keys="F", off=busy),
            *([Command("goal", "", "Make this the goal…", as_goal, keys="O")] if mine and text.strip() else []),
            *(
                [
                    Command(
                        "undo-files",
                        "",
                        f"Undo the changes to {counted(len(done), 'file')}…",
                        lambda: self.undo_files(m, False),
                        keys="U",
                        off=busy,
                    )
                ]
                if done
                else []
            ),
            *(
                [
                    Command(
                        "redo-files",
                        "",
                        f"Do the changes to {counted(len(undone), 'file')} again…",
                        lambda: self.undo_files(m, True),
                        keys="Y",
                        off=busy,
                    )
                ]
                if undone
                else []
            ),
            *(
                [Command("diff", "", "What changed in the files", lambda: self.show_diffs([m]), keys="D")]
                if any((p.get("data") or {}).get("diff") for p in m["parts"])
                else []
            ),
            *(
                [Command("web-pages", "", "Pages of the web…", list=lambda: self.web_pages(m), keys="W")]
                if any(pages_of(p) for p in m["parts"])
                else []
            ),
            *(
                [Command("pictures", "", "Pictures, large", lambda: self.show_pictures(message=m["id"]), keys="I")]
                if of_message(m)
                else []
            ),
            *(
                [
                    Command(
                        "card",
                        "",
                        "Card of a plugin…" if len(cards) > 1 else f"Card: {cards[0].title}",
                        None if len(cards) > 1 else cards[0].run,
                        keys="K",
                        list=(lambda: cards) if len(cards) > 1 else None,
                    )
                ]
                if (cards := self.card_commands(m["id"]))
                else []
            ),
            *(
                [Command("files", "", "Attached files…", list=lambda: self.sent_files(m), keys="A")]
                if any(p.get("type") == "file" or has_prompt(p) for p in m["parts"])
                else []
            ),
            *(
                [
                    Command("notes", "", "Read the notes made here", lambda: self.read_notes(m), keys="N"),
                    Command(
                        "edit-notes",
                        "",
                        "Edit the notes made here",
                        lambda: self.edit_notes(m),
                        off=busy or ("Newer notes are used in place of these" if m.get("old_notes") else ""),
                    ),
                    Command(
                        "drop-notes",
                        "",
                        "Delete these notes",
                        lambda: self.do(
                            "DELETE", f"/messages/{m['id']}/compact", None, "The model gets the messages again"
                        ),
                        off=busy,
                    ),
                    Command(
                        "renew-notes",
                        "",
                        "Write these notes anew",
                        lambda: self.do("POST", f"/messages/{m['id']}/compact"),
                        off=busy or ("Newer notes are used in place of these" if m.get("old_notes") else ""),
                    ),
                ]
                if m.get("compact")
                else []
            ),
            *(
                [
                    Command(
                        "drop-step-notes",
                        "",
                        "Delete the notes inside this reply",
                        lambda: self.do(
                            "DELETE",
                            f"/messages/{m['id']}/compact?call={quote(inside)}",
                            None,
                            "The model gets the steps again",
                        ),
                        off=busy,
                    )
                ]
                if (inside := next((p["call_id"] for p in reversed(m["parts"]) if p.get("so_far")), ""))
                else []
            ),
            Command("raw", "", "Raw data", lambda: self.show_raw(m), keys="V"),
            Command("delete", "", "Delete…", lambda: self.delete_message(m), keys="X", off=busy),
        ]
        return [c for c in out if c.id in ("copy", "pin", "raw")] if live else out

    def show_raw(self: Any, m: Message) -> None:
        rest = {
            k: v
            for k, v in m.items()
            if k not in ("chat_id", "undo", "suggestions", "compact", "pinned", "form_state", "changes", "old_notes")
        }
        texts = [p["text"] for p in m["parts"] if p.get("type") == "text" and p["text"].strip()]
        self.push_screen(
            Reader("Raw data", lambda: "\n\n".join([*texts, json.dumps(rest, indent=2, ensure_ascii=False)]))
        )

    def delete_message(self: Any, m: Message) -> None:
        versions, all = goes_with(self.chat.messages, m)
        path = [x["id"] for x in self.chat.path]
        after, others = len(path) - 1 - path.index(m["id"]) if m["id"] in path else 0, versions - 1
        what = (
            "this message" + (f", its {counted(others, 'other version')}" if others else "") + " and everything after"
        )
        stay = (
            ""
            if not after
            else ", and the message after it stays"
            if after == 1
            else f", and the {after} messages after it stay"
        )

        async def go(below: bool) -> None:
            if await self.ask("DELETE", f"/messages/{m['id']}" + ("?below=1" if below else "")) is not None:
                self.leave_message()

        def sure(answer: str | None) -> None:
            if answer == "one":
                self.run_worker(go(False))
            elif answer == "all":
                self.push_screen(
                    Choose(
                        f"Really delete {counted(all, 'message')}?",
                        f"You are about to delete {what}: {counted(all, 'message')} with all versions. They are gone for good.",
                        [("no", "Keep them"), ("yes", f"Yes, delete {counted(all, 'message')}")],
                    ),
                    lambda a: self.run_worker(go(True)) if a == "yes" else None,
                )

        self.push_screen(
            Choose(
                "Delete this message?",
                f"Only this {'version of the message' if others else 'message'} is deleted{stay}. This cannot be undone.",
                [
                    ("no", "Keep it"),
                    ("one", "Delete only this"),
                    *([("all", "Delete it and everything after it…")] if after else []),
                ],
            ),
            sure,
        )

    # --- changing a message ---

    def edit_message(self: Any, m: Message) -> None:
        """Its text, or for a reply also a thought, and what a tool was asked and answered."""
        mine, rows = m["role"] == "user", []

        def one(key: str, title: str, text: str, about: str = "", json_only: bool = False, gone: bool = False) -> None:
            rows.append(
                Command(
                    key,
                    "",
                    title,
                    lambda: self._write_part(m, key, title, text, json_only, gone),
                    hint=one_line(about or text, 60),
                )
            )

        for i, p in enumerate(m["parts"]):
            if p.get("type") == "text":
                one(str(i), "Text", self.named(p["text"]) if mine else p["text"])
            elif p.get("type") == "reasoning":
                one(str(i), "Thought", p["text"], p.get("summary") or "", gone=True)
            elif p.get("type") == "tool":
                name = clean(p.get("tool") or p["name"])
                input = p.get("input") or p.get("args") or {}
                one(
                    f"{i}:args",
                    f"What {name} was called with",
                    json.dumps(input, indent=2, ensure_ascii=False),
                    brief(input),
                    json_only=True,
                    gone=True,
                )
                if p.get("result") is not None:
                    one(str(i), f"Result of {name}", p["result"])
        if not any(c.title == "Text" for c in rows):
            one(str(len(m["parts"])), "Text", "", "None yet")
        if len(rows) == 1:
            rows[0].run()  # type: ignore[misc]
        else:
            self.push_screen(Palette(rows, title="What do you want to change?"), lambda c: self.start(c) if c else None)

    def _write_part(self: Any, m: Message, key: str, title: str, text: str, json_only: bool, gone: bool) -> None:
        mine = m["role"] == "user"

        def check(new: str) -> str:
            if not json_only:
                return ""
            try:
                return "" if isinstance(json.loads(new), dict) else "This must be a JSON object: { … }"
            except ValueError as error:
                return f"Not valid JSON: {error}"

        def answer(given: tuple[str, str] | None) -> None:
            if not given:
                return
            what, new = given
            if what == "gone":
                texts: dict[str, Any] = {key.partition(":")[0]: None}
            elif what == "save" and new == text:
                return
            else:
                texts = {key: named.hide(new, self.library) if mine else new}
            if what == "again":
                self.to_end()
            self.do("PATCH", f"/messages/{m['id']}", {"texts": texts, "regenerate": what == "again"})

        buttons = [
            *([("again", "Save and regenerate")] if mine else []),
            ("save", "Save"),
            *([("gone", "Take it out")] if gone else []),
        ]
        hint = (
            "Regenerating keeps the old version. Save changes this one."
            if mine
            else "The model will see your edits. Tools are not run again."
            if json_only or title.startswith("Result")
            else "The model will see your edits."
        )
        self.push_screen(
            Write("Edit your message" if mine else title, text, buttons, hint, check, ".json" if json_only else ".md"),
            answer,
        )

    # --- notes in place of older messages ---

    def notes_command(self: Any) -> Command | None:
        if self.chat.compacting:
            return Command(
                "notes",
                "This chat",
                "Watch the notes being written",
                self.watch_notes,
                words="compact compaction",
                slash=["notes"],
            )
        m = next((m for m in reversed(self.chat.path) if m.get("compact")), None)
        return (
            Command(
                "notes",
                "This chat",
                "Read the notes for the model",
                lambda: self.read_notes(m),
                hint="In place of older messages",
                words="compact compaction summary",
                quiet=True,
                slash=["notes"],
            )
            if m
            else None
        )

    def watch_notes(self: Any) -> None:
        def said() -> str:
            n = self.chat.compacting
            return "They are done." if not n else n.get("text") or n.get("thought") or "The model reads the chat."

        self.push_screen(Reader("Notes on the older messages, as they are written", said, live=True))

    def read_notes(self: Any, m: Message) -> None:
        n = m["compact"]
        hint = (
            "Newer notes further down are used in place of these."
            if m.get("old_notes")
            else "The model gets these in place of the messages above. Nothing is deleted."
        )
        if n.get("changed") or n.get("gone"):
            hint += " Out of date: a message they tell of was edited or deleted since."
        size = f" {tokens(n['before'])} → {tokens(n['after'])} tokens." if n.get("before") else ""
        self.push_screen(
            Reader(
                "Notes for the model" + (", edited by you" if n.get("edited") else ""),
                lambda: n["text"],
                markdown=True,
                hint=hint + size,
            )
        )

    def edit_notes(self: Any, m: Message) -> None:
        self.push_screen(
            Write("Notes for the model", m["compact"]["text"], [("save", "Save")]),
            lambda given: (
                self.do("PATCH", f"/messages/{m['id']}/compact", {"text": given[1]})
                if given and given[1] != m["compact"]["text"]
                else None
            ),
        )

    # --- changed files ---

    def undo_files(self: Any, m: Message, again: bool) -> None:
        self.push_screen(UndoFiles(self.client, m["id"], self.chat.path[-1]["id"] == m["id"], again))

    def undo_last(self: Any) -> None:
        m = next((m for m in reversed(self.chat.path) if any(not c["undone"] for c in m.get("changes") or [])), None)
        self.undo_files(m, False) if m else self.tell("No change to a file is left to undo.")

    def show_diffs(self: Any, messages: list[Message], only: str = "") -> None:
        rows: list[Content] = []
        for m in messages:
            for p in m["parts"]:
                data = p.get("data") or {}
                if data.get("diff") and (not only or data.get("path") == only):
                    rows += [
                        Content.styled(clean(data.get("path") or p.get("tool") or "File"), "$accent bold"),
                        diff_of(data["diff"], 4000),
                        Content(""),
                    ]
        self.push_screen(Reader(only or "Changed files", lambda: Content("\n").join(rows)))

    def web_pages(self: Any, m: Message) -> list[Command]:
        """What a reply found and read there, each of them once."""
        pages = {p["url"]: p for part in m["parts"] for p in pages_of(part)}
        return [
            Command(
                f"page {url}",
                "",
                one_line(p.get("title") or url, 100),
                lambda x=url: self.ask_link(x),
                hint=about_page(p),
            )
            for url, p in pages.items()
        ]

    def changed_files(self: Any) -> None:
        """Every file that was changed in this chat, and the way back."""
        with_diff = [m for m in self.chat.path if any((p.get("data") or {}).get("diff") for p in m["parts"])]
        counts: dict[str, int] = {}
        for m in with_diff:
            for p in m["parts"]:
                if (p.get("data") or {}).get("diff"):
                    path = p["data"].get("path") or ""
                    counts[path] = counts.get(path, 0) + 1
        rows = [Command("all", "Look", "All changes", lambda: self.show_diffs(with_diff))] if counts else []
        rows += [
            Command(
                f"file {path}",
                "Look",
                clean(path) or "A file",
                lambda x=path: self.show_diffs(with_diff, x),
                hint=counted(n, "change"),
            )
            for path, n in counts.items()
        ]
        for m in reversed(self.chat.path):
            for again, group in ((False, "Undo"), (True, "Do again")):
                if paths := sorted({c["path"] for c in m.get("changes") or [] if c["undone"] is again}):
                    rows.append(
                        Command(
                            f"{group} {m['id']}",
                            group,
                            one_line(", ".join(paths), 200),
                            lambda x=m, a=again: self.undo_files(x, a),
                            hint=one_line(text_of(m), 40),
                        )
                    )
        if not rows:
            return self.tell("No file was changed in this chat.")
        self.push_screen(Palette(rows, title="Changed files"), lambda c: self.start(c) if c else None)
        return None

    # --- names of the Library ---

    def named(self: Any, text: str) -> str:
        return named.show(text, self.library) if "#lib:" in text or "#kb:" in text else text

    async def load_names(self: Any) -> None:
        place = self.workspace_id
        if not place or self.library_of[0] == place and time.monotonic() - self.library_of[1] < 20:
            return
        if self.library_of[0] != place:
            self.library = []
        self.library_of = (place, time.monotonic())
        with contextlib.suppress(Failed):  # The Library can be someone else's.
            found = named.with_names((await self.client.call("GET", f"/library/names?workspace={place}"))["items"])
            if self.workspace_id == place and found != self.library:
                self.library = found
                self.dirty |= {m["id"] for m in self.chat.path if any(k in text_of(m) for k in ("#lib:", "#kb:"))}
                self.redraw.set()

    @work(exclusive=True, group="names")
    async def names_for_box(self: Any) -> None:
        await self.load_names()
        self.main.query_one(Box).refresh_items()

    # --- completion, for the box ---

    @work(group="finder")
    async def _find(self: Any, word: str) -> None:
        if await self.finder.load(word):
            self.main.query_one(Box).refresh_items()

    def completions(self: Any, line: str, after: str) -> tuple[int, list[Command]]:
        """What fits to a # or an @ before the cursor, and where it begins. The text of a command is what is put there."""
        if (m := named.TYPED.search(line)) and not re.match(r"[\w:./-]", after):
            if self.library_of[0] != self.workspace_id or time.monotonic() - self.library_of[1] > 60:
                self.names_for_box()
            return m.start(1) - 1, [
                Command(f"tag {tag}", "", f"#{tag}", hint=f"{label}  {what}".strip(), insert=f"#{tag}")
                for tag, label, what in named.fitting(m[1], named.made_in(self.chat.path), self.library)
            ]
        if (m := local.TYPED.search(line)) and not re.match(r"[^\s)\]\"'”’,;]", after):
            word = m[1].removeprefix('"')
            if f"@{m[1]}" in self.picked or f'@{m[1]}"' in self.picked:
                return 0, []
            if not self.finder.known(word):
                self._find(word)
            return m.start(1) - 1, [
                Command(f"file {p}", "", p, hint="Folder" if p.endswith("/") else "", insert=local.mention(p))
                for p in self.finder.find(word)
            ]
        return 0, []

    def completed(self: Any, c: Command) -> str:
        """What is written for it. A folder goes on, so that something in it can be chosen."""
        if c.id.startswith("tag ") and c.insert.endswith(":"):
            return c.insert  # Only a prefix. What it holds is listed next.
        if c.id.startswith("file "):
            if c.title.endswith("/"):
                return c.insert.removesuffix('"')
            self.picked[c.insert] = Path(
                self.finder.root / local.full(c.title) if c.title.startswith("~") else self.finder.root / c.title
            )
        return c.insert + " "

    def mentioned(self: Any, text: str) -> list[Path]:
        """The files that were chosen with an @ and still stand in the text."""
        out = []
        for m in local.NAMED.finditer(text):
            path = self.picked.get(m[0]) or self.picked.get(m[0].rstrip(".,;:!?)"))
            if path and path not in out:
                out.append(path)
        return out

    def named_texts(self: Any, text: str) -> list[dict[str, Any]]:
        """Texts of the Library go along with the message that names them."""
        found = {i["id"]: i for *_, i in named.find_named(text, self.library) if i["kind"] == "text"}
        return list(found.values())

    # --- files of the next message ---

    @property
    def writing(self: Any) -> str:
        found = self.main.query(Box)
        return found.first(Box).text if found else ""

    def files_changed(self: Any) -> None:
        self.say_files()
        self.keep_draft()

    async def upload(self: Any, body: Callable[[], dict[str, str]]) -> dict[str, Any] | None:
        """One file as the server gives it back."""
        self.uploading += 1
        self.say_files()
        try:
            return await self.client.call("POST", "/attachments", await asyncio.to_thread(body))
        except (Failed, local.Unusable) as error:
            self.tell(error, bad=True)
            return None
        finally:
            self.uploading -= 1
            self.say_files()

    @work(group="upload")
    async def attach(self: Any, paths: list[Path], then: Callable[[], None] | None = None) -> None:
        chat = self.chat_id
        for path in paths:
            if part := await self.upload(lambda p=path: local.body_of(p)):
                self.add_file(chat, part)
        if then:
            then()

    def add_file(self: Any, chat: str | None, part: dict[str, Any]) -> None:
        if chat == self.chat_id:
            self.files.append(part)
            self.files_changed()
        else:  # The user went on to another chat meanwhile.
            text, files, marks = self.drafts.get(chat, ("", [], {}))
            self.drafts[chat] = (text, [*files, part], marks)

    @work(group="upload")
    async def attach_text(self: Any, text: str) -> None:
        chat, n = self.chat_id, sum(str(f.get("name", "")).startswith("Pasted text") for f in self.files)
        if part := await self.upload(lambda: local.text_body(f"Pasted text{f' {n + 1}' if n else ''}.txt", text)):
            self.add_file(chat, part)
        elif chat == self.chat_id:
            self.main.query_one(Box).insert(text)  # Never lose it.

    def pasted(self: Any, text: str) -> str | None:
        """What a paste puts into the box, or None when it became a file."""
        if files := local.dropped(text):
            pictures = [f for f in files if f.suffix.lower() in local.PICTURES]
            if pictures:
                self.attach(pictures)
            said = []
            for file in files:
                if file not in pictures:
                    word = local.mention(str(file))
                    self.picked[word] = file
                    said.append(word)
            return " ".join(said) + " " if said else None
        limit = self.paste_limit
        if limit and len(text) > limit:
            self.attach_text(clean(text))
            return None
        return clean(text)

    @work(exclusive=True, group="clipboard")
    async def paste_picture(self: Any) -> None:
        """A terminal hands over no pictures, so the clipboard is asked."""
        files, picture = await asyncio.to_thread(local.from_clipboard)
        if files:
            self.attach(files)
        elif picture:
            chat = self.chat_id
            try:
                if part := await self.upload(lambda: {**local.body_of(picture), "name": "Pasted picture.png"}):
                    self.add_file(chat, part)
            finally:
                picture.unlink(missing_ok=True)
        else:
            self.tell("There is no picture in the clipboard.")

    async def gather(self: Any, text: str) -> list[dict[str, Any]] | None:
        """Everything that goes along with a text, or None when one of the files cannot."""
        out = list(self.files)
        for path in self.mentioned(text):
            part = await self.upload(lambda p=path: local.body_of(p))
            if part is None:
                return None
            out.append(part)
        for item in self.named_texts(text):
            if (mark := self.marks.get(item["id"], {})).get("whole"):
                out.append(
                    {
                        "type": "whole",
                        "id": item["id"],
                        "name": item["name"],
                        **({"keep": True} if mark.get("keep") else {}),
                    }
                )
        return out

    def size_of(self: Any, chars: int, flags: dict[str, Any]) -> str:
        limit = max(self.settings.get("attach_limit") or START, START)
        said = f"{tokens(chars / 3.7)} tokens"
        return (
            f"{said}, all of it, kept"
            if flags.get("keep")
            else f"{said}, all of it"
            if flags.get("whole")
            else f"{said}, only the start"
            if chars > limit
            else said
        )

    def say_files(self: Any) -> None:
        if not (found := self.main.query("#files")):
            return
        line, text, out = found.first(Static), self.writing, []
        for f in self.files:
            if f["type"] == "file":
                out.append(
                    f"{self.signs['file']} {one_line(f['name'], 40)} ({self.size_of(f.get('size') or len(f['text']), f)})"
                )
            else:
                out.append(
                    f"{self.signs['made' if f['type'] == 'made' else 'picture']} {one_line(f.get('name') or f.get('tag') or 'Picture', 40)}"
                )
        out += [f"{self.signs['file']} {one_line(p.name, 40)}" for p in self.mentioned(text)]
        out += [
            f"{self.signs['file']} {one_line(i['name'], 40)} ({self.size_of(i['size'], self.marks.get(i['id'], {}))})"
            for i in self.named_texts(text)
        ]
        if self.uploading:
            out.append("Reading a file…")
        line.display = bool(out)
        key = self.options.key("files")
        line.update(
            Content.styled(
                "   ".join(out) + (f"   {key} changes them" if key and (self.files or self.named_texts(text)) else ""),
                "$muted",
            )
        )

    def change_files(self: Any) -> None:
        """What goes along with the next message."""
        text, box = self.writing, self.main.query_one(Box)

        def flag(f: dict[str, Any], **flags: bool) -> None:
            f.update(flags)
            self.files_changed()

        def rows_of(
            f: dict[str, Any],
            size: int,
            remove: Callable[[], None] | None,
            read: Callable[[], None] | None = None,
            back: Callable[[], None] | None = None,
        ) -> list[Command]:
            whole, keep = bool(f.get("whole")), bool(f.get("keep"))
            long = size > max(self.settings.get("attach_limit") or START, START)
            return [
                *([Command("read", "", "Read it", read)] if read else []),
                *(
                    [
                        Command(
                            "whole",
                            "",
                            "Send only the start" if whole else "Send all of it, however long it is",
                            lambda: flag(f, whole=not whole, keep=False),
                        )
                    ]
                    if long or whole
                    else []
                ),
                Command(
                    "keep",
                    "",
                    "Do not keep it after compaction" if keep else "Send all of it and keep it, also after compaction",
                    lambda: flag(f, keep=not keep, **({} if keep else {"whole": True})),
                ),
                *([Command("back", "", "Put its text into the message", back)] if back else []),
                *([Command("remove", "", "Take it out", remove)] if remove else []),
            ]

        def take_out(f: dict[str, Any]) -> None:
            self.files = [x for x in self.files if x is not f]
            if f["type"] == "image":
                self.do("DELETE", f"/attachments/{f['url'].rsplit('/', 1)[-1]}")
            self.files_changed()

        def put_back(f: dict[str, Any]) -> None:
            self.files = [x for x in self.files if x is not f]
            box.insert(clean(f["text"]))
            self.files_changed()

        rows = []
        for n, f in enumerate(self.files):
            name = one_line(f.get("name") or f.get("tag") or "Picture", 80)
            if f["type"] == "file":
                rows.append(
                    Command(
                        f"{n}",
                        "",
                        name,
                        hint=self.size_of(f.get("size") or len(f["text"]), f),
                        list=lambda f=f: rows_of(
                            f,
                            f.get("size") or len(f["text"]),
                            lambda: take_out(f),
                            lambda: self.push_screen(Reader(one_line(f["name"]), lambda: f["text"])),
                            lambda: put_back(f),
                        ),
                    )
                )
            else:
                rows.append(
                    Command(
                        f"{n}",
                        "",
                        name,
                        hint=told_or_not(f),
                        list=lambda f=f, name=name: [
                            *self.prompt_commands(f, name, lambda told: flag(f, told=told)),
                            Command("remove", "", "Take it out", lambda: take_out(f)),
                        ],
                    )
                    if f.get("prompt")
                    else Command(f"{n}", "", f"Take out {name}", lambda f=f: take_out(f))
                )
        for item in self.named_texts(text):
            mark = self.marks.setdefault(item["id"], {})
            rows.append(
                Command(
                    item["id"],
                    "",
                    one_line(item["name"], 80),
                    hint=self.size_of(item["size"], mark),
                    list=lambda m=mark, i=item: rows_of(m, i["size"], None),
                )
            )
        rows.append(Command("add", "", "Attach a file of this computer…", self.begin_mention))
        rows.append(
            Command(
                "clipboard",
                "",
                "Attach the picture in the clipboard",
                self.paste_picture,
                keys=self.options.key("paste_picture"),
            )
        )
        if made := named.made_in(self.chat.path):
            rows.append(
                Command(
                    "made",
                    "",
                    "Attach a picture of this chat…",
                    list=lambda: [
                        Command(
                            p["tag"],
                            "",
                            one_line(p["label"], 100),
                            lambda p=p: self.attach_made(p),
                            hint=f"#{p['tag']}",
                        )
                        for p in reversed(made)
                    ],
                )
            )
        self.push_screen(Palette(rows, title="Files of your message"), lambda c: self.start(c) if c else None)

    def attach_made(self: Any, p: dict[str, Any]) -> None:
        self.files.append(
            {"type": "made", "message": p["message"], "extra": p["extra"], "tag": p["tag"], "name": p["label"]}
        )
        self.files_changed()

    def begin_mention(self: Any) -> None:
        box = self.main.query_one(Box)
        before = box.document.get_line(box.cursor_location[0])[: box.cursor_location[1]]
        box.insert(" @" if before and not before[-1].isspace() else "@")
        box.focus()

    async def attach_path(self: Any, text: str) -> None:
        if not text:
            return self.begin_mention()
        files = local.dropped(text) or [local.full(text.strip("\"'"))]
        self.attach(files)
        return None

    def prompt_commands(self: Any, f: dict[str, Any], name: str, tell: Callable[[bool], None]) -> list[Command]:
        """For a picture that says how it was made: whether the model gets that."""
        return [
            Command(
                "told",
                "",
                "Do not give the model its prompt" if f.get("told") else "Give the model its prompt",
                lambda: tell(not f.get("told")),
            ),
            Command(
                "read", "", "Read how it was made", lambda: self.push_screen(Reader(name, lambda: clean(f["prompt"])))
            ),
        ]

    def sent_files(self: Any, m: Message) -> list[Command]:
        """The files of a message that was sent, and how much of them the model gets. Also its pictures that have a prompt."""

        def flag(p: dict[str, Any], **flags: bool) -> None:
            self.do("PUT", f"/messages/{m['id']}/whole", {"file": p["id"], **flags})

        def called(p: dict[str, Any]) -> str:
            return one_line(p.get("name") or p.get("tag") or "Picture", 100)

        def of_picture(p: dict[str, Any]) -> list[Command]:
            return self.prompt_commands(p, called(p), lambda told: flag(p, told=told))

        def of(p: dict[str, Any]) -> list[Command]:
            rows = [
                Command(
                    "read",
                    "",
                    "Read it, as the model got it",
                    lambda: self.push_screen(Reader(one_line(p["name"]), lambda: p["text"])),
                )
            ]
            if p.get("id"):
                rows.append(
                    Command(
                        "whole",
                        "",
                        "Send only the start again" if p.get("whole") else "Send all of it",
                        lambda: flag(p, whole=not p.get("whole")),
                    )
                )
                rows.append(
                    Command(
                        "keep",
                        "",
                        "Do not keep it after compaction"
                        if p.get("keep")
                        else "Send all of it and keep it, also after compaction",
                        lambda: flag(p, keep=not p.get("keep")),
                    )
                )
            if p.get("newer"):
                rows.append(
                    Command("newest", "", "Use the newest version from the Library", lambda: flag(p, newest=True))
                )
            return rows

        return [
            Command(
                str(i),
                "",
                called(p),
                hint=self.size_of(p.get("size") or len(p["text"]), p) + (", changed since" if p.get("newer") else "")
                if p["type"] == "file"
                else told_or_not(p),
                list=lambda p=p: of(p) if p["type"] == "file" else of_picture(p),
            )
            for i, p in enumerate(m["parts"])
            if p.get("type") == "file" or has_prompt(p)
        ]

    # --- drafts ---

    def keep_draft(self: Any) -> None:
        """What stands in the box is on the server a moment later: it is there after a restart, and in a workspace with a password also on the page."""
        if (
            self.drafting
            or not self.live
            or not self.workspace_id
            or (self.chat.info if self.chat_id else self.new).get("temporary")
            or self.chat_id
            and not self.chat.info
        ):
            return
        self.unsaved = (self.workspace_id, self.chat_id, named.hide(self.writing, self.library), list(self.files))
        if self.draft_timer:
            self.draft_timer.stop()
        self.draft_timer = self.set_timer(0.8, lambda: self.run_worker(self.save_draft()))

    async def save_draft(self: Any) -> None:
        if not self.unsaved:
            return
        (place, chat, text, files), self.unsaved = self.unsaved, None
        state = (text, json.dumps(files))
        if self.kept_drafts.get((place, chat), ("", "[]")) == state:
            return
        with contextlib.suppress(Failed):  # It still stands in the box.
            await self.client.call("PUT", f"/workspaces/{place}/drafts", {"chat": chat, "text": text, "files": files})
            self.kept_drafts[place, chat] = state

    def put_draft(self: Any, draft: tuple[str, list[Any], dict[str, Any]]) -> None:
        self.drafting = True
        self.files, self.marks = list(draft[1]), dict(draft[2])
        self.main.query_one(Box).put(draft[0])
        self.say_files()
        self.call_after_refresh(setattr, self, "drafting", False)

    @work(exclusive=True, group="draft")
    async def fetch_draft(self: Any) -> None:
        """It may have been written on the page or in another terminal. What was typed here since counts more."""
        place, chat, key = self.workspace_id, self.chat_id, (self.workspace_id, self.chat_id)
        await self.save_draft()
        await self.load_names()
        try:
            drafts = (await self.client.call("GET", f"/workspaces/{place}/drafts"))["drafts"]
        except Failed:
            return
        if (self.workspace_id, self.chat_id) != (place, chat) or self.unsaved:
            return
        found = next((d for d in drafts if d["chat"] == chat), {"text": "", "files": []})
        here = (named.hide(self.writing, self.library), json.dumps(self.files))
        if here not in (self.kept_drafts.get(key, ("", "[]")), ("", "[]")):
            return
        self.kept_drafts[key] = (found["text"], json.dumps(found["files"]))
        if here != self.kept_drafts[key]:
            files = [f for f in found["files"] if isinstance(f, dict) and f.get("type") in ("file", "image", "made")]
            self.put_draft((self.named(found["text"]), files, {}))

    # --- the lines around the box ---

    @property
    def suggestions(self: Any) -> list[str]:
        path = self.chat.path
        return [str(s) for s in (path[-1].get("suggestions") or [])][:MOST] if path and not self.chat.running else []

    def say_around(self: Any) -> None:
        """Plan, goal and suggestions, as far as there is room."""
        if not self.main.query("#plan"):
            return
        height, signs = self.size.height, self.signs
        asking, line, goal = (
            self.chat.waiting is not None,
            self.main.query_one("#plan", Static),
            self.main.query_one("#goal", Static),
        )
        found = plan_of(self.chat.path) if height >= 10 else None
        line.display = bool(found and found[1])
        if found and found[1]:
            steps, key = found[1], self.options.key("plan")
            done, now = (
                sum(s["state"] == "done" for s in steps),
                next((i for i, s in enumerate(steps) if s["state"] == "now"), None),
            )
            fold, most = self.folded or asking or height < 20, max(3, height // 5)
            head = Content.assemble(
                (f"Plan: {done} of {len(steps)} done", "$ink"),
                (
                    f"  {one_line(steps[now]['text'], 100)}"
                    if fold and now is not None
                    else f"  {key} folds it, /plan changes it"
                    if key and not fold
                    else "",
                    "$muted",
                ),
            )
            at = next((i for i, s in enumerate(steps) if s["state"] != "done"), 0)
            start = max(0, min(at - 1, len(steps) - most))
            look = {
                "done": (signs["done"], "$good", "$muted"),
                "now": (signs["run"], "$accent", "$ink"),
                "todo": (signs["wait"], "$muted", "$muted"),
            }
            rows = (
                []
                if fold
                else [
                    Content.assemble(
                        (f"{look[s['state']][0]} ", look[s["state"]][1]),
                        (one_line(s["text"], 200), look[s["state"]][2]),
                    )
                    for s in steps[start : start + most]
                ]
            )
            if rows and len(steps) > most:
                rows.append(Content.styled(f"{len(steps) - most} more", "$muted"))
            line.update(Content("\n").join([head, *rows]))
        g = self.chat.info.get("goal") if height >= 10 else None
        goal.display = bool(g)
        if g:
            colour = {"done": "$good", "blocked": "$danger", "limit": "$danger", "on": "$accent"}.get(
                g["state"], "$muted"
            )
            minutes = g["seconds"] // 60
            spent = f"{counted(g['turns'], 'turn')}, {f'{int(minutes)} min' if minutes else '{} s'.format(int(g['seconds']))}"
            rows = [
                Content.assemble(
                    (f"Goal: {goal_state(g, bool(self.chat.running))}", colour),
                    (f"  {spent}  {one_line(g['text'], 300)}", "$muted"),
                )
            ]
            if g.get("said") and g["state"] != "limit" and height >= 24 and not self.folded:
                rows.append(
                    Content.styled(
                        ("Still missing: " if g["state"] == "on" else "") + one_line(g["said"], 300), "$muted"
                    )
                )
            goal.update(Content("\n").join(rows))
        said, box = self.suggestions, self.main.query_one(Suggest)
        box.display = bool(said) and height >= 22 and not self.writing.strip() and not self.files
        if box.display:
            box.show(said, self.signs["next"])
        self.say_files()

    def take_suggestion(self: Any, at: int) -> bool:
        """Into the box, where it can still be changed. Enter sends it."""
        if at >= len(self.suggestions):
            return False
        box = self.main.query_one(Box)
        box.put(clean(self.suggestions[at]))
        box.focus()
        return True

    @on(Suggest.Taken)
    def _suggested(self: Any, event: Suggest.Taken) -> None:
        self.take_suggestion(event.at)

    def fold_around(self: Any) -> None:
        self.folded = not self.folded
        self.say_around()

    def edit_plan(self: Any) -> None:
        """One line for each step."""
        if not self.chat.path:
            return self.tell("Write a message first.")
        chat, (id, steps) = self.chat_id, plan_of(self.chat.path) or self._last_plan()

        def answer(given: tuple[str, str] | None) -> None:
            if given:
                self.do(
                    "PUT",
                    f"/chats/{chat}/plan",
                    {"from": id, "steps": [] if given[0] == "gone" else read_plan(given[1], steps)},
                )

        hint = "One step for each line: [ ] not started, [>] in progress, [x] done. The model hears of it with the next message or result."
        self.push_screen(
            Write(
                "Change the plan" if steps else "A new plan",
                plan_text(steps) or "[ ] ",
                [("save", "Save"), *([("gone", "Throw the plan away")] if steps else [])],
                hint,
            ),
            answer,
        )
        return None

    def _last_plan(self: Any) -> tuple[str, list[dict[str, Any]]]:
        """One that is over is not shown any more, but the server still goes by its id."""
        for m in reversed(self.chat.path):
            last = next(
                (
                    p["call_id"]
                    for p in reversed(m["parts"])
                    if p.get("type") == "tool" and p.get("server") == "plan" and (p.get("data") or {}).get("steps")
                ),
                "",
            )
            if (own := m.get("plan")) and own["after"] == last:
                return f"user:{own['at']}", []
            if last:
                return last, []
        return "", []

    # --- what the model sees ---

    @work(exclusive=True, group="context")
    async def show_context(self: Any) -> None:
        """The next request, every part in the order it is sent and word for word."""
        seen = await self.ask("GET", f"/chats/{self.chat_id}/context")
        if not seen:
            return
        pieces = pieces_of(seen)
        total, most = sum(p["tokens"] for p in pieces), seen.get("context_length")
        groups: dict[str, int] = {}
        for p in pieces:
            groups[p["group"]] = groups.get(p["group"], 0) + p["tokens"]
        note = [
            f"{total:,} tokens"
            + (f" of {most:,}, {tokens(max(0, most - total - (seen.get('room') or 0)))} free" if most else "")
            + (f", {tokens(seen['room'])} kept for the reply" if seen.get("room") else "")
        ]
        back, room = self.look["bg"], seen.get("room") or 0
        parts = [(name, n, tone(name, self.look)) for name, n in sorted(groups.items(), key=lambda g: -g[1])]
        if most:
            parts += [
                ("Free", max(0, most - total - room), mix(back, self.look["text"], 0.12)),
                ("Kept for the reply", room, mix(back, self.look["text"], 0.3)),
            ]
        parts = [p for p in parts if p[1] > 0]
        if seen.get("left_out"):
            note.append(f"The {seen['left_out']} oldest messages no longer fit and are left out.")
        rows = [
            Command(
                str(i),
                "",
                f"{p['name']}: {one_line(p['preview'], 200)}",
                hint=f"{p['group']}  {tokens(p['tokens']).rjust(5)}  {share(p['tokens'], total).rjust(5)}",
                words=p["text"][:20_000],
                mark=tone(p["group"], self.look),
            )
            for i, p in enumerate(pieces)
        ]
        stay = str(len(rows) - 1)  # The newest message is what most people look for.
        while picked := await self.push_screen_wait(
            Palette(rows, title="What the model sees", note="\n".join(note), stay=stay, above=Bar(parts))
        ):
            stay, p = picked.id, pieces[int(picked.id)]
            await self.push_screen_wait(Reader(f"{p['name']}, {p['tokens']:,} tokens", lambda p=p: p["text"]))

    # --- pictures ---

    def show_pictures(self: Any, shown: Shown | None = None, message: str = "") -> None:
        """One of them large, or else the last, with all the others of the chat beside it."""
        all = (
            [s for s in self.page.all if s.url]
            if shown and getattr(self.page, "all", None) and isinstance(self.page.all, list)
            else [s for m in self.chat.path for s in of_message(m)]
        )
        if shown and shown not in all:  # From a visual reply, or a question on the side.
            all = next((g.shown for g in self.main.query(Gallery) if shown in g.shown), [shown])
        if not all:
            return self.tell("There are no pictures in this chat.")
        at = all.index(shown) if shown else next((i for i, s in enumerate(all) if s.message == message), len(all) - 1)

        def end(what: tuple[str, Shown] | None) -> None:
            if what:
                box = self.main.query_one(Box)
                box.focus()
                box.insert(f"#{what[1].tag} ")

        self.push_screen(Viewer(all, at), end)
        return None

    def viewer_of(self: Any, all: list[Shown]) -> Viewer:
        return Viewer(all, 0)

    def newer(self: Any, shown: Shown) -> list[Shown]:
        """What stands in the place of a preview by now."""
        e = next(
            (
                e
                for m in self.chat.messages
                if m["id"] == shown.message
                for e in m.get("extras") or []
                if e["id"] == shown.extra
            ),
            None,
        )
        if not e:
            return [shown]
        if e["status"] == "running":
            return [replace(shown, url=self.pictures.lives.get(e["id"], (0, shown.url))[1])]
        return of_extra(e, shown.message, failed=True)

    def action_stop_making(self: Any, message: str, extra: str) -> None:
        """Stops a picture. What came of it so far stays when there is something."""

        async def go() -> None:
            here = [m for m in self.main.query(Making) if m.message == message]
            for one in here:
                one.stopping.add(extra)
                one.draw()
            if await self.ask("POST", f"/messages/{message}/extras/{extra}/stop") is None:
                for one in here:
                    one.stopping.discard(extra)
                    one.draw()

        self.run_worker(go())

    def end_previews(self: Any, runs: list[str]) -> None:
        """What is over needs no preview any more. A moment later, as the large picture may still show one."""

        def end() -> None:
            still = {e["id"] for m in self.chat.messages for e in running(m.get("extras"))}
            for run in runs:
                if run not in still:
                    self.pictures.end_live(run)

        if runs and self.is_running:
            self.set_timer(3, end)

    def making_commands(self: Any, m: Message, group: str = "", keys: bool = True) -> list[Command]:
        made = titled(m.get("extras") or [], self.cards_of(m))
        path = f"/messages/{m['id']}/extras"
        return [
            *(
                Command(
                    f"stop {e['id']}",
                    group,
                    f"Stop making {name_of(e)}",
                    lambda e=e: self.action_stop_making(m["id"], e["id"]),
                    keys="S" if keys and n == 0 else "",
                )
                for n, e in enumerate(running(made))
            ),
            *(
                Command(
                    f"share {e['id']}",
                    group,
                    f"The model can see {name_of(e)}",
                    lambda e=e, on=seen: self.do("PATCH", f"{path}/{e['id']}", {"shared": not on}),
                    keys="H" if keys and n == 0 else "",
                    hint="It gets it at its next step",
                    on=seen,
                    switch=True,
                )
                for n, (e, seen) in enumerate(shareable(made))
            ),
            *(
                Command(
                    f"again {e['id']}",
                    group,
                    f"Make {name_of(e)} once more",
                    lambda e=e: self.do("POST", f"{path}/{e['id']}/again"),
                    keys="T" if keys and n == 0 else "",
                    hint=one_line(e.get("note") or "", 60),
                )
                for n, e in enumerate(e for e in made if e.get("status") == "error" and e.get("again"))
            ),
        ]

    def with_picture(self: Any, what: str, shown: Shown) -> None:
        if shown.live:
            return self.browse() if what == "o" else self.tell("It is still being made. Save it once it is done.")
        if what == "o":
            return self.open_url(self.client.address + shown.url)
        self.save_picture(shown)
        return None

    def play_picture(self: Any, shown: Shown) -> None:
        here = [p for p in self.main.query(Picture) if p.shown.url == shown.url]
        for n, one in enumerate(here):
            one.turn() if n == 0 else one.refresh()

    def save_picture(self: Any, shown: Shown) -> None:
        name = re.sub(r"[^\w.-]+", "-", shown.tag.partition(":")[2] or shown.name).strip("-.")[:80] or "picture"
        ending = "." + shown.url.rpartition(".")[2]
        self.save_as(
            name if name.lower().endswith(ending) else name + ending,
            lambda: self.pictures.file(shown.url),
            picture=True,
        )

    @work(exclusive=True, group="save-as")
    async def save_as(self: Any, name: str, get: Callable[[], Awaitable[bytes]], picture: bool = False) -> None:
        if picture:  # One that was compressed is a JPG at the address of a PNG.
            try:
                name = local.named_as(name, await get())
            except Failed as error:
                return self.tell(error, bad=True)
        said, note = str(Path.cwd() / local.safe_name(name)), ""
        while said := await self.push_screen_wait(Line("Save it as", said, note=note)):
            file = local.full(said)
            try:
                data = await get()

                def write(file: Path = file, data: bytes = data) -> None:
                    with file.open("xb") as out:  # Never over something that is there.
                        out.write(data)

                await asyncio.to_thread(write)
                return self.tell(f"Saved as {file}")
            except FileExistsError:
                note = "There is a file with this name already."
            except (OSError, Failed) as error:
                note = f"It could not be saved: {getattr(error, 'strerror', None) or error}"
        return None

    # --- a question on the side ---

    async def ask_aside(self: Any, text: str) -> None:
        chat = self.chat_id
        if not text:
            return self.open_aside() if chat in self.asides else self.tell("Write the question after /aside.")
        if (files := await self.gather(text)) is None:
            return self.main.query_one(Box).put(f"/aside {text}")
        before = self.asides.get(chat)
        made = await self.ask(
            "POST", f"/chats/{chat}/aside", {"text": named.hide(text, self.library), "attachments": files}
        )
        if not made:
            return self.main.query_one(Box).put(f"/aside {text}") if not self.writing else None
        self.files, self.marks, self.asides[chat] = [], {}, made["id"]
        self.files_changed()
        if before:  # One at a time. The older one can be gone already.
            with contextlib.suppress(Failed):
                await self.client.call("DELETE", f"/chats/{before}")
        self.open_aside()
        return None

    def open_aside(self: Any) -> None:
        chat, id = self.chat_id, self.asides[self.chat_id]

        async def end(what: str) -> None:
            if (
                what == "gone"
                or await self.ask(
                    "POST" if what == "keep" else "DELETE", f"/chats/{id}" + ("/keep" if what == "keep" else "")
                )
                is not None
            ):
                self.asides.pop(chat, None)
                if what == "keep":
                    self.open(id)

        self.push_screen(
            Aside(self.client, id, bool(self.me.get("admin"))),
            lambda what: self.run_worker(end(what)) if what else None,
        )


# --- what the model sees, in pieces. The same as in ContextDialog.tsx ---

GROUPS = {
    "user": "Your system prompt",
    "openui": "Visual instructions",
    "notes": "Notes from tool servers",
    "catalogue": "Tools",
    "plugins": "Plugins",
}
ROLES = {
    "user": ("You", "Your messages"),
    "assistant": ("Reply", "Replies"),
    "tool": ("Tool result", "Tool calls and results"),
}
_ADDED = re.compile(r"<context>\n(.*?)\n</context>\s*", re.S)


def share(n: float, of: float) -> str:
    part = 100 * n / (of or 1)
    return "<0.1%" if 0 < part < 0.1 else f"{part:.1f}%"


def _kind_of(text: str) -> tuple[str, str]:
    if re.match(r"The first \d+ messages of this chat were replaced by notes", text):
        return "Compaction notes", "Compaction"
    if re.match(r"The user pinned the following|Message \d+, pinned\.|From message \d+, kept whole", text):
        return "Pinned messages", "Pinned messages"
    return "Added by CalHarness", "System"


def pieces_of(seen: dict[str, Any]) -> list[dict[str, Any]]:
    def piece(name: str, group: str, count: float, preview: str, text: str) -> dict[str, Any]:
        return {"name": clean(name), "group": group, "tokens": round(count), "preview": preview[:200], "text": text}

    out = [
        piece(s["title"], GROUPS.get(s["id"], "App instructions"), s["tokens"], s["text"], s["text"])
        for s in seen["sections"]
    ]
    out += [
        piece(
            t["function"]["name"],
            "Tools",
            t["tokens"],
            t["function"].get("description") or "",
            json.dumps(t["function"], indent=2, ensure_ascii=False),
        )
        for t in seen["tools"]
    ]
    tools = {c["id"]: c["function"]["name"] for m in seen["messages"] for c in m.get("tool_calls") or []}
    for m in seen["messages"]:
        parts = [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"] or []
        texts, pictures = [p["text"] for p in parts if p["type"] == "text"], sum(p["type"] != "text" for p in parts)
        count, name, group = m["tokens"], *ROLES.get(m["role"], (m["role"], "Replies"))
        if m["role"] == "user":
            added = [a for t in texts for a in _ADDED.findall(t)]
            texts = [t for t in (_ADDED.sub("", t) for t in texts) if t.strip()]
            # Pictures are worth 1000 tokens for the server.
            letters = sum(map(len, added)) + sum(map(len, texts)) + 4000 * pictures or 1
            for a in added:
                out.append(piece(*_kind_of(a), m["tokens"] * len(a) / letters, a, a))
                count -= round(m["tokens"] * len(a) / letters)
            if added and not texts and not pictures:
                continue
        elif m.get("tool_call_id") in tools:
            name = f"Result of {tools[m['tool_call_id']]}"
        calls = [f"Calls {c['function']['name']}\n{c['function']['arguments']}" for c in m.get("tool_calls") or []]
        thought = [f"Thought\n{m['reasoning_content']}"] if m.get("reasoning_content") else []
        body = "\n\n".join([*thought, *texts, *([counted(pictures, "picture")] if pictures else []), *calls])
        out.append(
            piece(
                name,
                group,
                max(0, count),
                " ".join(texts).strip()
                or (calls[0].split("\n")[0] if calls else "Picture" if pictures else "Added by CalHarness"),
                body,
            )
        )
    return out
