"""Letting others see something, and chats as files: links, people, export and import. As Sharing.tsx, Users.tsx, ExportDialog.tsx and ImportDialog.tsx of the page."""

from __future__ import annotations

import base64
import io
import json
import secrets
import time
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .acting import counted
from .chat import clean, one_line
from .client import Failed
from .commands import Command
from .forms import Form
from .pages import ago, weight
from .windows import Line, Palette

ACCESS = {"open": "Anyone with the link", "login": "Signed-in users"}
LEVELS = {
    "read": ("Read", "Can read the chats, and nothing else"),
    "interact": ("Read and interact", "Can also write in the chats that are there"),
    "full": ("Full access", "Can also start, change and delete chats"),
}
ENDS = {
    "": "Never",
    "1": "After a day",
    "7": "After a week",
    "30": "After 30 days",
    "365": "After a year",
    "at": "At a date and time…",
}
START = {
    "work": "batched",
    "line": False,
    "thinking": "full",
    "tools": "full",
    "notes": True,
    "versions": False,
    "raw": False,
    "agents": False,
}
LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # Without those that look alike.
IMPORT_MOST, PICTURE_MOST, TEXT_MOST = 64_000_000, 25 * 1024 * 1024, 400_000_000
WHY = {
    "open": "No account needed. The easiest to send to a friend.",
    "login": "Only people with an account on this CalHarness. For things that stay in the house.",
    "batched": "The work between two texts is folded into one line, so the conversation reads well.",
    "each": "Every thought and tool call stands in the open, in order. For following exactly how the model got there.",
}


def random_password() -> str:
    """Five groups of four, about 100 bits."""
    return "-".join("".join(secrets.choice(LETTERS) for _ in range(4)) for _ in range(5))


def moment(at: float) -> str:
    return time.strftime("%d %b %Y, %H:%M", time.localtime(at / 1000))


def when(text: str) -> tuple[int, str]:
    """A date with a time in milliseconds, or what is wrong with it."""
    for form in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%d.%m.%Y %H:%M", "%d/%m/%Y %H:%M"):
        try:
            at = datetime.strptime(" ".join(text.replace("T", " ").split()), form).timestamp()
        except (ValueError, OverflowError, OSError):
            continue
        return (
            (0, "That time is over already.")
            if at <= time.time()
            else (0, "At most ten years from now.")
            if at > time.time() + 3650 * 86400
            else (round(at * 1000), "")
        )
    return 0, "Write it like 2027-03-31 18:00."


def local(form: Form, key: str) -> Any:
    """Saves into the page itself: a form that is sent later."""

    async def save(value: Any) -> bool:
        setattr(form, key, value)
        return True

    return save


def what_to_show(form: Any, agents: int) -> list[dict[str, Any]]:
    """How much of the work others see. The same choices as on the page, kept until the program ends."""
    shown = form.app.shared_options
    whole = shown["work"] == "each" or not shown["line"]

    def save(key: str) -> Any:
        async def put(value: Any) -> bool:
            form.app.shared_options = {**form.app.shared_options, key: value}
            return True

        return put

    def choice(name: str, label: str, of: dict[str, str], hint: str) -> dict[str, Any]:
        return {
            "kind": "choice",
            "name": name,
            "label": label,
            "value": shown[name],
            "options": [{"value": k, "label": v} for k, v in of.items()],
            "hint": hint,
            "save": save(name),
        }

    out = [
        {"kind": "heading", "text": "What it shows"},
        choice("work", "Steps", {"batched": "Batched", "each": "One by one"}, WHY[shown["work"]]),
    ]
    if shown["work"] != "each":
        out.append(
            {
                "kind": "switch",
                "name": "line",
                "label": "Only a summary of each batch",
                "value": shown["line"],
                "hint": "Only what was done, with nothing behind it. For readers who care about the answer and not the steps.",
                "save": save("line"),
            }
        )
    if whole:
        out += [
            choice(
                "thinking",
                "Thinking",
                {"full": "Full", "summary": "Summary", "none": "None"},
                {
                    "full": "Every word the model thought. For showing how it reasons.",
                    "summary": "One sentence for each thought. The gist, without the rambling.",
                    "none": "Left out. Keeps the reasoning to yourself.",
                }[shown["thinking"]],
            ),
            choice(
                "tools",
                "Tool calls",
                {"full": "Full", "summaries": "Names", "none": "None"},
                {
                    "full": "What went in and what came out, with paths and file contents. For debugging, or to prove it was done.",
                    "summaries": "Which tools ran and how it went. Paths, searches and results stay private.",
                    "none": "Left out. Pictures that a tool made are still shown.",
                }[shown["tools"]],
            ),
        ]
    if agents:
        out.append(
            {
                "kind": "switch",
                "name": "agents",
                "label": "Its sub-agent" if agents == 1 else f"Its {agents} sub-agents",
                "value": shown["agents"],
                "hint": "Each one's whole chat, to open from where it was started. Your choices above count for them too.",
                "save": save("agents"),
            }
        )
    hides = not whole or shown["thinking"] != "full" or shown["tools"] != "full"
    return out + [
        {
            "kind": "switch",
            "name": "notes",
            "label": "Notes of compactions",
            "value": shown["notes"],
            "hint": "What the model kept of older messages"
            + (". They can repeat what you hide above." if hides and shown["notes"] else " when the chat got long."),
            "save": save("notes"),
        },
        {
            "kind": "switch",
            "name": "versions",
            "label": "Previous and next versions",
            "value": shown["versions"],
            "hint": "Your retries and edits, to page through. Off shows only the ones you settled on.",
            "save": save("versions"),
        },
        {
            "kind": "switch",
            "name": "raw",
            "label": "Raw data",
            "value": shown["raw"],
            "hint": "A button at each message for its source, numbers and attached files in full. For the technical reader. What you hide above stays hidden.",
            "save": save("raw"),
        },
    ]


