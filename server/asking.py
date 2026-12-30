"""What a tool may ask the user before it runs, with controls in the prompt.

A source of tools that wants this has two methods in place of `call`:

    async def ask(self, call: Call) -> Ask | None    # Before the call. None: nothing to ask. A ToolError ends the call.
    async def run(self, call: Call) -> ToolResult    # `call.answers` holds what the user chose, by the id of the control.

The user is then asked even when the tool is always allowed, unless `Ask.needed` is False. The model never sees the controls and cannot fill them in.
`Ask.keep` stays on the server's side of the answer: what exactly was asked about, to compare with when the call runs.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any

TEXT_LIMIT = 20_000


@dataclass(frozen=True)
class Control:
    id: str
    kind: str  # "choice" (one), "choices" (several), "text" or "switch"
    label: str = ""
    options: list[dict[str, str]] = field(default_factory=list)  # value, label and maybe hint
    other: bool = False  # The user may also write something of their own.
    default: Any = None
    required: bool = True


@dataclass(frozen=True)
class Ask:
    text: str
    controls: list[Control] = field(default_factory=list)
    kind: str = "access"  # "question": the answer is all there is, so the page shows no arguments. "change" and "command" show `diff` or `code`.
    details: list[str] = field(default_factory=list)  # Such as the folders it is about.
    keep: dict[str, Any] = field(default_factory=dict)
    images: list[str] = field(default_factory=list)  # Addresses of pictures of this chat it is about.
    code: str = ""  # The command it is about.
    diff: str = ""  # What would change.
    needed: bool = True  # False: only shown when the user is asked about this tool anyway.
    auto: bool = False  # A judge may answer it in place of the user, see judge.py. Controls then stay as they are by default, and each required one needs a default.
    always: bool = True  # Offers to allow the tool from now on.
    about: dict[str, str] | None = (
        None  # The chat it is about, by id and title. The page shows it in place of the id, also once the call has run.
    )

    def shown(self) -> dict[str, Any]:
        return {k: v for k, v in asdict(self).items() if k != "about"}  # That stands at the call itself.


@dataclass
class Call:
    tool: str
    args: dict[str, Any]
    chat_id: str = ""
    ask: dict[str, Any] | None = None  # What the user was asked, as `Ask.shown`.
    answers: dict[str, Any] = field(default_factory=dict)
    room: Callable[[], int | None] | None = None  # About how many tokens still fit in the context, if that is known.
    tell: Callable[[Any], Awaitable[None]] | None = None  # Shows data for the page while the call still runs.
    context: list[Any] = field(
        default_factory=list
    )  # The `data` of all results of this source that the model still has before it, oldest first.
    message_id: str = ""  # The reply this call is in.
    call_id: str = ""
    page: int = 0  # The most letters of one piece of a text, or 0 for what the settings say.
    data: Any = None  # What the last call of this source above this one kept, see `ToolResult.data`.
    used: tuple[str, ...] = ()  # The sources of tools whose results this reply has so far. Only for `ask`.


class BadAnswer(Exception):
    pass


def checked(ask: dict[str, Any], given: Any) -> dict[str, Any]:
    """The answers, if they fit the controls."""
    given, out = given if isinstance(given, dict) else {}, {}
    for control in ask["controls"]:
        value, name = given.get(control["id"], control["default"]), control["label"] or "the question"
        if control["kind"] == "switch":
            if not isinstance(value, bool | None):
                raise BadAnswer(f"{name} is on or off")
            value = bool(value)
        elif control["kind"] == "text":
            value = value.strip() if isinstance(value, str) else ""
            if len(value) > TEXT_LIMIT:
                raise BadAnswer(f"The answer is longer than {TEXT_LIMIT:,} characters")
        else:
            value = [value] if isinstance(value, str) else value or []
            known = {o["value"] for o in control["options"]}
            if not isinstance(value, list) or not all(
                isinstance(v, str) and len(v) <= TEXT_LIMIT and (v in known or control["other"]) for v in value
            ):
                raise BadAnswer(f"That is not one of the choices for {name}")
            value = list(dict.fromkeys(v.strip() for v in value if v.strip()))
            if control["kind"] == "choice" and len(value) > 1:
                raise BadAnswer(f"Only one choice for {name}")
        if control["required"] and value in ("", []):
            raise BadAnswer(f"There is no answer to {name}")
        out[control["id"]] = value
    return out


def limit_for(settings: dict[str, Any], server: str, tool: str) -> int:
    """How many seconds a call of this tool waits for the user. 0 is for as long as it takes."""
    return settings["answer_limits"].get(f"{server}/{tool}", settings["answer_limit"])


def lasted(seconds: int) -> str:
    return (
        f"{seconds // 60} minute{'s' * (seconds != 60)}"
        if seconds >= 60 and seconds % 60 == 0
        else f"{seconds} seconds"
    )
