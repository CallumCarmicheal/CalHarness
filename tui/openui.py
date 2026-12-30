"""Reads visual replies: the language a model writes them in becomes a tree of parts. It draws nothing and runs nothing.

It follows the reader of the page (@openuidev/lang-core), so that both leave out the same parts and name the same problems.
What the page works out while it runs ($values, queries and functions) is said to be a problem here.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from .chat import clean

LONGEST, DEEPEST, MOST = 200_000, 60, 3000  # Letters, brackets inside brackets, and parts of one block.

# What each part takes. A star is what it cannot do without. tests/test_tui_openui.py compares this with the list of the page.
TABLE = """
Card(children*: [component], sources: [{url: string, title*: string, sourceName*: string}])
CardHeader(title: string, subtitle: string)
TextContent(text*: string, size: small|default|large|small-heavy|large-heavy)
MarkDownRenderer(textMarkdown*: string, variant: clear|card|sunk)
Callout(variant*: info|warning|error|success|neutral, title*: string, description*: string, visible: boolean)
TextCallout(variant: neutral|info|warning|success|danger, title: string, description: string)
Image(alt*: string, src: string)
ImageBlock(src*: string, alt: string)
ImageGallery(images*: [{src*: string, alt: string, details: string}])
CodeBlock(language*: string, codeString*: string)
Separator(orientation: horizontal|vertical, decorative: boolean)
Table(columns*: [component])
Col(label*: string, data*: any, type: string|number|action)
BarChart(labels*: [string], series*: [component], variant: grouped|stacked, xLabel: string, yLabel: string, height: number, stackGroups: {})
LineChart(labels*: [string], series*: [component], variant: linear|natural|step, xLabel: string, yLabel: string, height: number)
AreaChart(labels*: [string], series*: [component], variant: linear|natural|step, xLabel: string, yLabel: string, height: number)
RadarChart(labels*: [string], series*: [component])
HorizontalBarChart(labels*: [string], series*: [component], variant: grouped|stacked, xLabel: string, yLabel: string)
Series(category*: string, values*: [any])
PieChart(labels*: [string], values*: [number], variant: pie|donut, appearance: circular|semiCircular)
RadialChart(labels*: [string], values*: [number])
SingleStackedBarChart(labels*: [string], values*: [number])
Slice(category*: string, value*: number)
ScatterChart(datasets*: [component], xLabel: string, yLabel: string)
ScatterSeries(name*: string, points*: [component])
Point(x*: number, y*: number, z: number)
Form(name*: string, buttons*: component, fields*: [component] = [])
FormControl(label*: string, input*: component, hint: string)
Label(text*: string)
Input(name*: string, placeholder: string, type: text|email|password|number|url, rules: rules, value: string)
TextArea(name*: string, placeholder: string, rows: number, rules: rules, value: string)
Select(name*: string, items*: [component], placeholder: string, rules: rules, value: string, size: small|medium|large)
SelectItem(value*: string, label*: string)
DatePicker(name*: string, mode: single|range, rules: rules, value: any)
Slider(name*: string, variant*: continuous|discrete, min*: number, max*: number, step: number, defaultValue: [number], label: string, rules: rules, value: [number])
CheckBoxGroup(name*: string, items*: [component], rules: rules, value: {})
CheckBoxItem(label*: string, description*: string, name*: string, defaultChecked: boolean)
RadioGroup(name*: string, items*: [component], defaultValue: string, rules: rules, value: string)
RadioItem(label*: string, description*: string, value*: string)
SwitchGroup(name*: string, items*: [component], variant: clear|card|sunk, value: {})
SwitchItem(label: string, description: string, name*: string, defaultChecked: boolean)
Button(label*: string, action: any, variant: primary|secondary|tertiary, type: normal|destructive, size: extra-small|small|medium|large)
Buttons(buttons*: [component], direction: row|column)
ListBlock(items*: [component], variant: number|image, size: default|small)
ListItem(title*: string, subtitle: string, image: {src*: string, alt*: string}, actionLabel: string, action: any)
FollowUpBlock(items*: [component])
FollowUpItem(text*: string)
SectionBlock(sections*: [component], isFoldable: boolean)
SectionItem(value*: string, trigger*: string, content*: [component])
Tabs(items*: [component])
TabItem(value*: string, trigger*: string, content*: [component])
Accordion(items*: [component])
AccordionItem(value*: string, trigger*: string, content*: [component])
Steps(items*: [component])
StepsItem(title*: string, details*: string)
Carousel(children*: [[component]], variant: card|sunk)
TagBlock(tags*: [string], size: sm|md|lg)
Tag(text*: string, icon: component, size: sm|md|lg, variant: neutral|info|success|warning|danger)
EntityList(rows*: [{left*: string, right*: string, rightVariant*: text|number = "text"}] = [], size*: small|default = "default", header: {left*: string, right*: string, rightVariant*: text|number = "text"}, footer: {left*: string, right*: string, rightVariant*: text|number = "text"})
InlineHeader(heading*: string, description: string)
Icon(name*: string, category: string)
IconButton(name*: string, icon*: component, action: any, variant: primary|secondary|tertiary, size: extra-small|small|medium|large, shape: square|circle)
EditableTable(name*: string = "", columns*: [{type*: text|number|date-single|select|url, key*: string = "default", header*: string = "", width: number, options: [{value*: string, label*: string}]}] = [], data*: [{id*: string, values*: [any]}] = [])
ChipItem(value*: string, label*: string, icon: component, disabled: boolean)
Chips(name*: string, type*: single|multiple = "multiple", items*: [component] = [], rules: rules, defaultValue: any)
OptionCard(value*: string, title*: string, subtitle: string, topContent: component, disabled: boolean)
OptionCards(name*: string, type*: single|multiple = "single", items*: [component] = [], rules: rules, defaultValue: any)
Text(variant*: text|number = "text", value*: string, subtext: string, subtextVariant*: text|number|metric = "text", size*: xs|sm|md|lg = "sm")
BoldText(variant*: text|number = "text", value*: string, subtext: string, subtextVariant*: text|number|metric = "text", size*: xs|sm|md|lg = "sm")
IconText(icon*: component, iconVariant*: neutral|info|success|warning|danger|inverted|filled|soft = "neutral", iconSize*: xs|s|m|l|xl|sm|md|lg = "m", title*: string, subtitle: string, bold*: boolean = false, layout*: horizontal|vertical = "horizontal")
ImageText(src*: string, alt: string, title*: string, subtitle: string, bold*: boolean = false, layout*: horizontal|vertical = "horizontal", imageSize: number)
ImageTextLarge(src*: string, alt: string, title*: string, subtitle: string, bold*: boolean = false)
MetricIndicatorInline(value*: string, subtext: string, trend: {direction*: up|down, value*: number})
MetricIndicatorWithStrikethrough(value*: string, subtext: string, previousValue: string, trend: {direction*: up|down, value*: number})
SnippetCardItem(id: string, lhs*: component, rhs: component)
SnippetCardBlock(items*: [component], layout*: grid = "grid", responsive*: boolean = true, action: any, gap: any)
OverviewCardItem(id: string, top*: component, bottom: component)
OverviewCardBlock(items*: [component], layout*: grid|carousel = "grid", responsive*: boolean = true, action: any, gap: any)
ContextCardItem(id: string, title*: any, body: string, bgColor: gray, bgImageSrc: string, bgImageAlt: string)
ContextCardBlock(items*: [component], layout*: grid|carousel = "grid", responsive*: boolean = true, action: any, gap: any)
CompositeCardItem(id: string, header: component, body*: [component] = [], footer: {price: component, button: component})
CompositeCardBlock(items*: [component], layout*: grid|carousel = "grid", responsive*: boolean = true, action: any, gap: any)
VisualCardItem(body*: component, id: string, bgImageSrc: string, tag: component, bgImageAlt: string)
VisualCardBlock(items*: [component], layout*: grid|carousel = "grid", responsive*: boolean = true, action: any, gap: any)
Grid(cells*: [[any]], columns: any)
"""
RULES = "{required: boolean, email: boolean, url: boolean, numeric: boolean, min: number, max: number, minLength: number, maxLength: number, pattern: string}"


@dataclass(frozen=True)
class Kind:
    """What a value has to be."""

    name: str  # any, component, string, number, boolean, enum, list, object
    values: tuple[str, ...] = ()
    of: Kind | None = None
    keys: tuple[Param, ...] = ()


@dataclass(frozen=True)
class Param:
    name: str
    kind: Kind
    needed: bool = False
    usual: Any = None


def _kinds(text: str) -> dict[str, tuple[Param, ...]]:
    text = text.replace(": rules", f": {RULES}")
    words, at = re.findall(r'"[^"]*"|[\w|-]+|[][(){}:,*=]', text), 0

    def take(word: str) -> bool:
        nonlocal at
        if words[at] == word:
            at += 1
            return True
        return False

    def params(end: str) -> tuple[Param, ...]:
        nonlocal at
        out = []
        while not take(end):
            name = words[at]
            at += 1
            needed = take("*")
            take(":")
            kind, usual = of(), None
            if take("="):
                if take("["):
                    take("]")
                    usual = []
                else:
                    usual = json.loads(words[at])
                    at += 1
            out.append(Param(name, kind, needed, usual))
            take(",")
        return tuple(out)

    def of() -> Kind:
        nonlocal at
        if take("["):
            inner = of()
            take("]")
            return Kind("list", of=inner)
        if take("{"):
            return Kind("object", keys=params("}"))
        word = words[at]
        at += 1
        return (
            Kind(word)
            if word in ("any", "component", "string", "number", "boolean")
            else Kind("enum", tuple(word.split("|")))
        )

    parts = {}
    while at < len(words):
        name = words[at]
        at += 2
        parts[name] = params(")")
    return parts


PARTS = _kinds(TABLE)

# Components of plugins that can be drawn here (mixing.py), as they are in the ui.js of the plugin.
OF_PLUGINS = _kinds("""
ImagePrompt(title*: string, positive*: string, negative: string, ideas: [string], type: string, id: string, preset: string, seed: string, size: string, quality: string, sets: [string])
ImageEdit(title*: string, text*: string, pictures*: [string], preset: string, size: string, quality: string, seed: string, sets: [string])
PromptSet(prompts*: [component])
PromptMixer(title*: string, template*: string, options*: [component], negative: string)
PromptOption(name*: string, values*: [string])
""")
_SAID = {line.split("(")[0]: line for line in TABLE.split("\n") if line}


@dataclass(eq=False)
class Node:
    name: str
    props: dict[str, Any]

    def get(self, name: str) -> Any:
        return self.props.get(name)


@dataclass
class Problem:
    text: str
    code: str = ""
    part: str = ""
    path: str = ""


@dataclass
class Reply:
    root: Node | None = None
    problems: list[Problem] = field(default_factory=list)
    whole: bool = True  # Nothing is still open at its end.

    @property
    def said(self) -> list[str]:
        """What is wrong with it, each thing once."""
        said = list(dict.fromkeys(p.text for p in self.problems))
        return said if said or self.root else ["The block could be read, but nothing in it says what to show."]


class TooMuch(Exception):
    pass


class _Later:
    """What only a browser can work out."""

    def __repr__(self) -> str:
        return "LATER"


LATER, _BAD = _Later(), object()

# --- what models write, made into what the language knows -------------------------

_ICON_AT = {"IconText": 0, "IconButton": 1, "Tag": 1, "ChipItem": 2, "OptionCard": 3}
_PIECE = re.compile(r'("(?:[^"\\\n]|\\.)*")(?=(\s*[,)])?)|(\w+)?\(|[\[{]|[)\]}]|,|[^\s"()\[\]{},]+|"', re.A)


# Commands of LaTeX that begin like a line break.
_LATEX_N = "(?:u|i|e|eq|eg|ot|otin|abla|leq|geq|earrow|warrow|atural)(?![a-z])"
_MEND = re.compile(rf'\\["\\/]|\\u[0-9a-fA-F]{{4}}|\\n(?!{_LATEX_N})|\\|[\x00-\x1f]')


def _repaired(code: str) -> str:
    r"""A string with \( in it is wrong, and then every \n would stay as it is. localImages.ts of the page says more."""

    def one(m: re.Match[str]) -> str:
        body = m[1]
        if "\\" not in body:
            return m[0]
        try:
            json.loads(f'"{body}"')
            return m[0]
        except ValueError:
            pass
        others = any(re.match("[A-Za-z]", c) and c not in "nrtfbu" for c in re.findall(r"\\(.)", body, re.S))
        if others or re.search(r"\b[a-z]:\\", body, re.I | re.A):
            return m[0]
        mended = _MEND.sub(lambda c: r"\\" if c[0] == "\\" else c[0] if len(c[0]) > 1 else json.dumps(c[0])[1:-1], body)
        return f'"{mended}{m[2]}'

    return re.sub(r'"((?:[^"\\]|\\.)*)("|\\?\Z)', one, code, flags=re.S)


def _plain_strings(code: str) -> str:
    """Code between three quotes becomes a string on one line."""
    if "'''" not in code and '"""' not in code:
        return _repaired(code)
    plain = re.sub(
        r'"(?:[^"\\\n]|\\.)*"(?!")|(\'\'\'|""")(.*?)(?:\1|\Z)',
        lambda m: json.dumps(re.sub(r"\A\n|\n\Z", "", m[2]), ensure_ascii=False) if m[1] else m[0],
        code,
        flags=re.S,
    )
    return _repaired(plain)


def _plain_names(code: str) -> str:
    """`solo-bed` would be "solo minus bed". What the block defines by such a name gets one without hyphens, everywhere but in strings."""
    names = set(re.findall(r"^[ \t]*([A-Za-z_]\w*(?:-\w+)+)[ \t]*=(?!=)", code, re.M | re.A))
    if not names:
        return code
    return re.sub(
        r'"(?:[^"\\]|\\.)*(?:"|\Z)|[A-Za-z_]\w*(?:-\w+)+',
        lambda m: m[0].replace("-", "_") if m[0] in names else m[0],
        code,
        flags=re.S | re.A,
    )


def _icons(code: str) -> str:
    """The name of an icon alone becomes Icon("name")."""
    open_: list[list[int]] = []
    fresh = False

    def change(m: re.Match[str]) -> str:
        nonlocal fresh
        whole, first, fresh = m[0], fresh, False
        if m[1]:
            return (
                f"Icon({m[1]})"
                if first
                and m[2]
                and open_
                and open_[-1][0] == open_[-1][1]
                and re.fullmatch(r'"[a-zA-Z][a-zA-Z0-9-]*"', m[1])
                else whole
            )
        if whole.endswith("("):
            open_.append([_ICON_AT.get(m[3] or "", -1), 0])
            fresh = True
        elif whole in ("[", "{"):
            open_.append([-1, 0])
        elif whole in (")", "]", "}"):
            if open_:
                open_.pop()
        elif whole == "," and open_:
            open_[-1][1] += 1
            fresh = True
        return whole

    return _PIECE.sub(change, code)


def _without_comments(code: str) -> str:
    lines, inside = [], ""
    for line in code.split("\n"):
        at = 0
        while at < len(line):
            c = line[at]
            if inside:
                if c == "\\":
                    at += 1
                elif c == inside:
                    inside = ""
            elif c in "\"'":
                inside = c
            elif c == "#" or line.startswith("//", at):
                line = line[:at].rstrip()
                break
            at += 1
        lines.append(line)
    return "\n".join(lines).strip()


def _closed(code: str) -> tuple[str, bool]:
    """Closes what is still open, for a reply that is being written."""
    open_, inside, skip = [], "", False
    for c in code:
        if skip:
            skip = False
        elif inside:
            if c == "\\":
                skip = True
            elif c == inside:
                inside = ""
        elif c in "\"'":
            inside = c
        elif c in "([{":
            open_.append(c)
        elif c in ")]}" and open_ and open_[-1] == {")": "(", "]": "[", "}": "{"}[c]:
            open_.pop()
    end = ("\\" if skip else "") + inside + "".join({"(": ")", "[": "]", "{": "}"}[c] for c in reversed(open_))
    return code + end, not end


# --- words ------------------------------------------------------------------------

Token = tuple[str, Any]
_WORD = re.compile(
    r"""
    (?P<gap>[ \t\r]+|\#[^\n]*|//[^\n]*) | (?P<text>"(?:[^"\\]|\\.)*(?:"|\\?\Z)) | (?P<other>'(?:[^'\\]|\\.)*(?:'|\\?\Z))
  | (?P<number>-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]*)?) | (?P<state>\$[A-Za-z_][A-Za-z0-9_]*) | (?P<call>@[A-Za-z_][A-Za-z0-9_]*) | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<sign>==|!=|>=|<=|&&?|\|\|?|[\n()\[\]{},:=!<>.?+*/%-])
""",
    re.X | re.S,
)
_VALUE_BEFORE = {"number", "text", "name", "type", "state", "call", "value", ")", "]"}


def _number(said: str) -> int | float | None:
    try:
        n = float(said)
    except ValueError:
        return None
    return None if not math.isfinite(n) else int(n) if n.is_integer() and abs(n) < 2**53 else n


def _text(said: str) -> str:
    try:
        return str(json.loads(said if len(said) > 1 and said[-1] == '"' else f'{said}"'))
    except ValueError:
        return re.sub(r'\A"|"\Z', "", said)


def _words(code: str) -> list[Token]:
    out: list[Token] = []
    at = 0
    while at < len(code):
        m = _WORD.match(code, at)
        if not m:
            at += 1  # Nothing the language knows.
            continue
        kind, said, at = str(m.lastgroup), m[0], m.end()
        if kind == "text":
            out.append(("text", _text(said)))
        elif kind == "other":
            out.append(
                (
                    "text",
                    re.sub(
                        r"\\(.?)",
                        lambda e: {"n": "\n", "t": "\t"}.get(e[1], e[1]),
                        said[1:-1] if len(said) > 1 and said[-1] == "'" else said[1:],
                        flags=re.S,
                    ),
                )
            )
        elif kind == "number":
            if said[0] == "-" and out and out[-1][0] in _VALUE_BEFORE:
                out.append(("-", None))
                said = said[1:]
            out.append(("number", _number(said)))
        elif kind == "name":
            out.append(
                ("value", {"true": True, "false": False, "null": None}[said])
                if said in ("true", "false", "null")
                else ("type" if said[0].isupper() else "name", said)
            )
        elif kind in ("state", "call"):
            out.append((kind, said if kind == "state" else said[1:]))
        elif kind == "sign":
            out.append((said, None))
    return out


def _lines(words: list[Token]) -> dict[str, list[Token]]:
    """`name = …`, one after the other. A later one with the same name counts, in the place of the first."""
    out: dict[str, list[Token]] = {}
    at, end = 0, len(words)
    while at < end:
        if words[at][0] == "\n":
            at += 1
            continue
        kind, name = words[at]
        if kind not in ("name", "type", "state") or at + 1 >= end or words[at + 1][0] != "=":
            while at < end and words[at][0] != "\n":
                at += 1
            continue
        at += 2
        said: list[Token] = []
        depth = choices = 0
        while at < end:
            sign = words[at][0]
            if sign == "\n":
                if depth == choices == 0:
                    after = next((w[0] for w in words[at:] if w[0] != "\n"), "")
                    if after != "?":
                        break
                at += 1
                continue
            if sign in ("(", "[", "{"):
                depth += 1
            elif sign in (")", "]", "}"):
                depth = max(0, depth - 1)
            elif depth == 0 and sign == "?":
                choices += 1
            elif depth == 0 and sign == ":" and choices:
                choices -= 1
            said.append(words[at])
            at += 1
        if said:
            out[name] = said
    return out


# --- expressions ------------------------------------------------------------------

_SIGNS = {"?", "||", "|", "&&", "&", "==", "!=", ">", "<", ">=", "<=", "+", "-", "*", "/", "%", ".", "["}


class _Expression:
    """("is", value), ("ref", name), ("call", name, args, whether it had an @), ("list", items), ("object", pairs) or ("later", what, parts)."""

    def __init__(self, words: list[Token]):
        self.words, self.at, self.depth = words, 0, 0

    @property
    def now(self) -> Token:
        return self.words[self.at] if self.at < len(self.words) else ("", None)

    def next(self) -> Token:
        self.at += 1
        return self.words[self.at - 1] if self.at <= len(self.words) else ("", None)

    def eat(self, sign: str) -> None:
        self.at += self.now[0] == sign

    def read(self, tight: bool = False) -> tuple[Any, ...]:
        self.depth += 1
        if self.depth > DEEPEST:
            raise TooMuch("The block is nested too deeply to be shown here.")
        out = self.first()
        while self.now[0] in ((".", "[") if tight else _SIGNS):
            sign = self.next()[0]
            if sign == ".":
                self.next()
                out = ("later", "a value inside another", [out])
            elif sign == "[":
                inner = self.read()
                self.eat("]")
                out = ("later", "a value inside another", [out, inner])
            elif sign == "?":
                then = self.read()
                self.eat(":")
                out = ("later", "a choice with ? and :", [out, then, self.read()])
            else:
                out = ("later", f"a sum or a comparison with {sign}", [out, self.read()])
        self.depth -= 1
        return out

    def first(self) -> tuple[Any, ...]:
        kind, value = self.next()
        if kind in ("text", "number", "value"):
            return ("is", value)
        if kind == "[":
            items = []
            while self.now[0] not in ("]", ""):
                items.append(self.read())
                self.eat(",")
            self.eat("]")
            return ("list", items)
        if kind == "{":
            pairs = []
            while self.now[0] not in ("}", ""):
                k, key = self.next()
                key = str(key).lstrip("$") if k in ("name", "type", "text", "number", "state") else "?"
                self.eat(":")
                pairs.append((key, self.read()))
                self.eat(",")
            self.eat("}")
            return ("object", pairs)
        if kind == "(":
            inner = self.read()
            self.eat(")")
            return inner
        if kind == "state":
            if self.now[0] == "=":
                self.next()
                return ("later", value, [self.read()])
            return ("later", value, [])
        if kind in ("!", "-"):
            return ("later", "a sum or a comparison", [self.read(tight=True)])
        if kind in ("type", "call") and self.now[0] == "(" and not (kind == "type" and value in STEPS):
            self.next()
            args = []
            while self.now[0] not in (")", ""):
                args.append(self.read())
                self.eat(",")
            self.eat(")")
            return ("call", value, args, kind == "call")
        return ("ref", value) if kind in ("name", "type", "call") else ("is", None)


# Steps of a button, and what else the page has functions for.
STEPS = {
    "ToAssistant",
    "OpenUrl",
    "Run",
    "Set",
    "Reset",
    "Count",
    "First",
    "Last",
    "Sum",
    "Avg",
    "Min",
    "Max",
    "Sort",
    "Filter",
    "Round",
    "Abs",
    "Floor",
    "Ceil",
    "Each",
}


# --- the tree ---------------------------------------------------------------------


class _Builder:
    def __init__(self, lines: dict[str, tuple[Any, ...]], partial: bool):
        self.lines, self.partial = lines, partial
        self.problems: list[Problem] = []
        self.missing: list[str] = []
        self.busy: set[str] = set()
        self.known: dict[str, Any] = {}
        self.line = ""

    def bad(self, code: str, part: str, path: str, text: str) -> None:
        self.problems.append(Problem(f"{self.line}: {text}", code, part, path))

    def later(self, what: str) -> _Later:
        self.bad("later", "", "", f"uses {what}, which only the page in a browser can work out")
        return LATER

    def value(self, said: tuple[Any, ...]) -> Any:
        kind = said[0]
        if kind == "is":
            return said[1]
        if kind == "ref":
            return self.named(said[1])
        if kind == "list":
            items = []
            for one in said[1]:
                value = self.value(one)
                if value is not LATER and not (value is None and one[0] in ("call", "ref")):
                    items.append(value)
            return items
        if kind == "object":
            return {k: self.value(v) for k, v in said[1]}
        if kind == "later":
            for one in said[2]:
                self.value(one)
            return self.later(said[1])
        return self.call(said[1], said[2], said[3])

    def named(self, name: str) -> Any:
        if name in self.busy or name not in self.lines:
            self.missing.append(name)
            return None
        if name in self.known:
            return self.known[name]
        if len(self.busy) > DEEPEST:
            raise TooMuch("The block is nested too deeply to be shown here.")
        self.busy.add(name)
        before, self.line, lacked = self.line, name, len(self.missing)
        try:
            value = self.value(self.lines[name])
        finally:
            self.busy.discard(name)
            self.line = before
        if len(self.missing) == lacked:
            self.known[name] = value
        return value

    def call(self, name: str, args: list[Any], at: bool) -> Any:
        if name in ("Action", "ToAssistant", "OpenUrl"):
            return self.action(name, args)
        if name in ("Query", "Mutation"):
            return self.later(f"{name}()")
        if name in STEPS:
            return self.later(f"@{name}")
        if at:
            self.bad(
                "unknown-function",
                name,
                "",
                f'Unknown function "@{name}": not a built-in or action step. The call evaluates to null',
            )
            return None
        if name not in PARTS and name not in OF_PLUGINS:
            self.bad("unknown-component", name, "", f'Unknown component "{name}" — not found in catalog or builtins')
            return None
        params, props, dropped = PARTS.get(name) or OF_PLUGINS[name], {}, False
        for param, arg in zip(params, args):
            value = self.value(arg)
            value = self.check(value, param.kind, name, f"/{param.name}")
            if value is _BAD:
                value = param.usual
                if value is None:
                    dropped |= param.needed
                    if param.needed:
                        props[param.name] = _BAD
                    continue
            props[param.name] = value
        if len(args) > len(params):
            self.bad(
                "excess-args",
                name,
                "",
                f"{name} takes {len(params)} arg(s), got {len(args)} ({len(args) - len(params)} excess dropped)",
            )
        lacks = False
        for param in params:
            if param.needed and props.get(param.name) is None:
                if param.usual is not None:
                    props[param.name] = param.usual
                    continue
                there = param.name in props
                self.bad(
                    "null-required" if there else "missing-required",
                    name,
                    f"/{param.name}",
                    (
                        f'required field "/{param.name}" cannot be null'
                        if there
                        else f'missing required field "/{param.name}"'
                    )
                    + f" — signature: {_SAID[name]}",
                )
                lacks = True
        return None if lacks or dropped else Node(name, props)

    def action(self, name: str, args: list[Any]) -> Any:
        """The steps of a button, as {"do": "say" | "open" | "later", …}."""
        values = [self.value(a) for a in args]
        if name == "Action":
            steps = values[0] if values and isinstance(values[0], list) else values[:1]
            return {"steps": [s for one in steps if isinstance(one, dict) for s in one.get("steps", ())]}
        first = values[0] if values else None
        text = "" if first is None or first is LATER else str(first)
        return {
            "steps": [
                {"do": "open", "url": text}
                if name == "OpenUrl"
                else {
                    "do": "say",
                    "text": text,
                    "context": values[1] if len(values) > 1 and values[1] is not LATER else None,
                }
            ]
        }

    def check(self, value: Any, kind: Kind, part: str, path: str) -> Any:
        """The value as far as it is what is wanted there. _BAD when nothing of it is."""
        if value is None or value is LATER or kind.name == "any":
            return value

        def wrong(wanted: str) -> Any:
            got = (
                f'component "{value.name}"'
                if isinstance(value, Node)
                else json.dumps(value)
                if kind.name == "enum"
                else _type(value)
            )
            self.bad("type-mismatch", part, path, f'field "{path}" expects {wanted} but got {got}')
            return _BAD

        if isinstance(value, Node):
            return (
                value
                if kind.name == "component"
                else wrong({"list": "array", "enum": "string"}.get(kind.name, kind.name))
            )
        if kind.name == "component":
            return wrong("a component")
        if kind.name == "enum":
            if not isinstance(value, (str, int, float)) or self.partial or value in kind.values:
                return value
            return wrong(f"one of {json.dumps(list(kind.values))}")
        if kind.name == "list":
            if not isinstance(value, list):
                return wrong("array")
            checked = [self.check(v, kind.of, part, f"{path}/{i}") if kind.of else v for i, v in enumerate(value)]
            return [v for v in checked if v is not _BAD]
        if kind.name == "object":
            if not isinstance(value, dict):
                return wrong("object")
            return self.check_object(dict(value), kind, part, path)
        return value if _type(value) == kind.name else wrong(kind.name)

    def check_object(self, value: dict[str, Any], kind: Kind, part: str, path: str) -> Any:
        lacks = False
        for key in kind.keys:
            if key.needed and not self.partial and value.get(key.name) is None:
                if key.usual is not None:
                    value[key.name] = key.usual
                    continue
                there = key.name in value
                self.bad(
                    "null-required" if there else "missing-required",
                    part,
                    f"{path}/{key.name}",
                    f'required field "{path}/{key.name}" cannot be null'
                    if there
                    else f'missing required field "{path}/{key.name}"',
                )
                lacks = True
        for key in kind.keys:
            if key.name not in value:
                continue
            checked = self.check(value[key.name], key.kind, part, f"{path}/{key.name}")
            if checked is _BAD:
                checked = key.usual
                if checked is None:
                    lacks |= key.needed
                    del value[key.name]
                    continue
            value[key.name] = checked
        return _BAD if lacks else value


def _type(value: Any) -> str:
    return (
        "array"
        if isinstance(value, list)
        else "boolean"
        if isinstance(value, bool)
        else "number"
        if isinstance(value, (int, float))
        else "string"
        if isinstance(value, str)
        else "object"
    )


def _size(value: Any, known: dict[int, int]) -> int:
    """How many parts there are once they are all drawn. A part that is used twice counts twice."""
    if isinstance(value, Node):
        if id(value) not in known:
            known[id(value)] = 1 + sum(_size(v, known) for v in value.props.values())
        return known[id(value)]
    return (
        sum(_size(v, known) for v in (value.values() if isinstance(value, dict) else value))
        if isinstance(value, (dict, list))
        else 0
    )


def _is_part(name: str, lines: dict[str, tuple[Any, ...]]) -> bool:
    seen: set[str] = set()
    said: tuple[Any, ...] = ("ref", name)
    while said[0] == "ref" and said[1] in lines and said[1] not in seen:
        seen.add(said[1])
        said = lines[said[1]]
    return said[0] == "call" and not said[3] and said[1] not in ("Action", "Query", "Mutation")


def read(code: str, done: bool = True) -> Reply:
    """`done` is False while it is being written: what is not there yet is no problem then."""
    try:
        if len(code) > LONGEST:
            raise TooMuch("The block is too long to be shown here.")
        text, whole = _closed(_without_comments(_icons(_plain_names(_plain_strings(clean(code))))))
        lines = {name: _Expression(words).read() for name, words in _lines(_words(text)).items()}
        b = _Builder(lines, not whole)
        entry = (
            "root"
            if "root" in lines
            else next(
                (n for n, said in lines.items() if n[0] != "$" and said[:2] == ("call", "Card") and not said[3]), None
            )
        )
        root = b.named(entry) if entry else None
        reply = Reply(root if isinstance(root, Node) else None, b.problems, whole)
        if entry and not reply.root and not _is_part(entry, lines):
            reply.problems.append(Problem("root does not evaluate to a component", "no-root", "Card"))
        elif not reply.root and entry != "root" and lines:
            reply.problems.append(
                Problem("No root statement, and no statement calls the root component Card", "no-root", "Card")
            )
        reply.problems += [Problem(f'"{name}" is used but never defined.', "unresolved", name) for name in b.missing]
        if _size(reply.root, {}) > MOST:
            raise TooMuch("The block has too many parts to be shown here.")
    except TooMuch as error:
        return Reply(None, [Problem(str(error), "too-much")])
    if not done:
        reply.problems = []
    return reply


# --- forms ------------------------------------------------------------------------


def every(value: Any) -> list[Node]:
    """All parts inside a value, from the top to the bottom. One that is used twice comes once."""
    out: dict[int, Node] = {}

    def visit(value: Any) -> None:
        if isinstance(value, Node):
            if id(value) in out:
                return
            out[id(value)] = value
            value = list(value.props.values())
        if isinstance(value, (list, dict)):
            for one in value.values() if isinstance(value, dict) else value:
                visit(one)

    visit(value)
    return list(out.values())


def labels(root: Node | None) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """What the form calls its fields and options, so that a message shows those and not names from inside."""
    fields: dict[str, str] = {}
    options: dict[str, dict[str, str]] = {}
    for node in every(root):
        inner, name, items = node.get("input"), node.get("name"), node.get("items")
        if node.name == "FormControl" and isinstance(inner, Node) and isinstance(inner.get("name"), str):
            fields[inner.props["name"]] = str(node.get("label"))
        if isinstance(name, str) and isinstance(items, list):
            options[name] = {
                str(i.get("value") if i.get("value") is not None else i.get("name")): str(i.get("label"))
                for i in items
                if isinstance(i, Node) and i.get("label")
            }
    return fields, options


def day(value: Any) -> date | None:
    """The page keeps a day as the moment it begins here, in the time of Greenwich."""
    if not isinstance(value, str) or not re.match(r"\d{4}-\d\d-\d\d", value):
        return None
    try:
        return datetime.fromisoformat(value).astimezone().date() if "T" in value else date.fromisoformat(value)
    except (ValueError, OverflowError, OSError):
        return None


def moment(value: date) -> str:
    """The other way round."""
    from datetime import UTC

    return datetime(value.year, value.month, value.day).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def _readable(value: Any, options: dict[str, str]) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, str) and "T" in value and (there := day(value)):
        return f"{there.day} {there:%B %Y}"
    if isinstance(value, list):
        return ", ".join(t for v in value if (t := _readable(v, options)))
    if isinstance(value, dict):
        if all(isinstance(v, bool) for v in value.values()):
            return ", ".join(options.get(k, k) for k, v in value.items() if v)
        if "from" in value:
            return " to ".join(t for v in value.values() if (t := _readable(v, {})))
        return json.dumps(value, ensure_ascii=False)
    return options.get(str(value), str(value))