def sent(shown: dict[str, Any]) -> dict[str, Any]:
    """What cannot be seen in the form counts for nothing."""
    return {**shown, "thinking": "full", "tools": "full"} if shown["work"] != "each" and shown["line"] else shown


# --- links ---


class Links(Form):
    """The links to one thing, or all of the user."""

    EVERY = 5.0

    def __init__(self, place: str, kind: str = "", target: str = "", name: str = ""):
        super().__init__("Shared links" if not kind else "Share", place)
        self.kind, self.target_, self.name_ = kind, target, name
        self.links: list[dict[str, Any]] | None = None
        self.proxy: str | None = None

    async def fetch(self) -> None:
        got = await self.get("/links" + (f"?kind={self.kind}&target={self.target_}" if self.kind else ""))
        self.links, self.proxy = got["links"], got["proxy"]

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        if self.links is None:
            return []
        out: list[dict[str, Any]] = []
        if self.kind:
            out += [
                {"kind": "facts", "facts": {"To": self.name_}},
                {
                    "kind": "button",
                    "id": "new",
                    "label": "Make a new link…",
                    "key": "a",
                    "main": not self.links,
                    "run": lambda: app.go(NewLink(self.place, self.kind, self.target_, self.proxy, self)),
                },
            ]
            if self.kind == "chat":
                out += [
                    {
                        "kind": "button",
                        "id": "file",
                        "label": "Export it as a file…",
                        "key": "e",
                        "hint": "HTML, PDF, JSON or Markdown",
                        "run": lambda: app.go(Export(self.place, self.target_, self.name_)),
                    },
                    {
                        "kind": "button",
                        "id": "people",
                        "label": "People here…",
                        "key": "p",
                        "hint": "Others with an account on this CalHarness",
                        "run": lambda: app.open_people("chat", self.target_, self.name_),
                    },
                ]
        for link in self.links:
            facts = [
                ACCESS[link["access"]]
                + (", with a password" if link["locked"] else "")
                + (", encrypted" if link.get("sealed") else "")
            ]
            if link["kind"] == "chat":
                facts += [
                    f"{counted(link['messages'], 'message')} as of {time.strftime('%d %b', time.localtime(link['updated_at'] / 1000))}"
                ]
            facts.append(
                "over" if link["over"] else f"until {moment(link['expires_at'])}" if link["expires_at"] else ""
            )
            opened = (
                f"opened {'once' if link['opened'] == 1 else str(link['opened']) + ' times'}, last {ago((link['opened_at'] or 0) / 1000)}"
                if link["opened"]
                else "not opened yet"
            )
            outside = link.get("at_proxy") or link.get("public")
            sign = (
                (app.signs["wait"], "$muted")
                if link["over"]
                else (app.signs["run"], "$accent")
                if outside
                else (app.signs["done"], "$good")
            )
            out.append(
                {
                    "kind": "link",
                    "name": link["token"],
                    "label": link["name"] or "Deleted" if not self.kind else self.address(link),
                    "sign": sign,
                    "under": [
                        *([] if self.kind else [self.address(link)]),
                        ", ".join(filter(None, facts)),
                        opened,
                        *([f"Open to the internet at {outside}"] if outside else []),
                        *([link["trouble"]] if link.get("trouble") else []),
                    ],
                    "run": lambda link=link: app.go(
                        LinkPage(self.place, link["token"], link["name"] or "Deleted", self)
                    ),
                    "menu": [Command("copy", "", "Copy the link", lambda link=link: self.copy(link), keys="C")],
                }
            )
        if not self.links:
            out.append(
                {
                    "kind": "text",
                    "text": f"There is no link to this {self.kind} yet."
                    if self.kind
                    else "You have shared nothing with a link. /share makes one to the open chat.",
                    "tone": "muted",
                }
            )
        return out

    def address(self, link: dict[str, Any]) -> str:
        return f"{self.app.client.address}/s/{link['token']}"  # type: ignore[attr-defined]

    def copy(self, link: dict[str, Any], password: bool = False) -> None:
        app: Any = self.app
        address = link.get("at_proxy") or link.get("public") or self.address(link)
        key = app.link_passwords.get(link["token"]) if password else None
        app.copy(
            f"{address}#key={quote(key, safe='')}" if key else address,
            "The link with its password is copied" if key else "The link is copied",
        )


