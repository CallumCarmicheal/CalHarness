"""Pages of plugins, such as Forge's saved sets: what belongs to no single message. Each step below one is a page of its own in the path, so Esc and a click on a name go back.

The plugin says what stands there (server/pages.py). It is drawn and pressed as a card is, see cards.py, and has rows besides.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from .cards import Carding, OfPlugin
from .chat import one_line
from .client import Failed
from .commands import Command
from .pictures import Shown
from .windows import Palette


class Step(OfPlugin):
    """A page of a plugin, or a step below it."""

    LABELS = 40

    def __init__(self, place: str, chat: str | None, plugin: str, page: str, title: str, path: tuple[str, ...] = ()):
        super().__init__(title, place)
        self.chat, self.plugin, self.id_, self.path = chat, plugin, page, path
        self.kind = f"{plugin}/{page}"  # So that the same key goes back, see `go_only`.

    @property
    def path_(self) -> str:
        return f"/{f'chats/{self.chat}' if self.chat else f'workspaces/{self.place}'}/pages/{self.plugin}/{self.id_}"

    def along(self) -> dict[str, Any]:
        return {"path": list(self.path)}

    def below(self) -> str:
        return self.app.chat.path[-1]["id"]  # type: ignore[attr-defined]

    async def fetch(self) -> None:
        app: Any = self.app
        try:
            got = await self.get(self.path_ + "?" + "&".join(f"path={quote(s, safe='')}" for s in self.path))
        except Failed as error:
            if error.code != 404:
                raise
            app.tell("This is not there any more.")
            return app.leave(self)
        self.keep(got["page"])
        return None

    def keep(self, panel: dict[str, Any]) -> None:
        self.panel = panel
        title = panel["path"][-1] if panel.get("path") else panel["title"]
        if title != self.title:
            self.title = title
            self.app.say_path()  # type: ignore[attr-defined]

    @property
    def of(self) -> str:  # type: ignore[override]
        return self.title if self.path else ""

    async def take(self, got: dict[str, Any]) -> None:
        self.keep(got["page"])
        await self.draw()

    # --- rows ---

    def body(self) -> list[dict[str, Any]]:
        out = (
            [{"kind": "text", "text": self.panel["about"], "tone": "muted"}]
            if self.panel and self.panel.get("about")
            else []
        )
        for one in super().body():
            if one["kind"] != "rows":
                out.append(one)
            elif one["rows"]:
                out += [self.line_of(r) for r in one["rows"]]
            else:
                out.append({"kind": "text", "text": one.get("empty") or "Nothing is here.", "tone": "muted"})
        return out

    def line_of(self, r: dict[str, Any]) -> dict[str, Any]:
        app: Any = self.app
        about, picture = r.get("about", ""), r.get("picture")
        menu, taken = [], set(self.letters())
        if picture and picture.get("url"):
            taken.add("l")
            menu.append(
                Command("large", one_line(r["title"], 60), "Picture, large", lambda: self.large(picture), keys="L")
            )
        for a in r["actions"]:
            letter = (
                "x"
                if a.get("danger") and "x" not in taken
                else next((c for c in a["label"].lower() if c in "bcdefghijklpqrtuvwy" and c not in taken), "")
            )
            taken |= {letter} - {""}
            menu.append(
                Command(
                    f"row {a['id']}",
                    one_line(r["title"], 60),
                    one_line(a["label"], 80),
                    lambda a=a: self.press({**a, "row": r["id"], "of": r["title"]}),
                    hint=one_line(a.get("hint", ""), 80),
                    keys=letter.upper(),
                    off=a.get("off", ""),
                )
            )
        if r.get("open"):
            run, does = (
                lambda: app.go(Step(self.place, self.chat, self.plugin, self.id_, r["title"], (*self.path, r["id"]))),
                "open",
            )
        elif picture and picture.get("url"):
            run, does = menu[0].run, "large"
        else:
            run, does = (lambda: self.menu(None)) if menu else None, "choose"
        sep = f"  {app.signs['sep'].strip()}  "
        return {
            "kind": "link",
            "name": f"row {r['id']}",
            "label": r["title"],
            "value": sep.join(f"{k} {v}" for k, v in (r.get("facts") or {}).items()),
            "under": [about] if about else [],
            "hint": about if len(about) > (self.size.width or 80) - 10 else "",
            "menu": menu,
            "run": run,
            "does": does,
            "sign": (app.signs["picture"], "$muted") if picture else None,
        }

    def large(self, p: dict[str, Any]) -> None:
        """This one, with those of the other rows beside it."""
        app: Any = self.app
        all_ = [
            r["picture"]
            for e in super().body()
            if e["kind"] == "rows"
            for r in e["rows"]
            if (r.get("picture") or {}).get("url")
        ]
        at = all_.index(p) if p in all_ else 0
        app.push_screen(
            app.viewer_of(
                [
                    Shown(x["url"], one_line(x["label"] or x["tag"], 80), one_line(x["tag"], 90))
                    for x in all_[at:] + all_[:at]
                ]
            )
        )

    # --- the buttons ---

    def pressed(self, got: dict[str, Any]) -> None:
        """The plugin says which step comes next. One that was deleted is left."""
        app: Any = self.app
        to = tuple(got["go"])
        if to == self.path or self is not app.page:
            return self.load(quiet=True)
        same = next((n for n, (a, b) in enumerate(zip(self.path, to)) if a != b), min(len(self.path), len(to)))
        if same < len(self.path):
            app.back_to(app.pages.index(self) - len(self.path) + same + 1)
        for n in range(same, len(to)):
            app.go(Step(self.place, self.chat, self.plugin, self.id_, got["page"]["path"][n], to[: n + 1]))
        return None

    def commands(self) -> list[Command]:
        row = self.chosen_row()
        out = [c for c in super().commands() if not c.id.startswith("press ")]
        return [*out[:-1], *self.buttons(row.item[1]["id"] if row and row.item[0] == "action" else ""), out[-1]]


class Stepping(Carding):
    """The part of Terminal that opens them."""

    def step_commands(self: Any, of: str, plugin: str = "", group: str = "Plugins") -> list[Command]:
        """The pages there are for the open chat or for a workspace, of all plugins or of one."""
        chat = self.chat_id if of == "chat" and self.chat.info else None
        if of == "chat" and not chat or of == "workspace" and (not self.workspace or self.workspace["locked"]):
            return []
        return [
            Command(
                f"page {p['id']} {g['id']}",
                group,
                one_line(g["label"], 80),
                lambda p=p, g=g: self.go_only(Step(self.workspace_id, chat, p["id"], g["id"], g["label"])),
                hint=one_line(p["name"], 60),
                words=f"page {p['id']}",
                slash=[f"{p['id']}:{g['id']}"],
            )
            for p in self.plugins
            if p.get("enabled") and p.get("ready") and plugin in ("", p["id"])
            for g in p.get("pages") or []
            if g["of"] == of
        ]

    def open_steps(self: Any) -> None:
        """The only page of a plugin, or a list when there are several."""
        if self.pages and isinstance(self.pages[0], Step):
            return self.back_to(0)
        found = [*self.step_commands("chat"), *self.step_commands("workspace")]
        if len(found) == 1:
            return self.start(found[0])
        if not found:
            return self.tell("No plugin that is on has a page here.")
        self.push_screen(Palette(found, title="Pages of plugins"), lambda c: self.start(c) if c else None)
        return None
