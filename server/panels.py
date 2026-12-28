"""Cards of plugins as data, for programs that cannot run the React components of a plugin, such as the terminal. What a plugin writes is in docs/PLUGINS.md, "Panels".

A plugin says what a card holds (`Panel`), and the program draws it in its own way. It sends back what was changed and which button was pressed, so no rule of a plugin is ever outside the plugin.
This file is only the shapes and their checks. cards.py finds the cards in a message and runs the plugin.
"""

from __future__ import annotations

import json
import math
from collections.abc import Awaitable, Callable
from dataclasses import MISSING, dataclass, field, fields
from typing import Any

ELEMENTS = {"text", "facts", "pictures", "tabs", "heading", "rows"}
FIELDS = {"text", "long", "number", "switch", "choice", "choices", "picture"}
TONES, MARKS = {"", "muted", "bad", "good"}, {"added", "gone", "name", "special"}
MOST_ROWS = 2_000
MOST, LONGEST, LONG = 300, 2_000, 200_000  # Parts of one card, and the letters of a line and of a long text.


class Wrong(ValueError):
    """What came from a plugin or from outside is not of the right kind. The text says what."""


@dataclass
class View:
    """What `panel` and `press` of a plugin get to know."""

    label: str  # Of the block. "" for a component.
    text: str  # What stands in it, as the model wrote it.
    state: dict[
        str, Any
    ]  # What the user changed, by the names of `useSaved`: {"Fox: seed": "42"}. Check it, it comes from outside.
    settings: dict[str, Any]  # As they count in this chat.
    pictures: list[dict[str, Any]] = field(
        default_factory=list
    )  # Of the chat, as in Wish.pictures, each also with `run`, the id of the result it belongs to, and `data`, the facts of that if this plugin made it.
    made: list[dict[str, Any]] = field(
        default_factory=list
    )  # What this card started, oldest first, also what is running (`status`). `source` is as the card gave it.
    choices: dict[str, list[str]] = field(
        default_factory=dict
    )  # The last answer of `choices`, or {}. Never waited for.
    component: str = ""
    props: dict[str, Any] = field(default_factory=dict)
    measure: Callable[[str], tuple[int, int] | None] = lambda tag: (
        None
    )  # Width and height of one of `pictures`, as it is shown.
    may_save: bool = False  # Whether `Pressed.save` would be allowed, so that no button is offered that is refused.
    row: str = ""  # For `press`: the id of the row it was pressed at, see `rows` of Element.
    said: str = ""  # For `press`: what was typed for an action with `asks`.
    ask: Callable[[str, str], Awaitable[str]] | None = (
        None  # For `press`: the model of the chat, beside the chat. The same as in `think`.
    )


@dataclass
class PageView:
    """What `page` and `press_page` of a plugin get to know. What is not said here is as in View."""

    id: str  # Of plugin.json.
    path: list[
        str
    ]  # The steps below the page, [] for the page itself. They come from outside: check that they are there.
    state: dict[str, Any]
    settings: dict[str, Any]
    pictures: list[dict[str, Any]] = field(default_factory=list)  # Of the chat, or [] for a workspace.
    choices: dict[str, list[str]] = field(default_factory=dict)
    measure: Callable[[str], tuple[int, int] | None] = lambda tag: None
    may_save: bool = False
    row: str = ""
    said: str = ""
    ask: Callable[[str, str], Awaitable[str]] | None = None  # None for a workspace, which has no model.


@dataclass
class Element:
    """Something to look at. `kind` is one of ELEMENTS and says which of the rest count."""

    kind: str
    text: str = ""
    label: str = ""
    tone: str = ""
    marks: list[tuple[int, int, str]] = field(default_factory=list)  # [start, end, one of MARKS], in code points.
    facts: dict[str, Any] = field(default_factory=dict)
    pictures: list[dict[str, str]] = field(default_factory=list)  # tag, label, url
    name: str = ""  # Of tabs: its key in the state, as with a field.
    value: Any = None
    options: list[dict[str, str]] = field(default_factory=list)  # value, label, and maybe hint, group and off
    fold: bool = False  # Of a heading: what follows is closed at first.
    rows: list[dict[str, Any]] = field(
        default_factory=list
    )  # id, title, and maybe about, facts, picture (tag, label, url), actions (`Action`s for this row) and open: choosing it goes one step further, to path + [id]. Only on a page.
    empty: str = ""  # What stands there without rows.


@dataclass
class Field:
    """Something to change. `kind` is one of FIELDS."""

    kind: str
    name: str  # Its key in the state, which the page has too.
    label: str
    value: Any = None  # What counts now.
    part: str = ""  # Where several fields are kept together under one name: which of them this is.
    usual: Any = None  # What counts while it is empty.
    hint: str = ""
    off: str = ""  # Why it cannot be changed now.
    problem: str = ""  # What is wrong with what was typed.
    placeholder: str = ""
    rows: int = 0
    limit: int = 0
    min: float | None = None
    max: float | None = None
    step: float | None = None
    whole: bool = False
    options: list[dict[str, str]] = field(default_factory=list)
    other: bool = False  # Of a choice: also something of the user's own.
    most: int = 0  # Of pictures.
    empty: bool = (
        False  # It can be emptied ("" is sent), which is not the same as going back to what the model wrote (null).
    )
    as_text: bool = False  # A number that the page keeps as text. Stays on the server.