class LinkPage(Form):
    """One link: who opened it, how long it works, and whether the internet reaches it."""

    EVERY = 5.0

    def __init__(self, place: str, token: str, name: str, back: Links):
        super().__init__(name, place)
        self.token, self.back = token, back
        self.visits: dict[str, Any] = {}

    async def fetch(self) -> None:
        await self.back.fetch()
        if not self.link_:
            return self.app.leave(self)  # type: ignore[attr-defined]
        self.visits = await self.get(f"/links/{self.token}/visits")
        return None

    @property
    def link_(self) -> dict[str, Any] | None:
        return next((x for x in self.back.links or [] if x["token"] == self.token), None)

    def patch(self, body: dict[str, Any], said: str = "") -> None:
        self.act("PATCH", f"/links/{self.token}", body, said)

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        if not (link := self.link_):
            return []
        password = app.link_passwords.get(self.token)
        outside = link.get("at_proxy") or link.get("public")
        path = f"/links/{self.token}"
        out: list[dict[str, Any]] = [
            {"kind": "text", "text": self.back.address(link)},
            {
                "kind": "facts",
                "facts": {
                    "For": ACCESS[link["access"]],
                    "Password": "yes" if link["locked"] else "no",
                    **({"Encrypted": "yes"} if link.get("sealed") else {}),
                    "Works": "it is over"
                    if link["over"]
                    else f"until {moment(link['expires_at'])}"
                    if link["expires_at"]
                    else "without an end",
                },
            },
        ]
        if password:
            out.append(
                {
                    "kind": "text",
                    "text": f"Password: {password}\nIt is shown until you leave CalHarness in the terminal, and kept nowhere else.",
                    "tone": "special",
                }
            )
        if outside:
            out.append({"kind": "text", "text": f"Open to the internet at {outside}", "tone": "good"})
        if link.get("trouble"):
            out.append({"kind": "text", "text": link["trouble"], "tone": "bad"})

        async def ends(value: str) -> bool:
            if value == "at":
                app.push_screen(
                    Line(
                        "It stops working",
                        datetime.fromtimestamp((link["expires_at"] or (time.time() + 86400) * 1000) / 1000).strftime(
                            "%Y-%m-%d %H:%M"
                        ),
                        check=lambda t: when(t)[1],
                    ),
                    lambda t: self.patch({"until": when(t)[0]}, "Changed") if t else None,
                )
                return True
            return await app.ask("PATCH", path, {"days": int(value) if value else None}, "Changed") is not None

        out += [
            {
                "kind": "button",
                "id": "copy",
                "label": "Copy the link",
                "key": "c",
                "main": True,
                "run": lambda: self.back.copy(link),
            }
        ]
        if password:
            out.append(
                {
                    "kind": "button",
                    "id": "both",
                    "label": "Copy the link with its password",
                    "key": "w",
                    "hint": "It opens without asking",
                    "run": lambda: self.back.copy(link, True),
                }
            )
        if link["kind"] == "chat":
            out.append(
                {
                    "kind": "button",
                    "id": "update",
                    "label": "Update it to the chat as it is now",
                    "key": "u",
                    "run": lambda: self.patch({"update": True}, "It shows the chat as it is now"),
                }
            )
        now = "at" if link["expires_at"] else ""
        out.append(
            {
                "kind": "choice",
                "name": "ends",
                "label": "It stops working",
                "value": now,
                "options": [
                    {"value": k, "label": moment(link["expires_at"]) + "…" if k == "at" and link["expires_at"] else v}
                    for k, v in ENDS.items()
                ],
                "save": ends,
            }
        )
        out.append(
            {
                "kind": "switch",
                "name": "tell",
                "label": "Tell me when it is opened",
                "value": link["tell"],
                "save": lambda v: app.ask("PATCH", path, {"tell": v}),
            }
        )
        if app.me.get("computer") and link["access"] != "login" and not link["over"]:
            if self.back.proxy:
                out.append(
                    {
                        "kind": "button",
                        "id": "proxy",
                        "label": "Close it at your proxy"
                        if link.get("at_proxy")
                        else f"Open it to the internet at {self.back.proxy.split('//')[-1]}",
                        "key": "i",
                        "run": lambda: self.act("POST", f"{path}/proxy", {"on": not link.get("at_proxy")}),
                    }
                )
            if link.get("public"):
                out += [
                    {
                        "kind": "button",
                        "id": "stop",
                        "label": "Close its address on the internet",
                        "key": "s",
                        "danger": True,
                        "warns": "Nobody can open the link from the internet any more. If you open it again later, it can get another address.",
                        "run": lambda: self.act(
                            "POST", f"{path}/public", {"on": False, "again": False}, "It is closed", wait=120
                        ),
                    },
                    {
                        "kind": "button",
                        "id": "again",
                        "label": "Get a new address",
                        "key": "n",
                        "danger": True,
                        "warns": "The tunnel is opened again with another address. The one there is now stops working, also for other links that are open to the internet.",
                        "run": lambda: self.publish(True),
                    },
                ]
            else:
                who = (
                    "Whoever has the address and the password can read it from anywhere."
                    if link["locked"]
                    else "Whoever has the address can read it from anywhere, without a password."
                )
                out.append(
                    {
                        "kind": "button",
                        "id": "public",
                        "label": "Open it to the internet for a while",
                        "key": "o",
                        "danger": True,
                        "warns": f"{who} Only this link can be reached, not CalHarness itself. It goes through Cloudflare, with an address that ends when you stop it or CalHarness closes. The first time, Cloudflare's program for it is downloaded (about 60 MB).",
                        "run": lambda: self.publish(False),
                    }
                )
        out.append(
            {
                "kind": "button",
                "id": "back",
                "label": "Take the link back",
                "key": "x",
                "danger": True,
                "warns": "It stops working at once, for everyone who has it."
                + (" So does its address on the internet." if outside else ""),
                "run": lambda: self.act("DELETE", path, said="The link is taken back", then=lambda: app.leave(self)),
            }
        )
        visits = self.visits.get("visits") or []
        out.append({"kind": "heading", "text": f"Who opened it  {link['opened']}"})
        kinds = {
            "open": "opened it",
            "wrong": "gave a wrong password",
            "download": "loaded the file",
            "over": "came too late",
            "preview": "is a program that shows a preview",
        }
        for v in visits[:100]:
            out.append(
                {
                    "kind": "text",
                    "text": f"{moment(v['last_at'])}  {v['user'] or 'Somebody'}  {kinds.get(v['kind'], v['kind'])}{' ' + str(v['count']) + ' times' if v['count'] > 1 else ''}  {v['browser'] or ''}{'  from the internet' if v['outside'] else ''}",
                    "tone": "muted",
                }
            )
        if not visits:
            out.append({"kind": "text", "text": "Nobody in the last 30 days.", "tone": "muted"})
        return out

    def publish(self, again: bool) -> None:
        self.app.tell("Opening a way in through Cloudflare. The first time takes a minute…")  # type: ignore[attr-defined]
        self.act(
            "POST", f"/links/{self.token}/public", {"on": True, "again": again}, "It is open to the internet", wait=300
        )