def describe(fields: Any, called: tuple[dict[str, str], dict[str, dict[str, str]]]) -> str:
    """What was filled in, as a list the user and the model can read."""
    out = []
    for name, kept in (fields if isinstance(fields, dict) else {}).items():
        text = _readable(kept["value"] if isinstance(kept, dict) and "value" in kept else kept, called[1].get(name, {}))
        label = called[0].get(name, name)
        if text:
            out.append(f"- {label}{'' if label[-1:] in ('?', ':') else ':'} {text}")
    return "\n".join(out)


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


def wrong(value: Any, rules: Any) -> str:
    """What is wrong with what stands in a field, by its own rules. In the words of the page."""
    for rule, given in (rules if isinstance(rules, dict) else {}).items():
        if given is None or given is False or given is LATER:
            continue
        if rule == "required":
            if _empty(value):
                return "This field is required"
            if isinstance(value, dict) and all(isinstance(v, bool) for v in value.values()) and not any(value.values()):
                return "At least one option is required"
        if _empty(value):
            continue
        text = value if isinstance(value, str) else None
        if rule == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", text or ""):
            return "Please enter a valid email"
        if rule == "url" and not re.fullmatch(r"[a-zA-Z][a-zA-Z0-9+.-]*:\S+", text or ""):
            return "Please enter a valid URL"
        number = next(
            (
                float(m[0])
                for v in (value if isinstance(value, list) else [value])
                if (m := re.match(r"\s*[+-]?(?:\d+\.?\d*|\.\d+)", str(v)))
            ),
            None,
        )
        if rule == "numeric" and number is None:
            return "Must be a number"
        if rule == "min" and number is not None and number < given:
            return f"Must be at least {given}"
        if rule == "max" and number is not None and number > given:
            return f"Must be no more than {given}"
        if rule == "minLength" and text is not None and len(text) < given:
            return f"Must be at least {given} characters"
        if rule == "maxLength" and text is not None and len(text) > given:
            return f"Must be no more than {given} characters"
        # `pattern` is left to the model that gets the answer: a pattern it wrote could keep this program busy for ever.
    return ""