@dataclass
class Action:
    id: str
    label: str
    hint: str = ""
    main: bool = False  # The usual one, at most one.
    more: bool = False  # Only in the menu.
    danger: bool = False
    off: str = ""  # Why it cannot be pressed.
    asks: str = ""  # Asks for a line of text first, with this as its label.


@dataclass
class Panel:
    title: str
    about: str = ""  # One line that stays when the card is folded.
    body: list[Element | Field] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    problem: str = ""  # Why it cannot be used now.


@dataclass
class Page(Panel):
    path: list[str] = field(default_factory=list)  # The names to show for `PageView.path`, one for each step.


@dataclass
class Pressed:
    """What comes of a button."""

    start: list[Any] = field(default_factory=list)  # `Start`s, as in Reply. The server starts them as the page does.
    state: dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]] = field(
        default_factory=dict
    )  # Changes to the card. None takes a key away. A function gets the state as it is by then: for a `press` that took long, and what was changed meanwhile must stay.
    write: str = ""  # Goes into the message box.
    send: tuple[str, str] | None = None  # (text, context): the client sends it as a message.
    save: dict[str, Any] = field(default_factory=dict)  # Settings of the plugin, for administrators only.
    note: str = ""  # Said to the user for a moment.
    go: list[str] | None = None  # On a page: the step to show next. None stays.


# --- what goes out ---------------------------------------------------------


def _plain(one: Any, always: tuple[str, ...]) -> dict[str, Any]:
    """Without what is as usual, so that a card stays short."""
    out = {}
    for f in fields(one):
        value, usual = getattr(one, f.name), f.default_factory() if f.default_factory is not MISSING else f.default
        if f.name in always or value != usual:
            out[f.name] = value
    out.pop("as_text", None)
    return out


def _options(options: Any, where: str) -> None:
    if not isinstance(options, list) or not all(
        isinstance(o, dict)
        and isinstance(o.get("value"), str)
        and isinstance(o.get("label"), str)
        and all(isinstance(v, str) for v in o.values())
        for o in options
    ):
        raise Wrong(f"the options of {where} need a value and a label, as text")


def _element(e: Element) -> dict[str, Any]:
    if e.kind not in ELEMENTS or e.tone not in TONES:
        raise Wrong(f"there is no element “{e.kind}” with the tone “{e.tone}”")
    if not all(
        len(m) == 3 and type(m[0]) is int and type(m[1]) is int and 0 <= m[0] < m[1] <= len(e.text) and m[2] in MARKS
        for m in e.marks
    ):
        raise Wrong("a mark is [start, end, kind], inside of the text")
    if not all(
        isinstance(p, dict) and all(isinstance(p.get(k), str) for k in ("tag", "label", "url")) for p in e.pictures
    ):
        raise Wrong("a picture needs tag, label and url")
    if e.kind == "rows":
        return {**_plain(e, ("kind",)), "rows": [_row(r) for r in e.rows]}
    if e.kind == "tabs":
        _options(e.options, "the tabs")
        if not e.name:
            raise Wrong("tabs need a name")
    return _plain(e, ("kind", *(("value",) if e.kind == "tabs" else ())))


def _row(row: Any) -> dict[str, Any]:
    if (
        not isinstance(row, dict)
        or not all(isinstance(row.get(k), str) and row[k] for k in ("id", "title"))
        or row.keys() - {"id", "title", "about", "facts", "picture", "open", "actions"}
    ):
        raise Wrong("a row needs an id and a title")
    return {**row, "actions": _actions(row.get("actions") or [])}


def _actions(actions: list[Action]) -> list[dict[str, Any]]:
    if (
        len({a.id for a in actions}) != len(actions)
        or not all(a.id and a.label for a in actions)
        or sum(a.main for a in actions) > 1
    ):
        raise Wrong("each action needs a label and an id of its own, and only one is the main one")
    return [_plain(a, ("id", "label")) for a in actions]


def _field(f: Field) -> dict[str, Any]:
    if f.kind not in FIELDS or not f.name or not f.label:
        raise Wrong(f"a field needs a name, a label and a kind that there is, not “{f.kind}”")
    if f.kind in ("choice", "choices"):
        _options(f.options, f.label)
    return _plain(f, ("kind", "name", "label", "value", *(("options",) if f.kind in ("choice", "choices") else ())))