class NewLink(Form):
    """What a new link is to be like."""

    EVERY = 1e9

    def __init__(self, place: str, kind: str, target: str, proxy: str | None, back: Links):
        super().__init__("New link", place)
        self.kind, self.target_, self.proxy, self.back = kind, target, proxy, back
        self.access, self.end, self.until, self.locked, self.sealed, self.password, self.outside, self.agents = (
            "open",
            "",
            0,
            False,
            False,
            "",
            False,
            0,
        )

    async def fetch(self) -> None:
        if self.kind == "chat":
            self.agents = len(await self.get(f"/chats/{self.target_}/agents"))

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        least = 8 if self.sealed and self.kind == "chat" else 4

        async def end(value: str) -> bool:
            if value == "at":

                def at(text: str | None) -> None:
                    if text:
                        self.end, self.until = "at", when(text)[0]
                        self.run_worker(self.draw())

                app.push_screen(
                    Line(
                        "It stops working",
                        datetime.fromtimestamp(time.time() + 86400).strftime("%Y-%m-%d %H:%M"),
                        check=lambda t: when(t)[1],
                    ),
                    at,
                )
            else:
                self.end = value
            return True

        async def lock(on: bool) -> bool:
            self.locked, self.password = on, self.password or random_password() if on else ""
            return True

        out: list[dict[str, Any]] = [
            {
                "kind": "choice",
                "name": "access",
                "label": "Who can open it",
                "value": self.access,
                "options": [{"value": k, "label": v} for k, v in ACCESS.items()],
                "hint": WHY[self.access],
                "save": local(self, "access"),
            },
            {
                "kind": "choice",
                "name": "end",
                "label": "It stops working",
                "value": self.end,
                "options": [
                    {"value": k, "label": moment(self.until) + "…" if k == "at" and self.until else v}
                    for k, v in ENDS.items()
                ],
                "save": end,
            },
        ]
        if self.proxy and self.access == "open":
            out.append(
                {
                    "kind": "switch",
                    "name": "outside",
                    "label": "Open to the internet",
                    "value": self.outside,
                    "hint": f"At {self.proxy.split('//')[-1]}, until you close it there or the link ends.",
                    "save": local(self, "outside"),
                }
            )
        out.append(
            {"kind": "switch", "name": "locked", "label": "Ask for a password", "value": self.locked, "save": lock}
        )
        if self.locked:
            out.append(
                {
                    "kind": "text",
                    "name": "password",
                    "label": "Password of the link",
                    "value": self.password,
                    "hint": f"At least {least} characters. You can copy it once the link is made, but not look it up later.",
                    "save": local(self, "password"),
                    "problem": "" if len(self.password) >= least else f"At least {least} characters.",
                }
            )
            if self.kind == "chat":
                out.append(
                    {
                        "kind": "switch",
                        "name": "sealed",
                        "label": "Encrypt the shared copy",
                        "value": self.sealed,
                        "hint": "Text and pictures are opened in the reader's browser, without sending the password. Nobody on the way can read along, Cloudflare included. If the password is forgotten, make a new link. The chat itself stays as it is on this computer.",
                        "save": local(self, "sealed"),
                    }
                )
        out.append(
            {
                "kind": "button",
                "id": "make",
                "label": "Make the link",
                "key": "a",
                "main": True,
                "off": f"The password needs at least {least} characters"
                if self.locked and len(self.password) < least
                else "",
                "hint": "It shows the chat as it is now, until you update it."
                if self.kind == "chat"
                else "It shows the file as it is at that time, also after changes.",
                "run": self.make,
            }
        )
        return out + (what_to_show(self, self.agents) if self.kind == "chat" else [])

    def make(self) -> None:
        app: Any = self.app

        async def go() -> Any:
            until = {"until": self.until} if self.end == "at" else {"days": int(self.end) if self.end else None}
            got = await app.ask(
                "POST",
                "/links",
                {
                    "kind": self.kind,
                    "target": self.target_,
                    "access": self.access,
                    "password": self.password if self.locked else None,
                    "sealed": self.locked and self.sealed and self.kind == "chat",
                    **until,
                    "options": sent(app.shared_options),
                },
                wait=120,
            )
            if not got:
                return None
            token = got["token"]
            if self.locked:
                app.link_passwords[token] = self.password
            if self.proxy and self.outside and self.access == "open":
                got = await app.ask("POST", f"/links/{token}/proxy", {"on": True}) or got
            self.back.links = got["links"]
            if link := next((x for x in got["links"] if x["token"] == token), None):
                self.back.copy(link)
            return True

        self.at_once(go, lambda: app.leave(self))


