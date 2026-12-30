"""Forge's components inside a visual reply: a prompt, several prompts that are made together, and a prompt to mix.

The server describes the cards of code blocks (cards.py), but it cannot read openui-lang. So these are described here, in the same words,
and everything that is changed is kept under the names that ui.js of the plugin uses. What counts in the page counts here too.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .chat import one_line
from .openui import Node

MOST = 16  # Batches of one press, as in the plugin.
SETTINGS = "Settings"


@dataclass
class About:
    """What a card needs to know beside what the model wrote."""

    state: dict[str, Any]  # What was changed, by the names of the page.
    values: dict[str, Any]  # The settings of the plugin.
    actions: list[dict[str, Any]]  # Its buttons, from plugin.json.
    made: list[dict[str, Any]] = field(default_factory=list)  # What this card started, oldest first.
    small: bool = False  # One prompt of several, whose settings are folded.

    def kept(self, title: str, name: str, usual: Any = None) -> Any:
        value = self.state.get(f"{title}: {name}")

        if isinstance(value, dict) and "componentType" in value:
            value = value.get("value")

        return usual if value is None else value


def strings(value: Any) -> list[str]:
    return [x for x in value if isinstance(x, str)] if isinstance(value, list) else []


def string(value: Any) -> str:
    return value if isinstance(value, str) else ""


# --- the prompt of a mixer -------------------------------------------------


def _plain(name: str) -> str:
    return re.sub(r"[\W_]+", "", name.lower())


def _words(name: str) -> list[str]:
    return [w for w in re.split(r"[\W_]+", name.lower()) if len(w) > 2]


def _kin(a: str, b: str) -> bool:
    """Whether two words begin alike, such as "lights" and "lighting"."""
    n = 0

    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1

    return n >= min(4, len(a), len(b)) and n >= min(len(a), len(b)) - 2


def filled(template: str, picks: dict[str, str], values: dict[str, list[str]]) -> list[tuple[str, str]]:
    """The template with what was picked, in parts: (text, the option it came from or "").

    The same as `filledParts` in ui.js. Models do not always name a place just as its option, so each option looks for its place
    by name, by its values, by words that are alike, and then in order. One that finds none goes to the end, as a choice always has to show.
    """
    place = re.compile(r"\{\{([^{}]+)\}\}|\{([^{}]+)\}")
    named = lambda m: (m[1] or m[2]).strip()  # noqa: E731
    places = list(dict.fromkeys(named(m) for m in place.finditer(template)))
    left, given = list(picks), {}

    def give(fits: Any, again: bool = False) -> None:
        for p in places:
            if p in given:
                continue

            if (name := next((n for n in picks if (again or n in left) and fits(p, n)), None)) is not None:
                given[p] = name

                if name in left:
                    left.remove(name)

    give(lambda p, n: _plain(p) == _plain(n), again=True)
    give(lambda p, n: any(_plain(x) == _plain(v) for v in p.split("|") for x in values.get(n, [])))  # {red|blue}
    give(
        lambda p, n: any(len(_plain(a)) > 2 and _plain(b).startswith(_plain(a)) for a, b in ((p, n), (n, p)))
    )  # {light} for "Lighting"
    give(lambda p, n: any(_kin(a, b) for a in _words(p) for b in _words(n)))  # {angle} for "Camera angle"
    give(lambda p, n: "|" not in p)  # {hero} for "Subject": the rest come in the same order in both.

    # What was picked is put in last, so that nothing in it is taken for a place.
    spots: list[str] = []

    def keep(name: str) -> str:
        spots.append(name)
        return f"\x01{len(spots) - 1}\x01"

    def put(m: re.Match[str]) -> str:
        name = given.get(named(m))
        # A place that nothing fills is a word, as Forge would read the braces too.
        return keep(name) if name is not None else m[0] if "|" in (m[1] or m[2]) else (m[1] or m[2])

    text = place.sub(put, template.replace("\x01", ""))

    for name in left:
        written = next((w for w in (f"[{name}]", f"<{name}>", f"${name}") if w.lower() in text.lower()), "")
        at, size = (text.lower().index(written.lower()), len(written)) if written else (-1, 0)

        # Or the template is a whole prompt, with one of the values in it already.
        if not written:
            for value in sorted(filter(None, values.get(name, [])), key=len, reverse=True):
                if there := re.search(rf"(?<![^\W_]){re.escape(value)}(?![^\W_])", text, re.I):
                    at, size = there.start(), len(there[0])
                    break

        if at >= 0:
            text = text[:at] + keep(name) + text[at + size :]
        else:
            text = re.sub(r"[\s,]+$", "", text) + ", " + keep(name)

    parts = [
        (picks[spots[int(part)]], spots[int(part)]) if n % 2 else (part, "")
        for n, part in enumerate(text.split("\x01"))
    ]
    return [p for p in parts if p[0]]


SIZE_NAME = re.compile(
    r"(?:image|picture|photo|frame|canvas|output|aspect)?\s*"
    r"(?:size|shape|format|aspect|ratio|orientation|resolution|dimensions?)(?:\s*ratio)?"
)
PIXELS = re.compile(r"\d{3,5}\s*[x×*]\s*\d{3,5}", re.I)
SHAPES = {"square", "portrait", "landscape", "vertical", "widescreen", "wide", "ultrawide", "super ultrawide"}


def size_option(template: str, values: dict[str, list[str]]) -> tuple[str | None, str]:
    """The option that is the size of the picture, such as "Shape" with "Portrait — 9:16", or None, and the template without its place.

    The same as `sizeOption` in ui.js. "Face shape" or a time such as "10:30" is none."""
    is_name = lambda n: SIZE_NAME.fullmatch(re.sub(r"[_-]", " ", n.lower()).strip())  # noqa: E731

    def means(v: str) -> bool:
        ratio = re.search(r"(?<![\d.])\d{1,2}(?:\.\d+)?\s*[:/]\s*\d", v)
        return bool(PIXELS.search(v) or ratio) or " ".join(v.lower().replace("-", " ").split()) in SHAPES

    name = next((n for n, given in values.items() if is_name(n) and given and all(map(means, given))), None)

    if name is None:
        return None, template

    others = {_plain(n) for n in values if n != name}
    said = {_plain(v) for v in values[name]}

    def without(m: re.Match[str]) -> str:
        place = (m[1] or m[2]).strip()
        mine = (
            _plain(place) == _plain(name)
            or (is_name(place) and _plain(place) not in others)
            or any(_plain(p) in said for p in place.split("|"))
        )
        return "" if mine else m[0]

    # With the comma before it, or the one after it at the beginning.
    rest = re.sub(r",?\s*(?:\{\{([^{}]+)\}\}|\{([^{}]+)\})", without, template)
    return name, re.sub(r"\A[\s,]+", "", rest)


# --- the cards --------------------------------------------------------------


def _preset(about: About, title: str, wanted: str) -> tuple[str | None, str]:
    """(the one that counts, or None where the plugin takes its usual one, and the name to show)."""
    presets = [p for p in about.values.get("presets") or [] if isinstance(p, dict) and p.get("id")]
    called = lambda text: one_line(text, 200).strip("\"'“” ").lower()  # noqa: E731
    used = next((e.get("data") or {} for e in reversed(about.made)), {}).get("Preset")

    pick = about.kept(title, "preset")
    known = {"", *(p["id"] for p in presets)}

    off = about.values.get("presets_off") or []  # Turned off in this chat: only by hand, or by its id.
    if pick not in known:
        pick = next((p["id"] for p in presets if p["id"] == wanted.strip()), None) or next(
            (
                p["id"]
                for said in (wanted, used)
                if said
                for p in presets
                if called(p.get("name")) == called(said) and (said is used or p["id"] not in off)
            ),
            None,
        )

    usual = about.values.get("default_preset")
    left = [p["id"] for p in presets if p["id"] not in off] or [p["id"] for p in presets]
    shown = pick if pick is not None else usual if usual in left else next(iter(left), "")
    return pick, shown


def _settings(about: About, title: str, wanted: str, seed: str) -> list[dict[str, Any]]:
    """The fields that every prompt has."""
    presets = [p for p in about.values.get("presets") or [] if isinstance(p, dict) and p.get("id")]
    options = [{"value": p["id"], "label": one_line(p.get("name"), 80)} for p in presets]
    number = lambda text: int(text) if str(text).isdigit() else ""  # noqa: E731
    choice = {
        "kind": "choice",
        "name": f"{title}: preset",
        "label": "Preset",
        "value": _preset(about, title, wanted)[1],
        "options": [*options, {"value": "", "label": "None"}],
    }
    return [
        *([choice] if presets else []),
        {
            "kind": "number",
            "name": f"{title}: seed",
            "label": "Seed",
            "value": number(about.kept(title, "seed", seed)),
            "min": 0,
            "max": 2**32 - 1,
            "whole": True,
            "empty": True,
            "text": True,
            "placeholder": "random",
        },
        {
            "kind": "number",
            "name": f"{title}: batches",
            "label": "Batches",
            "value": number(about.kept(title, "batches", "")),
            "usual": 1,
            "min": 1,
            "max": MOST,
            "whole": True,
            "empty": True,
            "text": True,
        },
    ]


def _buttons(about: About, off: str = "", many: str = "") -> list[dict[str, Any]]:
    """Those of the plugin that make a picture. The first is the main one, and of a small card only that one stands there."""
    out = []

    for n, a in enumerate(a for a in about.actions if not a.get("for")):
        label = f"{a['label']} {many}" if many and not n else a["label"]
        more = about.small and n > 0
        out.append({"id": a["id"], "label": label, "hint": a.get("hint", ""), "main": not n, "off": off, "more": more})

    return out


def _job(about: About, title: str, text: str, negative: str, preset: str, seed: str, more: dict[str, Any]) -> dict:
    """What the page would send with the button."""
    pick = _preset(about, title, preset)[0]
    seed, count = about.kept(title, "seed", seed), about.kept(title, "batches", "")
    return {
        "title": title,
        "source": title,
        "text": text,
        "data": {
            "negative": negative,
            **({} if pick is None else {"preset": pick}),
            **({"seed": int(seed)} if str(seed).isdigit() else {}),
            **({"count": int(count)} if str(count).isdigit() else {}),
            **more,
        },
    }


HR = re.compile(r"(.*?)[\s,+]*(?<![a-z])(?:hr|hi[ -]?res(?: fix)?)", re.I | re.S)


def _with_hr(said: str) -> tuple[str, bool]:
    """The size without "HR", which turns on the hires fix, and whether it was there. "HR" alone is the size of the preset."""
    found = HR.fullmatch(said.strip(" \"'"))
    return (found[1].strip(), True) if found else (said, False)


def _size(said: str) -> dict[str, int]:
    """A size that the model gave exactly. A shape such as "portrait" needs the lists of the page."""
    m = re.fullmatch(r"\s*(\d{2,4})\s*(?:x|×|\*|by)\s*(\d{2,4})\s*(?:px|pixels)?\s*", said, re.I)
    sides = [min(4096, max(64, round(int(n) / 8) * 8)) for n in m.groups()] if m else []
    return dict(zip(("width", "height"), sides))


def prompt_of(node: Node, about: About) -> dict[str, Any]:
    """An ImagePrompt."""
    title = string(node.get("title")) or "Image prompt"
    wrote, kept_out = string(node.get("positive")).strip(), string(node.get("negative")).strip()
    kind = node.get("type") if node.get("type") in ("append", "prepend", "set") else "append"
    text = string(about.kept(title, "prompt", wrote))
    negative, way = string(about.kept(title, "negative", kept_out)), about.kept(title, "type", kind)

    preset, seed = string(node.get("preset")), string(node.get("seed"))
    said, hires = _with_hr(string(node.get("size")))
    size = _size(said)
    edited = text != wrote or negative != kept_out or way != kind
    named = {"id": node.get("id")} if string(node.get("id")) else {}

    off = "" if text.strip() else "The prompt is empty"
    fields = [
        {"kind": "long", "name": f"{title}: negative", "label": "Kept out", "value": negative, "placeholder": "Nothing"}
        | ({"reset": True} if negative != kept_out else {}),
        *_settings(about, title, preset, seed),
    ]
    notes = []

    if said and not size or string(node.get("quality")):
        wanted = ", ".join(x for x in (said if not size else "", string(node.get("quality"))) if x)
        notes.append(
            f"The model asked for {one_line(wanted, 80)}. Here it gets the size of the preset, in the page that."
        )

    if about.kept(title, "preset") is None and any(
        p.get("name", "").lower() == preset.strip().lower() and p.get("id") in (about.values.get("presets_off") or [])
        for p in about.values.get("presets") or []
    ):
        notes.append(f"The model asked for the preset “{one_line(preset, 80)}”, which is turned off in this chat.")

    if len(strings(node.get("sets"))) > 1:
        notes.append("It has several sets, which are in the page. This makes the prompt as it stands here.")

    return {
        "panel": {
            "title": title,
            "about": ", ".join(x for x in (one_line(said, 60) if size else "", "with hires fix" if hires else "") if x),
            "body": [
                {"kind": "long", "name": f"{title}: prompt", "label": "Prompt", "value": text},
                *({"kind": "text", "text": n, "tone": "muted"} for n in notes),
                *([{"kind": "heading", "text": SETTINGS, "fold": True}] if about.small else []),
                *fields,
            ],
            "actions": [
                *_buttons(about, off),
                *(
                    {
                        "id": f"idea {n}",
                        "label": one_line(idea, 60),
                        "hint": "Asks the model for this change",
                        "more": True,
                    }
                    for n, idea in enumerate(strings(node.get("ideas")))
                ),
                {"id": "refine", "label": "Change something…", "asks": "What to change", "more": True}
                | {"hint": "Asks the model for another version in the chat"},
                {"id": "copy", "label": "Copy the prompt", "more": True},
            ],
        },
        "job": _job(
            about,
            title,
            text,
            negative,
            preset,
            seed,
            {"type": way, "edited": edited, **named, **size, **({"hires": "on"} if hires else {})},
        ),
        "ideas": strings(node.get("ideas")),
    }


def options_of(node: Node) -> dict[str, list[str]]:
    """The options of a PromptMixer and what each can be."""
    given = node.get("options")
    options = [o for o in given if isinstance(o, Node) and o.name == "PromptOption"] if isinstance(given, list) else []
    return {o.get("name"): v for o in options if string(o.get("name")) and (v := strings(o.get("values")))}


def mixer_of(node: Node, about: About) -> dict[str, Any]:
    """A PromptMixer."""
    title = string(node.get("title")) or "Mix a prompt"
    options, kept = options_of(node), about.kept(title, "picks", {})
    chosen = kept if isinstance(kept, dict) else {}
    picks = {name: chosen[name] if chosen.get(name) in values else values[0] for name, values in options.items()}

    size_name, template = size_option(string(node.get("template")), options)
    shape = picks.get(size_name, "") if size_name else ""
    exact = PIXELS.search(shape)
    text, marks = "", []

    for part, name in filled(template, {n: v for n, v in picks.items() if n != size_name}, options):
        marks += [[len(text), len(text) + len(part), f"band {name}"]] if name else []
        text += part

    negative = string(node.get("negative")).strip()
    return {
        "panel": {
            "title": title,
            "about": f"{len(options)} to choose",
            "body": [
                *(
                    {
                        "kind": "choice",
                        "name": f"{title}: picks",
                        "part": name,
                        "label": re.sub(r"[_-]", " ", name),
                        "value": picks[name],
                        "band": n,
                        "options": [{"value": v, "label": one_line(v, 200)} for v in values],
                    }
                    for n, (name, values) in enumerate(options.items())
                ),
                {"kind": "heading", "text": "Prompt"},
                {"kind": "text", "text": text, "marks": marks, "bands": {name: n for n, name in enumerate(options)}},
                *([{"kind": "text", "label": "Kept out", "text": negative, "tone": "muted"}] if negative else []),
                {"kind": "heading", "text": SETTINGS, "fold": True},
                *_settings(about, title, "", ""),
            ],
            "actions": [
                *_buttons(about, "" if text.strip() else "The prompt is empty"),
                {"id": "chance", "label": "Surprise me", "hint": "Picks something for each"},
                {"id": "copy", "label": "Copy the prompt", "more": True},
            ],
        },
        "job": _job(
            about,
            title,
            text,
            negative,
            "",
            "",
            {"type": "append", "edited": True, **({"shape": exact[0] if exact else shape} if shape else {})},
        ),
        "picks": (f"{title}: picks", picks, options),
    }


def is_fresh(made: list[dict[str, Any]]) -> bool:
    """Whether nothing came of a prompt yet: no picture, none on the way, and none that was stopped. As in ui.js."""
    return not any(e["status"] != "error" or e.get("stopped") or e.get("partial") or e.get("images") for e in made)


def together_of(nodes: list[Node], about: About, fresh: list[str]) -> dict[str, Any]:
    """What stands above several prompts: which of them are made, with which settings, and one button for all."""
    titles = list(dict.fromkeys(string(n.get("title")) or "Image prompt" for n in nodes))
    first = f"{titles[0]}: prompts left out"
    left_out = [t for t in strings(about.kept(titles[0], "prompts left out", [])) if t in titles]
    ticked = [t for t in titles if t not in left_out]
    many = f"all {len(titles)}" if not left_out else f"{len(ticked)} of {len(titles)}"
    asked = {string(n.get("title")) or "Image prompt": n for n in nodes}

    # What all of them have, and nothing where they differ.
    shared = []

    for at, one in enumerate(_settings(about, titles[0], string(nodes[0].get("preset")), string(nodes[0].get("seed")))):
        own = [
            _settings(about, t, string(n.get("preset")), string(n.get("seed")))[at]["value"] for t, n in asked.items()
        ]
        same = all(v == own[0] for v in own)
        name = one["name"].removeprefix(f"{titles[0]}: ")
        shared.append(
            {**one, "name": f"all: {name}", "value": own[0] if same else None}
            | ({} if same else {"placeholder": "Different for some"})
        )

    return {
        "panel": {
            "title": f"{len(titles)} prompts",
            "about": f"{len(ticked)} chosen" if left_out else "",
            "body": [
                *(
                    {"kind": "switch", "name": first, "part": t, "label": one_line(t, 60), "value": t in ticked}
                    for t in titles
                ),
                {"kind": "heading", "text": "For all of them"},
                *shared,
            ],
            "actions": [
                *_buttons(about, "" if ticked else "None is chosen", many),
                *([{"id": "all", "label": "Select all", "more": True}] if left_out else []),
                *(
                    [{"id": "none", "label": "Select none", "hint": "Then choose those to make", "more": True}]
                    if ticked
                    else []
                ),
                {
                    "id": "new",
                    "label": "Select new",
                    "hint": "Those without a picture, and with none on the way",
                    "more": True,
                    "off": "" if fresh else "All of them have a picture, or one on the way",
                },
                {
                    "id": "more",
                    "label": f"{len(titles)} more like these",
                    "hint": "Asks the model for them in the chat",
                    "more": True,
                },
            ],
        },
        "titles": titles,
        "ticked": ticked,
        "fresh": fresh,
        "off": first,
    }


def asks_for(card: dict[str, Any], node: Node, change: str) -> tuple[str, str]:
    """The message for another version, and what goes along with it. The same words as in the page."""
    job = card["job"]
    named = f" ({node.get('id')})" if string(node.get("id")) else ""
    since = (
        "I changed this prompt myself. Start from it as it is now"
        if job["data"]["edited"]
        else "Start from this version of the prompt, which can be older than the last one"
    )
    without = f"\n\nKept out of the image:\n{job['data']['negative']}" if job["data"]["negative"] else ""
    return f"Change the image prompt “{job['title']}”{named}: {change.strip()}.", f"{since}:\n{job['text']}{without}"