# --- pictures and data ------------------------------------------------------------


def picture(src: Any) -> str:
    """The address the server shows a picture at. Empty for one that is not ours: nothing else is ever loaded."""
    if not isinstance(src, str):
        return ""
    if re.match(r"(?i)file:|[a-z]:[\\/]", src):
        path = src.replace("\\\\", "\\")
        if path[:5].lower() == "file:":
            path = unquote(re.sub(r"(?i)^/([a-z]:)", r"\1", re.sub(r"(?i)^file://(?:localhost)?", "", path)))
        return f"/api/local-image?path={quote(path, safe='')}"
    try:
        path = urlsplit(src).path
    except ValueError:
        return ""
    return path if re.fullmatch(r"/api/media/[0-9a-f]{32}\.[a-z]+", path) and not src.startswith("//") else ""


def as_csv(rows: list[list[str]]) -> str:
    return "\r\n".join(
        ",".join(f'"{c.replace(chr(34), chr(34) * 2)}"' if re.search(r'[",\r\n]', c) else c for c in row)
        for row in rows
    )


# --- where the blocks of a text are -----------------------------------------------

ROOT = re.compile(r"\s*root\s*=\s*[A-Z]\w*\s*\(", re.A)
OPENS = re.compile(r" {0,3}(`{3,}|~{3,})\s*([^\s`]*)[^`]*\Z")
OWN_TEXT = re.compile(r"own-text:[^:]+:[^:]+")  # A whole text with code blocks of its own, as in telling.ts.