class People(Form):
    """What others with an account here can do with something."""

    EVERY = 1e9

    def __init__(self, place: str, kind: str, id: str, name: str):
        super().__init__(f"People of {one_line(name, 60)}", place)
        self.kind, self.id_ = kind, id
        self.people: list[dict[str, Any]] | None = None

    async def fetch(self) -> None:
        self.people = (await self.get(f"/shares/{self.kind}/{self.id_}"))["users"]

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        if self.people is None:
            return []

        def save(user: str) -> Any:
            async def put(level: str) -> bool:
                if got := await app.ask(
                    "PUT", f"/shares/{self.kind}/{self.id_}", {"user": user, "level": level or None}
                ):
                    self.people = got["users"]
                return bool(got)

            return put

        said = {
            "workspace": "This counts for all chats and folders in it, and for new ones.",
            "folder": "This counts for all chats in it, also in folders below, and for new ones.",
        }.get(self.kind, "Only this chat, with the chats of its agents.")
        out: list[dict[str, Any]] = [{"kind": "text", "text": said, "tone": "muted"}]
        out += [
            {
                "kind": "choice",
                "name": p["id"],
                "label": p["name"],
                "value": p["level"] or "",
                "hint": LEVELS[p["level"]][1] if p["level"] else "",
                "options": [
                    {"value": "", "label": "Not shared"},
                    *({"value": k, "label": n, "hint": h} for k, (n, h) in LEVELS.items()),
                ],
                "save": save(p["id"]),
            }
            for p in self.people
        ]
        if not self.people:
            out.append(
                {
                    "kind": "text",
                    "text": "There is nobody else yet. An administrator adds users in the admin center, in the browser.",
                    "tone": "muted",
                }
            )
        return [
            *out,
            {
                "kind": "text",
                "text": "Files, commands and tool servers of this computer are only used for someone who may use the computer, whatever is shared here.",
                "tone": "muted",
            },
        ]


# --- what goes along with a chat ---


def chats_of(file: dict[str, Any]) -> list[dict[str, Any]]:
    """The chat itself, then its sub-agents."""
    return [file, *(file.get("agents") or [])]