def shaped(panel: Any) -> dict[str, Any]:
    """The card as JSON. Raises `Wrong` when the plugin gave something else."""
    if not isinstance(panel, Panel) or not isinstance(panel.title, str) or not panel.title:
        raise Wrong("panel has to return a Panel with a title")
    if len(panel.body) > MOST or len(panel.actions) > MOST:
        raise Wrong("that is too much for one card")
    seen: set[tuple[str, str]] = set()
    body = []
    for one in panel.body:
        if key := (one.name, getattr(one, "part", "")) if getattr(one, "name", "") else None:
            if key in seen:
                raise Wrong(f"there are two fields called “{one.name}”")
            seen.add(key)
        body.append(_field(one) if isinstance(one, Field) else _element(one))
    rows = [
        r["id"] for one in body if one["kind"] == "rows" for r in one["rows"]
    ]  # A field has `rows` too, as its height.
    if len(set(rows)) != len(rows) or len(rows) > MOST_ROWS:
        raise Wrong(f"each row needs an id of its own, and there are at most {MOST_ROWS}")
    out = {**_plain(panel, ("title",)), "body": body, "actions": _actions(panel.actions)}
    try:
        json.dumps(out, allow_nan=False)
    except (TypeError, ValueError):
        raise Wrong("a card can only hold texts, numbers, lists and the like") from None
    return out


# --- what comes in ---------------------------------------------------------


def fields_of(panel: Panel) -> dict[tuple[str, str], Element | Field]:
    """What can be changed in a card, by name and part."""
    return {(one.name, getattr(one, "part", "")): one for one in panel.body if one.name}


def _checked(one: Element | Field, value: Any) -> Any:
    """What was typed or picked, as it is kept."""
    kind, label = one.kind, one.label or one.name
    if off := getattr(one, "off", ""):
        raise Wrong(f"{label} cannot be changed now: {off}")
    if value == "" and getattr(one, "empty", False):
        return ""
    if kind in ("text", "long"):
        most = one.limit or (LONG if kind == "long" else LONGEST)
        if not isinstance(value, str) or len(value) > most:
            raise Wrong(f"{label} is a text of at most {most} letters")
        return value
    if kind == "number":
        if not isinstance(value, int | float) or isinstance(value, bool) or not math.isfinite(value):
            raise Wrong(f"{label} is a number")
        value = max(one.min if one.min is not None else value, min(one.max if one.max is not None else value, value))
        value = math.floor(value + 0.5) if one.whole else value
        return f"{value:g}" if one.as_text and not one.whole else str(int(value)) if one.as_text else value
    if kind == "switch":
        if not isinstance(value, bool):
            raise Wrong(f"{label} is on or off")
        return value
    if kind in ("choice", "tabs"):
        if not isinstance(value, str) or len(value) > LONGEST:
            raise Wrong(f"{label} needs one of its options")
        return _picked(one, value, label)
    if (
        not isinstance(value, list)
        or len(value) > (one.most or 100)
        or not all(isinstance(v, str) and len(v) <= LONGEST for v in value)
    ):
        raise Wrong(f"{label} is a list" + (f" of at most {one.most}" if one.most else ""))
    return [_picked(one, v, label) for v in value] if kind == "choices" else value


def _picked(one: Element | Field, value: str, label: str) -> str:
    option = next((o for o in one.options if o["value"] == value), None)
    if option and option.get("off"):
        raise Wrong(f"“{option['label']}” is not possible now: {option['off']}")
    if not option and not getattr(one, "other", False):
        raise Wrong(f"{label} has no option “{value[:80]}”")
    return value


def changes(panel: Panel, given: Any) -> dict[str, Any]:
    """What a client sent, checked against the card as it is now. Fields with a `part` come as {name: {part: value}}. None goes back to what the model wrote."""
    if not isinstance(given, dict) or not given:
        raise Wrong("state is what was changed, by the names of the fields")
    known, out = fields_of(panel), {}
    for name, value in given.items():
        if one := known.get((name, "")):
            out[name] = None if value is None else _checked(one, value)
            continue
        parts = {part: one for (n, part), one in known.items() if n == name}
        if not parts:
            raise Wrong(f"This card has no field “{str(name)[:80]}”")
        if value is None:
            out[name] = None
            continue
        if not isinstance(value, dict) or not value or value.keys() - parts.keys():
            raise Wrong(f"“{str(name)[:80]}” has the parts {', '.join(parts)}")
        out[name] = {part: None if v is None else _checked(parts[part], v) for part, v in value.items()}
    return out


# --- the state, as the page keeps it ----------------------------------------


def opened(kept: Any) -> dict[str, Any]:
    """The page keeps a value as {"value": …, "componentType": …}. Plugins never see that."""
    return (
        {k: v["value"] if isinstance(v, dict) and "value" in v else v for k, v in kept.items()}
        if isinstance(kept, dict)
        else {}
    )


def changed(kept: Any, news: dict[str, Any] | Callable[[dict[str, Any]], dict[str, Any]]) -> dict[str, Any]:
    """The same with what `Pressed.state` can be."""
    return merged(kept, news(opened(kept)) if callable(news) else news)


def merged(kept: Any, news: dict[str, Any]) -> dict[str, Any]:
    """What is kept, with some values changed. A dict changes only its parts, and None takes something away."""
    out, now = dict(kept) if isinstance(kept, dict) else {}, opened(kept)
    for name, value in news.items():
        if isinstance(value, dict):
            old = now.get(name)
            value = {k: v for k, v in {**(old if isinstance(old, dict) else {}), **value}.items() if v is not None}
        if value is None:
            out.pop(name, None)
        else:
            out[name] = {"value": value, "componentType": "Saved"}
    return out