@dataclass
class Piece:
    kind: str  # "text", "visual", or "live" for HTML and drawings
    text: str
    at: int  # Its number among the pieces of the text, as the page counts them.
    closed: bool = True
    whole: str = ""  # Of a live one, with its fence, for where it stays code.


def _end_of(lines: list[str], at: int, fence: str, nested: bool) -> int:
    """The line that ends a code block. In a whole text, the blocks inside are counted, as its fence is often too short."""
    inside = ""
    for n in range(at + 1, len(lines)):
        line = lines[n].strip()
        if nested and (mark := re.match(r" {0,3}(`{3,}|~{3,})\s*(\S*)", lines[n])):
            if inside:
                if not mark[2] and mark[1][0] == inside[0] and len(mark[1]) >= len(inside):
                    inside = ""
                continue
            if mark[2]:
                inside = mark[1]
                continue
        if not inside and len(line) >= len(fence) and line == fence[0] * len(line):
            return n
    return len(lines)


def split(text: str) -> list[Piece]:
    """Where the visual blocks of a reply are. Models forget or mislabel the fence, so one that begins with `root = …` counts whatever it is called."""
    if ROOT.match(text):
        end = re.search(r"^\s*(`{3,}|~{3,})\s*$", text, re.M)
        return [Piece("visual", (text[: end.start()] if end else text).strip(), 0, bool(end))]
    out: list[Piece] = []
    plain: list[str] = []
    lines, at, count = text.split("\n"), 0, 0

    def flush() -> None:
        nonlocal count
        if any(line.strip() for line in plain):
            out.append(Piece("text", "\n".join(plain), count))
            count += 1
        plain.clear()

    while at < len(lines):
        opens = OPENS.match(lines[at])
        if not opens:
            plain.append(lines[at])
            at += 1
            continue
        label = opens[2]
        own = OWN_TEXT.fullmatch(label)
        end = _end_of(lines, at, opens[1], bool(own))
        body = "\n".join(lines[at + 1 : end])
        if own:
            strong = "`" * max(3, *(len(run) + 1 for run in re.findall("`{3,}", body)), 3)
            plain += [strong + label, *lines[at + 1 : end], *([strong] if end < len(lines) else [])]
            at = end + 1
            continue
        live = (
            re.fullmatch(r"(?i)html[-_.]?live|live[-_.]?html", label)
            or re.fullmatch(r"(?i)svg|xml", label)
            and re.match(r"(?i)\s*(?:<\?xml[^>]*>\s*)?(?:<!--.*?-->\s*)*<svg[\s>]", body, re.S)
        )
        if re.fullmatch(r"(?i)openui(?:-?lang)?", label) or ROOT.match(body):
            flush()
            out.append(Piece("visual", body.strip(), count, end < len(lines)))
            count, at = count + 1, end + 1
            continue
        if live:
            flush()
            out.append(Piece("live", body, count, end < len(lines), "\n".join(lines[at : end + 1])))
            count, at = count + 1, end + 1
            continue
        plain += lines[at : end + 1]
        at = end + 1
    flush()
    return out