def shown_in(chat: dict[str, Any]) -> set[str]:
    """The messages that are on the screen when the chat is open. The others are versions beside them."""
    above, out = {m["id"]: m.get("parent_id") for m in chat["messages"]}, set()
    id = chat.get("active") or (chat["messages"][-1]["id"] if chat["messages"] else None)
    while id and id not in out:
        out.add(id)
        id = above.get(id)
    return out


def pictures_in(file: dict[str, Any]) -> list[str]:
    """The name of every picture that belongs to a message, once."""
    found: dict[str, None] = {}

    def add(url: Any) -> None:
        if isinstance(url, str) and url.startswith("/api/media/"):
            found[url.removeprefix("/api/media/")] = None

    for m in (m for c in chats_of(file) for m in c["messages"]):
        for p in m["parts"]:
            add(p.get("url") if p.get("type") == "image" else None)
            for url in p.get("images") or []:
                add(url)
        for e in m.get("extras") or []:
            for url in e.get("images") or []:
                add(url)
            for f in e.get("from") or []:
                add(f.get("url"))
    return list(found)


class Picking(Form):
    """A chat of which some things can stay behind. As PickChat.tsx."""

    EVERY = 1e9

    def __init__(self, title: str, place: str):
        super().__init__(title, place)
        self.file: dict[str, Any] | None = None
        self.sizes: dict[str, int] = {}
        self.left: set[str] = set()

    def groups(self) -> dict[str, tuple[str, str, list[str]]]:
        """Kinds of things: what they are called, what there is to say, and the names of each."""
        assert self.file
        thoughts, tools, others = [], [], []
        for c in chats_of(self.file):
            here = shown_in(c)
            for m in c["messages"]:
                others += [] if m["id"] in here else [m["id"]]
                for i, p in enumerate(m["parts"]):
                    (thoughts if p.get("type") == "reasoning" else tools if p.get("type") == "tool" else []).append(
                        f"{m['id']}/{i}"
                    )
        pictures = [n for n in pictures_in(self.file) if n in self.sizes]
        size = sum(self.sizes[n] for n in pictures)
        return {
            "other": ("Other versions", "Retries and edits beside what is shown", others),
            "thought": ("Thoughts", "", thoughts),
            "tool": ("Tool calls", "With what went in and what came out", tools),
            "picture": ("Pictures", weight(size), pictures),
            "agent": ("Sub-agents", "", [a["id"] for a in self.file.get("agents") or []]),
        }

    def turn_all(self, keys: list[str], on: bool) -> None:
        self.left = self.left - set(keys) if on else self.left | set(keys)

    def picks(self) -> list[dict[str, Any]]:
        if not self.file:
            return []
        out: list[dict[str, Any]] = [{"kind": "heading", "text": "What goes along"}]

        def all_of(keys: list[str]) -> Any:
            async def save(on: bool) -> bool:
                self.turn_all(keys, on)
                return True

            return save

        for id, (label, hint, keys) in self.groups().items():
            if keys:
                on = sum(k not in self.left for k in keys)
                out.append(
                    {
                        "kind": "switch",
                        "name": id,
                        "label": f"{label} ({len(keys)})",
                        "value": on > 0,
                        "note": f"{on} of {len(keys)}" if 0 < on < len(keys) else "",
                        "hint": hint,
                        "save": all_of(keys),
                    }
                )
        messages = list(self.file["messages"])
        stay = sum(m["id"] in self.left for m in messages)
        out.append(
            {
                "kind": "link",
                "name": "messages",
                "label": "Messages",
                "value": f"{len(messages) - stay} of {len(messages)}" if stay else f"All {len(messages)}",
                "does": "choose",
                "hint": "To leave out single ones. What follows a message that is left out joins what came before it.",
                "run": self.messages,
            }
        )
        return out

    def messages(self, at: str = "") -> None:
        """Each can go along or stay. The list comes back after each one, until Esc."""
        assert self.file
        here = shown_in(self.file)

        def turn(id: str) -> None:
            self.left ^= {id}
            self.run_worker(self.draw())
            self.messages(id)

        def words(m: dict[str, Any]) -> str:
            return one_line(
                " ".join(
                    p.get("text") or f"[{p.get('name') or p.get('type')}]"
                    for p in m["parts"]
                    if p.get("type") not in ("reasoning", "tool", "context")
                )
                or "No text",
                160,
            )

        rows = [
            Command(
                m["id"],
                "",
                f"{'You' if m['role'] == 'user' else 'Reply'}: {words(m)}",
                lambda id=m["id"]: turn(id),
                switch=True,
                on=m["id"] not in self.left,
                hint="" if m["id"] in here else "other version",
            )
            for m in self.file["messages"]
        ]
        self.app.push_screen(
            Palette(rows, title="Messages that go along", stay=at), lambda c: self.app.start(c) if c else None
        )  # type: ignore[attr-defined]

    def empty(self) -> bool:
        return not self.file or all(m["id"] in self.left for m in self.file["messages"])


