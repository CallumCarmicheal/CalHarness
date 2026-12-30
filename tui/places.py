"""Where chats are: the mounts and folders of a workspace in the list, moving things between them, and the pages about each of them. As Sidebar.tsx, Properties.tsx and Workspaces.tsx of the page."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

from textual.geometry import Offset

from .acting import counted
from .chat import one_line
from .client import Failed
from .commands import Command
from .forms import Form
from .steps import Stepping
from .windows import Choose, Line, Menu, Palette

LEVELS = ["read", "interact", "full", "own"]
FLAGS = [
    ("r", "Read", "List folders, read files and search in them"),
    (
        "w",
        "Write",
        "Create and change files without asking. You are still asked about deleting, and about files such as .env",
    ),
    (
        "x",
        "Execute",
        "Run commands without asking. They can reach everything on this computer that you can, also outside this folder. You are still asked about risky ones, such as deleting",
    ),
]
FIRST = "default"  # The workspace that is always there.


def at_least(level: str | None, wanted: str) -> bool:
    return level in LEVELS and LEVELS.index(level) >= LEVELS.index(wanted)


def access_name(access: str | None) -> str:
    return ", ".join(name for flag, name, _ in FLAGS if flag in (access or "")) or "No access"


def access_field(name: str, label: str, value: str, save: Callable[[str], Any], **more: Any) -> dict[str, Any]:
    return {
        "kind": "choices",
        "name": name,
        "label": label,
        "value": [f for f, _, _ in FLAGS if f in value],
        "options": [{"value": f, "label": n, "hint": h} for f, n, h in FLAGS],
        "none": "No access",
        "save": lambda v: save("".join(f for f, _, _ in FLAGS if f in v)),
        **more,
    }


def folders_in(
    place: dict[str, Any], mount: str | None, parent: str | None, but: str = "", deep: int = 0
) -> Iterator[dict[str, Any]]:
    """The folders there and all below them, without `but` and what is in it."""
    for f in sorted(
        (f for f in place["folders"] if f["mount_id"] == mount and f["parent_id"] == parent and f["id"] != but),
        key=lambda f: f["name"].lower(),
    ):
        yield f
        if deep < 20:
            yield from folders_in(place, mount, f["id"], but, deep + 1)


def place_name(place: dict[str, Any] | None, where: dict[str, Any]) -> str:
    """The mount and the folders something is sorted under, from the outside in."""
    if not place:
        return ""
    names, by = [], {f["id"]: f for f in place["folders"]}
    folder = by.get(where.get("folder_id") or "")
    mount = folder["mount_id"] if folder else where.get("mount_id")
    while folder and len(names) < 20:
        names.insert(0, folder["name"])
        folder = by.get(folder["parent_id"] or "")
    return " / ".join([*(m["name"] for m in place["mounts"] if m["id"] == mount), *names])


def inherited(place: dict[str, Any] | None, where: dict[str, Any], key: str) -> tuple[str, str] | None:
    """What a place says about a thing, or else the nearest one above it that does, and its name."""
    if not place:
        return None
    by = {f["id"]: f for f in place["folders"]}
    folder = by.get(where.get("folder_id") or "")
    mount = next(
        (m for m in place["mounts"] if m["id"] == (folder["mount_id"] if folder else where.get("mount_id"))), None
    )
    for _ in range(20):
        if not folder:
            break
        if folder[key] is not None:
            return folder[key], folder["name"]
        folder = by.get(folder["parent_id"] or "")
    if mount and mount.get(key) is not None:
        return mount[key], mount["name"]
    return (
        (place["system_prompt"], place["name"])
        if key == "system_prompt" and place["system_prompt"] is not None
        else None
    )


def tree(place: dict[str, Any] | None, chats: list[dict[str, Any]], folded: set[str]) -> list[tuple[str, Any, int]]:
    """The rows of the list: ("head", a name, 0), ("place", a mount or a folder with its number of chats, deep) and ("chat", the chat, deep)."""
    here = sorted(
        (c for c in chats if place and not c.get("parent_id") and c["workspace_id"] == place["id"]),
        key=lambda c: -c["updated_at"],
    )
    out: list[tuple[str, Any, int]] = []
    if pinned := [c for c in here if c["pinned"]]:
        out += [("head", "Pinned", 0), *(("chat", c, 0) for c in pinned)]
    if not place:
        return out
    here, folders = [c for c in here if not c["pinned"]], {f["id"] for f in place["folders"]}
    inside: dict[str, list[dict[str, Any]]] = {}
    for c in here:
        inside.setdefault(c["folder_id"] if c["folder_id"] in folders else c["mount_id"] or "", []).append(c)
    parents = {f["id"]: f["parent_id"] or f["mount_id"] for f in place["folders"]}

    def count(id: str) -> int:
        return len(inside.get(id, [])) + sum(count(f) for f, p in parents.items() if p == id)

    def put(what: dict[str, Any], mount: str | None, parent: str | None, deep: int) -> None:
        out.append(("place", {**what, "count": count(what["id"]), "open": what["id"] not in folded}, deep))
        if what["id"] not in folded and deep < 20:
            for f in sorted(
                (f for f in place["folders"] if f["mount_id"] == mount and f["parent_id"] == parent),
                key=lambda f: f["name"].lower(),
            ):
                put(f, mount, f["id"], deep + 1)
            out.extend(("chat", c, deep + 1) for c in inside.get(what["id"], []))

    for m in place["mounts"]:
        put(m, m["id"], None, 0)
    for f in sorted(
        (f for f in place["folders"] if not f["mount_id"] and not f["parent_id"]), key=lambda f: f["name"].lower()
    ):
        put(f, None, f["id"], 0)
    known = {m["id"] for m in place["mounts"]} | folders | {""}
    if loose := [c for id, some in inside.items() if id == "" or id not in known for c in some]:
        out += [("head", "Chats", 0), *(("chat", c, 0) for c in loose)]
    return out


def memory_switches(
    it: dict[str, Any], kind: str, no: str, save: Callable[[str], Callable[[Any], Any]]
) -> list[dict[str, Any]]:
    """Whether a mount, a folder or a chat gets the memories above it, and may add to them. As MemorySwitches in Properties.tsx."""
    all_ = "This chat" if kind == "chat" else f"This {kind} and everything in it"
    inherit, contribute = it.get("memory_inherit", True), it.get("memory_contribute", True)
    return [
        {
            "kind": "switch",
            "name": "memory_inherit",
            "label": "Inherit memories",
            "value": inherit,
            "off": no,
            "save": save("memory_inherit"),
            "hint": f"{all_} also gets what is remembered above it, up to the workspace."
            if inherit
            else f"{all_} keeps to itself: it knows nothing of what is remembered above it.",
        },
        {
            "kind": "switch",
            "name": "memory_contribute",
            "label": "Contribute memories",
            "value": inherit and contribute,
            "off": no or ("" if inherit else "Nothing is saved above it while it does not inherit."),
            "save": save("memory_contribute"),
            "hint": "The model may also save, change and forget what is remembered above it."
            if inherit and contribute
            else "The model reads what is remembered above it, and saves only here.",
        },
    ]


class PlacePage(Form):
    """A mount or a folder, with what counts for the chats in it."""

    def __init__(self, workspace: str, id: str, title: str):
        super().__init__(title, workspace)
        self.id_ = id

    @property
    def what(self) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
        w = next((w for w in self.app.workspaces if w["id"] == self.place), None)  # type: ignore[attr-defined]
        return (
            w,
            next((m for m in (w or {}).get("mounts", []) if m["id"] == self.id_), None),
            next((f for f in (w or {}).get("folders", []) if f["id"] == self.id_), None),
        )

    async def fetch(self) -> None:
        self.app.workspaces = (await self.get("/workspaces"))["workspaces"]  # type: ignore[attr-defined]
        _, mount, folder = self.what
        if not mount and not folder:
            return self.app.leave(self)  # type: ignore[attr-defined]
        if self.title != (mount or folder or {})["name"]:
            self.title = (mount or folder or {})["name"]
            self.app.say_path()  # type: ignore[attr-defined]
        return None

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        w, mount, folder = self.what
        it = mount or folder
        if not w or not it:
            return []
        path = f"/{'mounts' if mount else 'folders'}/{self.id_}"
        mine, may = w["level"] == "own" and bool(app.me.get("computer")), at_least(it.get("level", w["level"]), "full")
        no = "" if may and (folder or mine) else "This belongs to somebody else."

        def save(key):
            return lambda v: app.placed("PATCH", path, {key: v})

        above = {"mount_id": folder["mount_id"], "folder_id": folder["parent_id"]} if folder else {}
        home = next((m for m in w["mounts"] if folder and m["id"] == folder["mount_id"]), None)
        chats = [r for r in tree(w, app.chats, set()) if r[0] == "place" and r[1]["id"] == self.id_]
        out: list[dict[str, Any]] = [
            {
                "kind": "facts",
                "facts": {
                    "In": " / ".join(filter(None, [w["name"], place_name(w, above)])),
                    "Holds": counted(chats[0][1]["count"] if chats else 0, "chat"),
                    **({"On this computer": mount["path"]} if mount else {}),
                },
            },
            {
                "kind": "text",
                "name": "name",
                "label": "Name",
                "value": it["name"],
                "limit": 100,
                "off": no,
                "save": save("name"),
            },
        ]
        if mine and (mount or home):
            up = inherited(w, above, "access") if folder else None
            if folder and folder["access"] is None:
                out.append(
                    access_field(
                        "access",
                        "New chats here may",
                        up[0] if up else "",
                        save("access"),
                        note=f"As {up[1] if up else home['name']}. A change makes it its own.",
                        hint="Chats that are here already keep what they have.",
                    )
                )  # type: ignore[index]
            else:
                out.append(
                    access_field(
                        "access",
                        "New chats here may",
                        it["access"],
                        save("access"),
                        hint="Chats that are here already keep what they have. Each chat's own access is in its settings.",
                        **(
                            {
                                "changed": True,
                                "note": f"Without it: {access_name(up[0] if up else '')}, as {up[1] if up else home['name']}",
                                "reset": lambda: app.placed("PATCH", path, {"access": None}),
                            }
                            if folder
                            else {}
                        ),
                    )
                )  # type: ignore[index]
        elif mine and folder:
            out.append(
                {
                    "kind": "text",
                    "text": "This folder is in no mount, so its chats ask when they need a folder of this computer.",
                    "tone": "muted",
                }
            )
        if folder or mine:
            up = inherited(w, above, "system_prompt") or (
                (w["system_prompt"], w["name"])
                if w["system_prompt"] is not None
                else (app.settings.get("system_prompt") or "", "the general settings")
            )
            own = it["system_prompt"] is not None
            out.append(
                {
                    "kind": "long",
                    "name": "system_prompt",
                    "label": "System prompt",
                    "value": it["system_prompt"] if own else up[0],
                    "off": no,
                    "save": save("system_prompt"),
                    "changed": own,
                    "placeholder": "Empty",
                    "hint": "What the model is told at the start of the chats here. A chat with its own keeps it.",
                    "note": f"In place of the one of {up[1]}."
                    if own
                    else f"The one of {up[1]}. A change makes it its own.",
                    **({"reset": lambda: app.placed("PATCH", path, {"system_prompt": None})} if own else {}),
                }
            )
            out += memory_switches(it, "mount" if mount else "folder", no, save)
        out += [
            {
                "kind": "button",
                "id": "new",
                "label": "New chat here",
                "key": "n",
                "main": True,
                "off": no,
                "run": lambda: app.new_in(w, it),
            },
            {
                "kind": "button",
                "id": "folder",
                "label": "New folder in it…",
                "key": "f",
                "off": no,
                "run": lambda: app.make_folder(w, it),
            },
        ]
        if folder:
            out += [
                {
                    "kind": "button",
                    "id": "move",
                    "label": "Move it…",
                    "key": "v",
                    "off": no,
                    "run": lambda: app.move_folder(w, folder),
                },
                {
                    "kind": "button",
                    "id": "people",
                    "label": "Share it…",
                    "key": "s",
                    "off": "" if at_least(folder.get("level"), "own") else "Only its owner can share it.",
                    "run": lambda: app.open_people("folder", folder["id"], folder["name"]),
                },
            ]
        elif mine:
            out += [
                {
                    "kind": "button",
                    "id": "path",
                    "label": "Copy the path",
                    "key": "c",
                    "run": lambda: app.copy(it["path"], "The path is copied"),
                },
                {
                    "kind": "button",
                    "id": "explore",
                    "label": "Open the folder",
                    "key": "o",
                    "hint": "On the computer where CalHarness runs",
                    "run": lambda: app.do("POST", f"/mounts/{self.id_}/open"),
                },
            ]
        out.append(
            {
                "kind": "button",
                "id": "remove",
                "label": "Take out of the workspace…" if mount else "Remove the folder…",
                "key": "x",
                "tone": "bad",
                "off": no,
                "run": lambda: app.remove_place(w, it),
            }
        )
        return out


class WorkspacePage(Form):
    """Everything about one workspace, but its look."""

    def __init__(self, workspace: str, title: str):
        super().__init__(title, workspace)
        self.shared: list[str] = []
        self.unfolded = {"Mounts"}

    @property
    def w(self) -> dict[str, Any] | None:
        return next((w for w in self.app.workspaces if w["id"] == self.place), None)  # type: ignore[attr-defined]

    async def fetch(self) -> None:
        app: Any = self.app
        app.workspaces = (await self.get("/workspaces"))["workspaces"]
        if not (w := self.w) or w["locked"]:
            return app.leave(self)
        if w["name"] != self.title:
            self.title = w["name"]
            app.say_path()
        reads = w["level"] == "own" and w["shared_library"]
        self.shared = (
            [
                k["path"]
                for k in (await self.get(f"/library?workspace={self.place}"))["knowledge"]
                if k["path"].lower().startswith("all workspaces/")
            ]
            if reads
            else []
        )
        return None

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        if not (w := self.w):
            return []
        path, own, computer = f"/workspaces/{w['id']}", w["level"] == "own", bool(app.me.get("computer"))
        no = "" if at_least(w["level"], "full") else "This workspace belongs to somebody else."

        def save(key):
            return lambda v: app.placed("PATCH", path, {key: v})

        out: list[dict[str, Any]] = [
            {
                "kind": "text",
                "name": "name",
                "label": "Name",
                "value": w["name"],
                "limit": 100,
                "off": no,
                "save": save("name"),
            }
        ]
        prompt = w["system_prompt"]
        out.append(
            {
                "kind": "long",
                "name": "system_prompt",
                "label": "System prompt",
                "value": prompt if prompt is not None else app.settings.get("system_prompt") or "",
                "changed": prompt is not None,
                "off": no,
                "placeholder": "Empty",
                "hint": "For all chats of this workspace, in place of the general one.",
                "note": "In place of the general one."
                if prompt is not None
                else "The general one. A change makes it its own.",
                "save": save("system_prompt"),
                **({"reset": lambda: app.placed("PATCH", path, {"system_prompt": None})} if prompt is not None else {}),
            }
        )
        usual = w["defaults"]

        def give(change: dict[str, Any]) -> Any:
            return app.placed("PATCH", path, {"defaults": {**usual, **change}})

        out += (
            [
                {
                    "kind": "link",
                    "name": c.id,
                    "label": c.title,
                    "value": c.hint,
                    "hint": "A page of this plugin",
                    "run": c.run,
                }
                for c in app.step_commands("workspace")
            ]
            if app.workspace_id == self.place
            else []
        )
        out.append(
            app.model_field(
                "model",
                "Default model",
                usual.get("model") or "",
                "As in general",
                lambda v: give({"model": v}),
                off=no,
                hint="For the chats of this workspace that set nothing themselves.",
            )
        )
        for p in app.plugins:
            for s in p["settings"] if p.get("enabled") else []:
                if not s.get("of"):
                    continue
                mine = (usual.get("plugins") or {}).get(p["id"]) or {}
                options = [
                    {"value": e["id"], "label": e.get("name") or "Without a name"}
                    for e in p["values"].get(s["of"]) or []
                    if not s.get("with") or e.get(s["with"]) is True
                ]
                if options:
                    out.append(
                        {
                            "kind": "choice",
                            "name": f"{p['id']}/{s['key']}",
                            "label": f"{p['name']}: {s['label'][:1].lower()}{s['label'][1:]}",
                            "value": mine.get(s["key"]) or "",
                            "options": [{"value": "", "label": "As in general"}, *options],
                            "off": no,
                            "save": lambda v, p=p, s=s, mine=mine: give(
                                {"plugins": {**(usual.get("plugins") or {}), p["id"]: {**mine, s["key"]: v}}}
                            ),
                        }
                    )
        if own and computer:
            out.append({"kind": "heading", "text": "Mounts"})
            out += [
                {
                    "kind": "link",
                    "name": f"mount {m['id']}",
                    "label": m["name"],
                    "value": f"{m['path']}  {access_name(m['access'])}",
                    "hint": m["path"],
                    "run": lambda m=m: app.open_place(w, m),
                }
                for m in w["mounts"]
            ]
            out.append(
                {
                    "kind": "link",
                    "name": "add mount",
                    "label": "Add a mount…",
                    "hint": "A folder of this computer that the model can work in. Only chats of this workspace can use it.",
                    "run": lambda: app.add_mount(w),
                }
            )
        if own:
            out += [
                {"kind": "heading", "text": "Library"},
                {
                    "kind": "switch",
                    "name": "shared",
                    "label": "The folder “All workspaces”",
                    "value": bool(w["shared_library"]),
                    "hint": "The folder that you have in each of your workspaces, with its Knowledge Bases. Turned off, neither you nor the model has it here.",
                    "save": save("shared_library"),
                },
            ]
            off = w.get("knowledge_off") or []
            for base in self.shared:
                rest = [p for p in off if p.lower() != base.lower()]
                out.append(
                    {
                        "kind": "switch",
                        "name": f"base {base}",
                        "label": base.split("/", 1)[1],
                        "value": len(rest) == len(off),
                        "hint": "A Knowledge Base there. Turned off, the chats of this workspace do not use it.",
                        "save": lambda v, base=base, rest=rest: app.placed(
                            "PATCH", path, {"knowledge_off": rest if v else [*rest, base]}
                        ),
                    }
                )
            out += self.password(w, path)
        out += [
            {
                "kind": "button",
                "id": "folder",
                "label": "New folder…",
                "key": "f",
                "off": no,
                "run": lambda: app.make_folder(w, None),
            },
            {
                "kind": "button",
                "id": "people",
                "label": "Share it…",
                "key": "s",
                "off": "" if own else "Only its owner can share it.",
                "run": lambda: app.open_people("workspace", w["id"], w["name"]),
            },
        ]
        if own and w["id"] != FIRST:
            out.append(
                {
                    "kind": "button",
                    "id": "delete",
                    "label": "Delete this workspace…",
                    "key": "x",
                    "tone": "bad",
                    "run": lambda: app.run_worker(app.delete_workspace(w)),
                }
            )
        return out

    def password(self, w: dict[str, Any], path: str) -> list[dict[str, Any]]:
        app: Any = self.app
        out: list[dict[str, Any]] = [
            {"kind": "heading", "text": "Password"},
            {
                "kind": "link",
                "name": "password",
                "label": "Change or remove the password…" if w["has_password"] else "Set a password…",
                "hint": "Asked for before this workspace opens. It is only a check: nothing is encrypted, and someone who can open the files of this computer can still read the chats.",
                "run": lambda: app.run_worker(self.new_password(w, path)),
            },
        ]
        if not w["has_password"]:
            return out

        async def put(what: str, body: dict[str, Any]) -> Any:
            return await app.placed("PUT", f"{path}/{what}", body)

        now = {"away": w["lock_away"], "left": w["lock_left"], "closed": w["lock_closed"]}
        out += [
            {
                "kind": "number",
                "name": "relock",
                "label": "Hours until it is asked again",
                "value": w["relock"],
                "min": 1,
                "max": 8760,
                "whole": True,
                "placeholder": "Off",
                "begin": 4,
                "hint": "How long the password counts after it was typed, for everyone who can open the workspace. Nothing here is no limit.",
                "save": lambda v: put("relock", {"hours": v}),
            },
            {
                "kind": "number",
                "name": "away",
                "label": "Lock after so many minutes away",
                "value": now["away"],
                "min": 5,
                "max": 1440,
                "whole": True,
                "placeholder": "Off",
                "begin": 30,
                "hint": "Once there was no key, mouse or touch in any window of CalHarness for so long. Nothing here is never.",
                "save": lambda v: put("autolock", {**now, "away": v}),
            },
            {
                "kind": "switch",
                "name": "left",
                "label": "Lock when you leave it",
                "value": now["left"],
                "hint": "When you go to another workspace, and when CalHarness is closed.",
                "save": lambda v: put("autolock", {**now, "left": v}),
            },
        ]
        return out + (
            []
            if now["left"]
            else [
                {
                    "kind": "switch",
                    "name": "closed",
                    "label": "Lock when CalHarness is closed",
                    "value": now["closed"],
                    "save": lambda v: put("autolock", {**now, "closed": v}),
                }
            ]
        )

    async def new_password(self, w: dict[str, Any], path: str) -> None:
        app: Any = self.app
        current = ""
        if w["has_password"]:
            if not (current := await app.push_screen_wait(Line("The password it has now", secret=True))):
                return
        if (
            new := await app.push_screen_wait(
                Line(
                    "The new password",
                    secret=True,
                    empty=w["has_password"],
                    placeholder="Nothing takes it away" if w["has_password"] else "",
                )
            )
        ) is None:
            return
        if (
            new
            and await app.push_screen_wait(
                Line(
                    "The new password once more",
                    secret=True,
                    check=lambda said: "" if said == new else "It is not the same.",
                )
            )
            is None
        ):
            return
        self.act(
            "PUT",
            f"{path}/password",
            {"current": current, "password": new or None},
            "The password is set" if new else "The password is taken away",
        )


class Browse(Form):
    """Goes through the folders of the computer where CalHarness runs, to pick one."""

    def __init__(self, workspace: dict[str, Any], path: str = ""):
        super().__init__("Add a mount", workspace["id"])
        self.w, self.wanted, self.access = workspace, path, "r"
        self.there: dict[str, Any] = {"path": "", "above": [], "folders": [], "more": False}

    EVERY = 1e9

    async def fetch(self) -> None:
        self.there = await self.get(f"/browse?path={quote(self.wanted, safe='')}")

    def look(self, path: str) -> None:
        self.wanted, self.at = path, None
        self.load()

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        path, known = self.there["path"], {m["path"].lower() for m in self.w["mounts"]}

        async def go(said: str) -> bool:
            self.look(said.strip().strip('"'))
            return True

        async def may(access: str) -> bool:
            self.access = access
            return True

        out: list[dict[str, Any]] = [
            {
                "kind": "text",
                "name": "path",
                "label": "Folder",
                "value": path,
                "placeholder": "Pick one below, or type a path here",
                "hint": "The folder of this computer that the model may work in.",
                "save": go,
            },
            access_field("access", "New chats here may", self.access, may),
            {
                "kind": "button",
                "id": "mount",
                "label": f"Mount {path.rstrip(chr(92) + '/').replace(chr(92), '/').split('/')[-1] or path}"
                if path
                else "Mount",
                "key": "a",
                "main": True,
                "off": "Pick a folder first" if not path else "It is mounted already" if path.lower() in known else "",
                "run": lambda: self.at_once(
                    lambda: app.placed(
                        "POST", f"/workspaces/{self.place}/mounts", {"path": path, "access": self.access}, "Mounted"
                    ),
                    lambda: app.leave(self),
                ),
            },
            {"kind": "heading", "text": path or "This computer"},
        ]
        if path:
            above = self.there["above"]
            out.append(
                {
                    "kind": "link",
                    "name": "..",
                    "label": "..",
                    "does": "go up",
                    "hint": "One folder up",
                    "run": lambda: self.look(above[-2]["path"] if len(above) > 1 else ""),
                }
            )
        out += [
            {
                "kind": "link",
                "name": f["path"],
                "label": f["name"],
                "value": "Mounted" if f["path"].lower() in known else "",
                "hint": f["path"],
                "run": lambda f=f: self.look(f["path"]),
            }
            for f in self.there["folders"]
        ]
        if self.there["more"]:
            out.append(
                {"kind": "text", "text": "Not all are shown. Type the path of the one you want.", "tone": "muted"}
            )
        return out


class Placing(Stepping):
    """The part of Terminal that knows where chats are."""

    async def placed(self: Any, method: str, path: str, body: Any = None, said: str = "") -> Any:
        """A change of workspaces, mounts or folders. What came of it shows in the list."""
        if (got := await self.ask(method, path, body, said)) is None:
            return None
        try:
            self.workspaces = (
                got["workspaces"]
                if "workspaces" in got
                else (await self.client.call("GET", "/workspaces"))["workspaces"]
            )
            self.chats = await self.client.call("GET", "/chats")
        except Failed:
            pass  # It is done, and the list asks again by itself.
        self.draw_list()
        self.say()
        return got

    def place_do(self: Any, method: str, path: str, body: Any = None, said: str = "") -> None:
        async def go() -> None:
            await self.placed(method, path, body, said)
            if self.page:
                self.page.load(quiet=True)

        self.run_worker(go())

    def new_in(self: Any, w: dict[str, Any], it: dict[str, Any]) -> None:
        """A new chat in a mount or a folder."""
        self.back_to(0)
        self.workspace_id = w["id"]
        self.open_new()
        self.new = {"mount_id": it["id"]} if "path" in it else {"mount_id": it["mount_id"], "folder_id": it["id"]}
        self.redraw.set()
        self.say()

    def make_folder(self: Any, w: dict[str, Any], it: dict[str, Any] | None) -> None:
        where = (
            {}
            if it is None
            else {"mount_id": it["id"]}
            if "path" in it
            else {"mount_id": it["mount_id"], "parent_id": it["id"]}
        )
        self.push_screen(
            Line(
                f"New folder in {one_line((it or w)['name'], 60)}",
                placeholder="Its name",
                check=lambda t: "At most 100 letters." if len(t) > 100 else "",
            ),
            lambda name: (
                self.place_do("POST", f"/workspaces/{w['id']}/folders", {"name": name, **where}, "The folder is there")
                if name
                else None
            ),
        )

    def remove_place(self: Any, w: dict[str, Any], it: dict[str, Any]) -> None:
        if "path" in it:
            return self.sure(
                f"Take {one_line(it['name'], 60)} out?",
                "The chats sorted under it move to the other chats. Nothing in the folder itself changes.",
                "Take it out",
                lambda: self.place_do("DELETE", f"/mounts/{it['id']}", said="It is taken out"),
            )
        holds = next(
            (
                r[1]["count"]
                for r in tree({**w, "folders": w["folders"]}, self.chats, set())
                if r[0] == "place" and r[1]["id"] == it["id"]
            ),
            0,
        )

        def answer(said: str | None) -> None:
            if said == "keep":
                self.place_do("DELETE", f"/folders/{it['id']}", said="The folder is removed")
            elif said == "all":
                self.sure(
                    f"Delete {counted(holds, 'chat')} for good?",
                    "With all versions, also in the folders below. This cannot be undone.",
                    "Delete them",
                    lambda: self.place_do(
                        "DELETE", f"/folders/{it['id']}", {"chats": True}, "The folder and its chats are gone"
                    ),
                )

        self.push_screen(
            Choose(
                f"Remove the folder {one_line(it['name'], 60)}?",
                f"{counted(holds, 'chat')} in it." if holds else "It is empty.",
                [
                    ("no", "Leave it"),
                    ("keep", "Remove it. What is in it moves one level up" if holds else "Remove it"),
                    *([("all", f"Remove it, and delete {counted(holds, 'chat')}")] if holds else []),
                ],
            ),
            answer,
        )
        return None

    def places(
        self: Any, here: dict[str, Any], run: Callable[[dict[str, Any]], Any], folder: str = ""
    ) -> list[Command]:
        """Every place something can go to."""
        out: list[Command] = []
        for w in self.workspaces:
            if w["locked"] or not at_least(w["level"], "full") or folder and w["id"] != here["workspace_id"]:
                continue

            def row(it: dict[str, Any], where: dict[str, Any], w: dict[str, Any] = w) -> None:
                to = {"workspace_id": w["id"], "mount_id": None, "folder_id": None, **where}
                stays = all(here.get(k) == v for k, v in to.items())
                out.append(
                    Command(
                        f"to {it['id']}",
                        one_line(w["name"], 60),
                        one_line(place_name(w, to) or it["name"], 200),
                        lambda: run(to),
                        hint=one_line(it.get("path", ""), 50),
                        off="It is here" if stays else "",
                    )
                )

            row(w, {})
            for f in folders_in(w, None, None, folder):
                row(f, {"folder_id": f["id"]})
            for m in w["mounts"]:
                row(m, {"mount_id": m["id"]})
                for f in folders_in(w, m["id"], None, folder):
                    row(f, {"mount_id": m["id"], "folder_id": f["id"]})
        return out

    def arrived(self: Any, before: str | None, after: str | None) -> str:
        """What a move means for the files of this computer."""
        mounts = {m["id"]: m for w in self.workspaces for m in w["mounts"]}
        if after in mounts and after != before:
            return f"Moved to {mounts[after]['name']}. What it may do there: {access_name(mounts[after]['access'])}"
        return (
            f"Moved out of {mounts[before]['name']}. It has no access there any more."
            if before in mounts and not after
            else "Moved"
        )

    def move_chat(self: Any, chat: dict[str, Any] | None = None) -> None:
        c = chat or next((c for c in self.chats if c["id"] == self.chat_id), None)
        if not c:
            return None
        if c.get("parent_id"):
            return self.tell("It moves with the chat it works for.")

        def go(to: dict[str, Any]) -> None:
            async def move() -> None:
                if await self.placed("PATCH", f"/chats/{c['id']}", to) is not None:
                    if c["id"] == self.chat_id and to["workspace_id"] != self.workspace_id:
                        self.workspace_id = to["workspace_id"]
                        self.draw_list()
                        self.say()
                    self.tell(self.arrived(c["mount_id"], to["mount_id"]))

            self.run_worker(move())

        self.push_screen(
            Palette(self.places(c, go), title=f"Move “{one_line(c['title'], 60)}”"),
            lambda p: self.start(p) if p else None,
        )
        return None

    def move_folder(self: Any, w: dict[str, Any], f: dict[str, Any]) -> None:
        here = {"workspace_id": w["id"], "mount_id": f["mount_id"], "folder_id": f["parent_id"]}

        def go(to: dict[str, Any]) -> None:
            self.place_do(
                "PATCH",
                f"/folders/{f['id']}",
                {"mount_id": to["mount_id"], "parent_id": to["folder_id"]},
                self.arrived(f["mount_id"], to["mount_id"]),
            )

        self.push_screen(
            Palette(self.places(here, go, f["id"]), title=f"Move “{one_line(f['name'], 60)}”"),
            lambda p: self.start(p) if p else None,
        )

    def open_place(self: Any, w: dict[str, Any], it: dict[str, Any]) -> None:
        self.go(PlacePage(w["id"], it["id"], it["name"]))

    def add_mount(self: Any, w: dict[str, Any]) -> None:
        self.go(Browse(w, str(Path(w["mounts"][-1]["path"]).parent) if w["mounts"] else ""))

    def open_workspace(self: Any) -> None:
        if (w := self.workspace) and not w["locked"]:
            self.go_only(WorkspacePage(w["id"], w["name"]))
        else:
            self.tell("There is no open workspace.")

    async def new_workspace(self: Any, name: str) -> None:
        if made := await self.placed("POST", "/workspaces", {"name": name.strip()}):
            if place := next((w for w in self.workspaces if w["id"] == made.get("id")), None):
                self.enter(place)
                self.tell(f"This is {place['name']}")

    async def delete_workspace(self: Any, w: dict[str, Any]) -> None:
        """What becomes of its chats and files, and once more what goes for good."""
        if (holds := await self.ask("GET", f"/workspaces/{w['id']}/holds")) is None:
            return
        others = [o for o in self.workspaces if o["id"] != w["id"] and o["level"] == "own" and not o["locked"]]
        chats, files, to = "delete", "delete", others[0]["id"] if others else ""
        if holds["chats"]:
            answer = await self.push_screen_wait(
                Choose(
                    f"Delete {one_line(w['name'], 60)}?",
                    f"What about its {counted(holds['chats'], 'chat')}?",
                    [
                        ("no", "Leave the workspace as it is"),
                        *([("move", "Move them to another workspace")] if others else []),
                        ("delete", "Delete them"),
                    ],
                )
            )
            if answer in (None, "no"):
                return
            chats = answer
        if holds["files"] + holds["knowledge"]:
            answer = await self.push_screen_wait(
                Choose(
                    f"Delete {one_line(w['name'], 60)}?",
                    f"What about the {counted(holds['files'], 'file')} of its Library?",
                    [
                        ("no", "Leave the workspace as it is"),
                        ("shared", "Move them to “All workspaces”"),
                        *([("move", "Move them to another workspace")] if others else []),
                        ("delete", "Delete them"),
                    ],
                )
            )
            if answer in (None, "no"):
                return
            files = answer
        if "move" in (chats, files) and len(others) > 1:
            if not (
                picked := await self.push_screen_wait(
                    Palette(
                        [Command(o["id"], "", one_line(o["name"], 100)) for o in others], title="To which workspace?"
                    )
                )
            ):
                return
            to = picked.id
        links = (holds["chat_links"] if chats == "delete" else 0) + (holds["file_links"] if files == "delete" else 0)
        gone = [
            counted(n, one)
            for n, one, goes in (
                (holds["chats"], "chat", chats == "delete"),
                (holds["files"], "file", files == "delete"),
                (holds["knowledge"], "Knowledge Base", files == "delete"),
                (links, "shared link", True),
            )
            if n and goes
        ]
        text = (
            f"{', '.join(gone)}: deleted with it. " if gone else "It has nothing that would be lost. "
        ) + "This cannot be undone. Mounts are only taken out: nothing in those folders on this computer changes."
        if (
            await self.push_screen_wait(
                Choose(
                    f"Delete {one_line(w['name'], 60)} for good?",
                    text,
                    [("no", "Leave it"), ("yes", "Delete it for good")],
                )
            )
            != "yes"
        ):
            return
        if (
            await self.placed(
                "DELETE",
                f"/workspaces/{w['id']}",
                {"chats": chats, "library": files, **({"to": to} if to else {})},
                "The workspace is gone",
            )
            is not None
        ):
            self.back_to(0)
            self.workspace_id = next(
                (o["id"] for o in self.workspaces if o["id"] == to and not o["locked"]), ""
            ) or next((o["id"] for o in self.workspaces if not o["locked"]), "")
            self.open(None)

    # --- the list ---

    def place_menu(self: Any, id: str, at: Offset | None = None) -> None:
        w = self.workspace
        it = next((x for x in [*(w or {}).get("mounts", []), *(w or {}).get("folders", [])] if x["id"] == id), None)
        if not w or not it:
            return
        mount = "path" in it
        may = at_least(w["level"] if mount else it.get("level", w["level"]), "full")
        no = "" if may else "This belongs to somebody else."

        def rename(name: str | None) -> None:
            if name:
                self.place_do("PATCH", f"/{'mounts' if mount else 'folders'}/{id}", {"name": name}, "Renamed")

        self.push_screen(
            Menu(
                [
                    Command("new", "", "New chat here", lambda: self.new_in(w, it), keys="N", off=no),
                    Command("folder", "", "New folder in it…", lambda: self.make_folder(w, it), keys="F", off=no),
                    Command(
                        "rename",
                        "a",
                        "Rename…",
                        lambda: self.push_screen(Line("Its new name", it["name"]), rename),
                        keys="R",
                        off=no,
                    ),
                    *(
                        []
                        if mount
                        else [
                            Command("move", "a", "Move to…", lambda: self.move_folder(w, it), keys="V", off=no),
                            Command(
                                "share",
                                "a",
                                "Share…",
                                lambda: self.open_people("folder", id, it["name"]),
                                keys="S",
                                off="" if at_least(it.get("level"), "own") else "Only its owner can share it.",
                            ),
                        ]
                    ),
                    *(
                        [
                            Command(
                                "path",
                                "a",
                                "Copy the path",
                                lambda: self.copy(it["path"], "The path is copied"),
                                keys="C",
                            )
                        ]
                        if mount
                        else []
                    ),
                    Command("memories", "a", "Memories", lambda: self.open_memories(w["id"], it["id"]), keys="E"),
                    Command("more", "a", "Properties", lambda: self.show_place(w, it), keys="P"),
                    Command(
                        "remove",
                        "b",
                        "Take out of the workspace…" if mount else "Remove the folder…",
                        lambda: self.remove_place(w, it),
                        keys="X",
                        off=no,
                    ),
                ],
                at,
                it["name"],
            ),
            self.from_menu,
        )

    def show_place(self: Any, w: dict[str, Any], it: dict[str, Any]) -> None:
        self.back_to(0)
        self.open_place(w, it)

    def chat_menu(self: Any, at: Offset | None = None) -> None:
        if (id := self.chosen_in_list()).startswith("place:"):
            return self.place_menu(id.removeprefix("place:"), at)
        super().chat_menu(at)
        return None

    def model_field(
        self: Any, name: str, label: str, value: str, empty: str, save: Callable[[Any], Any], **more: Any
    ) -> dict[str, Any]:
        """A choice of the models there are. One that is not there any more still shows."""
        options = [
            {"value": "", "label": empty},
            *({"value": m["id"], "label": m["name"], "hint": "Loaded" if m.get("loaded") else ""} for m in self.models),
        ]
        if value and not any(o["value"] == value for o in options):
            options.append({"value": value, "label": self.name_of(value), "hint": "Not there now"})
        return {
            "kind": "choice",
            "name": name,
            "label": label,
            "value": value or "",
            "options": options,
            "save": save,
            **more,
        }


def owned(agents: list[dict[str, Any]]) -> list[tuple[dict[str, Any], bool]]:
    """What an agent asked stands right after that agent, and whether each is such a question. As in ChatLinks.tsx."""
    known = {a["id"]: a for a in agents}
    top = lambda a: a["under"] if a.get("under") in known else a["id"]  # noqa: E731
    return [
        one
        for id in dict.fromkeys(map(top, agents))
        for one in [(known[id], False), *((a, True) for a in agents if a["id"] != id and top(a) == id)]
    ]