class Export(Picking):
    """A chat as a file: to read, or to bring it into another CalHarness."""

    def __init__(self, place: str, chat: str, name: str):
        super().__init__("Export", place)
        self.chat, self.name_ = chat, name
        self.kind, self.agents = "zip", 0

    async def fetch(self) -> None:
        got = await self.get(f"/chats/{self.chat}/export")
        self.file, self.sizes = got["chat"], got["sizes"]
        self.agents = len(self.file.get("agents") or [])

    def parts(self) -> list[dict[str, Any]]:
        if not self.file:
            return []
        kinds = {
            "zip": ("ZIP", "Everything, to import it into a CalHarness again. The pictures are files in it."),
            "json": ("JSON", "The same as one text file, with the pictures in it."),
            "md": ("Markdown", "Only the text, to read or to go on with elsewhere."),
            "html": ("HTML", "One file with everything it needs, also the pictures, that works without CalHarness."),
            "pdf": ("PDF", "All that is shown is unfolded, and other versions are not in it. This takes a moment."),
        }
        out: list[dict[str, Any]] = [
            {
                "kind": "choice",
                "name": "kind",
                "label": "As",
                "value": self.kind,
                "options": [{"value": k, "label": n, "hint": h} for k, (n, h) in kinds.items()],
                "hint": kinds[self.kind][1],
                "save": local(self, "kind"),
            },
            {
                "kind": "button",
                "id": "save",
                "label": "Save it…",
                "key": "s",
                "main": True,
                "off": "Nothing is left of it" if self.kind in ("zip", "json") and self.empty() else "",
                "run": self.where,
            },
        ]
        return out + (
            self.picks()
            if self.kind in ("zip", "json")
            else what_to_show(self, self.agents)
            if self.kind in ("html", "pdf")
            else []
        )

    def where(self) -> None:
        name = "".join(c if c.isalnum() or c in " -_" else "" for c in self.name_).strip()[:60] or "chat"
        self.app.push_screen(
            Line(
                f"Save this chat as {self.kind.upper() if self.kind != 'md' else 'Markdown'}",
                f"{name}.{self.kind}",
                check=lambda t: f"{t} exists already. Take another name." if Path(t).expanduser().exists() else "",
            ),
            lambda said: self.app.run_worker(self.save_as(said)) if said else None,
        )

    async def save_as(self, name: str) -> None:
        app: Any = self.app
        file, path = Path(name).expanduser(), f"/chats/{self.chat}"
        how: tuple[str, str, Any] = (
            ("GET", f"{path}/export.md", None)
            if self.kind == "md"
            else ("POST", f"{path}/export", {"left": sorted(self.left), "pack": self.kind == "zip"})
            if self.kind in ("zip", "json")
            else ("POST", f"{path}/copy.{self.kind}", {"options": sent(app.shared_options)})
        )
        app.tell("Writing it…" if self.kind != "pdf" else "Printing it…")
        try:
            size = await app.client.load(*how, file)
        except Failed as error:
            return app.tell(error, bad=True)
        except OSError as error:
            return app.tell(f"It could not be saved: {error}", bad=True)
        app.tell(f"Saved as {file.resolve()}, {weight(size)}")
        return None


def read_chat(data: bytes, name: str) -> tuple[dict[str, Any], dict[str, bytes]]:
    """The chat in a file, and its pictures by name. Raises Failed when it is none. Whether it is damaged is for the server to say."""
    neither = f"{name} is neither a chat exported from CalHarness nor a conversation of LM Studio."
    pictures: dict[str, bytes] = {}
    if data[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as packed:
                main = next(
                    (i for i in packed.infolist() if i.filename == "chat.json" or i.filename.endswith("/chat.json")),
                    None,
                )
                if not main or main.file_size > TEXT_MOST:
                    raise Failed(neither)
                folder = main.filename.removesuffix("chat.json") + "media/"
                with packed.open(main) as inside:
                    data = inside.read(TEXT_MOST)
                for i in packed.infolist():
                    if i.filename.startswith(folder) and not i.is_dir() and i.file_size <= PICTURE_MOST:
                        # What it says of its size can be a lie, so no more than that is read.
                        with packed.open(i) as inside:
                            pictures[i.filename.removeprefix(folder)] = inside.read(PICTURE_MOST)
        except (zipfile.BadZipFile, NotImplementedError, RuntimeError, EOFError, OSError):
            raise Failed(f"{name} is damaged.") from None
    try:
        chat = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError):
        raise Failed(neither) from None
    if not isinstance(chat, dict) or not isinstance(chat.get("messages"), list):
        raise Failed(neither)
    if "format" not in chat:
        return chat, {}
    agents = chat.get("agents") or []

    def fine(c):
        return (
            isinstance(c, dict)
            and isinstance(c.get("messages"), list)
            and all(
                isinstance(m, dict)
                and isinstance(m.get("id"), str)
                and isinstance(m.get("parts"), list)
                and all(isinstance(p, dict) for p in m["parts"])
                for m in c["messages"]
            )
        )

    if (
        not fine(chat)
        or not isinstance(agents, list)
        or not all(fine(a) and isinstance(a.get("id"), str) for a in agents)
    ):
        raise Failed(f"{name} is damaged.")
    for n, encoded in (chat.pop("media", None) or {}).items():
        try:
            pictures[n] = base64.b64decode(encoded, validate=True)
        except (ValueError, TypeError):
            pass  # It is missing where it was, which the server says.
    return chat, pictures


class Import(Picking):
    """A chat from a file, before it becomes one here."""

    def __init__(self, place: str, chat: dict[str, Any], pictures: dict[str, bytes], source: str, missing: list[str]):
        super().__init__("Import a chat", place)
        self.file, self.pictures, self.source, self.missing = chat, pictures, source, missing
        self.sizes = {n: len(b) for n, b in pictures.items()}
        self.title_, self.old = (
            clean(str((chat.get("chat") or {}).get("title") or "")),
            clean(str((chat.get("chat") or {}).get("title") or "")),
        )
        self.post, self.anyway, self.bringing = True, False, False

    def going(self) -> list[str]:
        assert self.file
        return [n for n in pictures_in(self.file) if n in self.pictures and n not in self.left]

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        assert self.file
        size = len(json.dumps(self.file, ensure_ascii=False).encode()) + sum(self.sizes[n] for n in self.going())
        large, admin = size > IMPORT_MOST, bool(app.me.get("admin"))
        out: list[dict[str, Any]] = [
            {
                "kind": "facts",
                "facts": {"From": self.source, "Messages": len(self.file["messages"]), "Size": weight(size)},
            },
            {
                "kind": "text",
                "name": "title",
                "label": "Title",
                "value": self.title_,
                "placeholder": "The model finds one",
                "save": local(self, "title_"),
            },
            {
                "kind": "switch",
                "name": "post",
                "label": "Post process",
                "value": self.post,
                "hint": "Your model writes a recap, short summaries of the thoughts and tool calls, and a title if there is none. This runs in the background after the import.",
                "save": local(self, "post"),
            },
        ]
        if self.missing:
            out.append(
                {
                    "kind": "text",
                    "text": "Not in the file: " + ", ".join(one_line(x, 80) for x in self.missing[:10]),
                    "tone": "muted",
                }
            )
        if large:
            out.append(
                {
                    "kind": "text",
                    "text": f"This has {weight(size)}, and the limit is {weight(IMPORT_MOST)}. "
                    + (
                        "Leave some pictures out, or import it all the same."
                        if admin
                        else "Leave some pictures out, or ask an administrator to import it."
                    ),
                    "tone": "bad",
                }
            )
            out += (
                [
                    {
                        "kind": "switch",
                        "name": "anyway",
                        "label": "Import anyway",
                        "value": self.anyway,
                        "save": local(self, "anyway"),
                    }
                ]
                if admin
                else []
            )
        out.append(
            {
                "kind": "button",
                "id": "import",
                "label": "Import it",
                "key": "a",
                "main": True,
                "off": "It is being imported"
                if self.bringing
                else "Nothing is left of it"
                if self.empty()
                else "It is too large"
                if large and not self.anyway
                else "",
                "run": self.bring,
            }
        )
        return out + self.picks()

    def bring(self) -> None:
        app: Any = self.app
        self.bringing = True

        async def go() -> None:
            try:
                assert self.file
                for name in self.going():  # One by one, so that a large file never has to be in one request.
                    if (
                        await app.ask(
                            "POST",
                            "/chats/import/picture",
                            {"data": base64.b64encode(self.pictures[name]).decode()},
                            wait=120,
                        )
                        is None
                    ):
                        return
                about = {
                    **(self.file.get("chat") or {}),
                    **({} if self.title_ == self.old else {"title": self.title_, "unnamed": not self.title_.strip()}),
                }
                made = await app.ask(
                    "POST",
                    "/chats/import",
                    {**self.file, "chat": about, "left": sorted(self.left), "anyway": self.anyway},
                    wait=300,
                )
            finally:
                self.bringing = False
                if self.is_attached:
                    await self.draw()
            if made:
                if self.post:
                    await app.ask("POST", f"/chats/{made['id']}/post-process")
                app.chats = await app.client.call("GET", "/chats")
                app.go_to_chat(made["id"])
                app.tell("The chat is imported")

        app.run_worker(go())
        self.run_worker(self.draw())
