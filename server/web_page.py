"""The words of a web page as Markdown, without its menus, adverts and scripts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from . import documents
from .web_reach import Got, Unreachable

DROPPED = {
    "script", "style", "noscript", "template", "svg", "canvas", "iframe", "object", "form", "button", "select",
    "nav", "footer", "aside", "dialog", "head",
}  # fmt: skip
EMPTY = {"br", "hr", "img", "input", "meta", "link", "source", "wbr", "col", "area", "base", "embed", "track", "param"}
BLOCKS = {
    "p", "div", "section", "article", "main", "header", "ul", "ol", "table", "blockquote", "figure", "figcaption",
    "dl", "dt", "dd", "details", "summary", "address",
}  # fmt: skip
HEADINGS = {f"h{n}": n for n in range(1, 7)}
SIDE = re.compile(
    r"\b(cookie|consent|advert\w*|newsletter|breadcrumbs?|sidebar|share|social|related|promo|popup)\b", re.I
)
ENOUGH = 400  # Characters in <main> or <article> before the rest of the page is left out.


@dataclass
class Page:
    url: str
    title: str
    text: str


@dataclass
class Node:
    tag: str
    attrs: dict[str, str] = field(default_factory=dict)
    inside: list[Node | str] = field(default_factory=list)


class _Tree(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("root")
        self.open = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # Tags that end by themselves when the next one begins.
        for ends, those in (
            (("li",), ("li",)),
            (("tr",), ("tr", "td", "th")),
            (("td", "th"), ("td", "th")),
            (tuple(BLOCKS | HEADINGS.keys()), ("p",)),
        ):
            while tag in ends and self.open[-1].tag in those:
                self.open.pop()
        node = Node(tag, {k: v or "" for k, v in attrs})
        self.open[-1].inside.append(node)
        if tag not in EMPTY and len(self.open) < 200:
            self.open.append(node)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self.open) - 1, 0, -1):
            if self.open[i].tag == tag:
                del self.open[i:]
                return

    def handle_data(self, data: str) -> None:
        self.open[-1].inside.append(data)


def _all(node: Node, tags: set[str]) -> list[Node]:
    found, left = [], [node]
    while left:
        at = left.pop()
        if at.tag in tags:
            found.append(at)
        left += [n for n in reversed(at.inside) if isinstance(n, Node)]
    return found


def _plain(node: Node) -> str:
    return "".join(n if isinstance(n, str) else _plain(n) for n in node.inside)


def _hidden(node: Node) -> bool:
    a = node.attrs
    return (
        node.tag in DROPPED
        or "hidden" in a
        or a.get("aria-hidden") == "true"
        or bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", a.get("style", "")))
        or (
            node.tag not in ("body", "main", "article") and bool(SIDE.search(f"{a.get('class', '')} {a.get('id', '')}"))
        )
    )


def _inline(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _written(node: Node, base: str, depth: int = 0) -> str:
    out = []
    for n in node.inside:
        if isinstance(n, str):
            out.append(_inline(n))
            continue
        if _hidden(n):
            continue
        tag = n.tag
        if tag == "pre":
            out.append(f"\n\n```\n{_plain(n).strip(chr(10))}\n```\n\n")
            continue
        text = _written(n, base, depth + (tag in ("ul", "ol")))
        if tag in HEADINGS:
            line = _inline(text).strip()
            out.append(f"\n\n{'#' * HEADINGS[tag]} {line}\n\n" if line else "")
        elif tag == "a":
            line, to = _inline(text).strip(), urljoin(base, n.attrs.get("href", ""))
            inside = to.split("#")[0] == base.split("#")[0]
            ok = line and n.attrs.get("href") and not inside and urlsplit(to).scheme in ("http", "https")
            out.append(f"[{line}](<{to}>)" if ok and re.search(r"[\s()]", to) else f"[{line}]({to})" if ok else text)
        elif tag == "li":
            line = re.sub(r"\n{2,}", "\n", text.strip())
            out.append(f"\n{'  ' * max(0, depth - 1)}- {line}" if line else "")
        elif tag == "table":
            rows = [
                [_written(c, base).strip() for c in row.inside if isinstance(c, Node) and c.tag in ("td", "th")]
                for row in _all(n, {"tr"})
            ]
            out.append(f"\n\n{documents._table([r for r in rows if any(r)])}\n\n")
        elif tag == "br":
            out.append("\n")
        elif tag in ("code", "kbd"):
            out.append(f"`{text.strip()}`" if text.strip() else "")
        elif tag == "blockquote":
            out.append("\n\n" + "\n".join(f"> {line}" for line in text.strip().split("\n")) + "\n\n")
        else:
            out.append(f"\n\n{text}\n\n" if tag in BLOCKS else text)
    return "".join(out)


def _tidy(text: str) -> str:
    out, code = [], False
    for line in text.split("\n"):
        code ^= line.startswith("```")
        out.append(line.rstrip() if code or line.lstrip().startswith("- ") else line.strip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def html(source: str, url: str) -> Page:
    tree = _Tree()
    tree.feed(source)
    tree.close()
    title = next((_inline(_plain(t)).strip() for t in _all(tree.root, {"title"})), "")
    base = next((urljoin(url, b.attrs["href"]) for b in _all(tree.root, {"base"}) if b.attrs.get("href")), url)
    best = max((_tidy(_written(n, base)) for n in _all(tree.root, {"main", "article"})), key=len, default="")
    text = best if len(best) >= ENOUGH else _tidy(_written(tree.root, base))
    return Page(url, title[:300], text)


def read(got: Got) -> Page:
    name = urlsplit(got.url).path.rsplit("/", 1)[-1] or urlsplit(got.url).netloc
    try:
        if (text := documents.read(got.data)) is not None:
            return Page(got.url, name, text)
    except documents.Unreadable as error:
        raise Unreachable(f"This file {error}.") from error
    if got.kind and not (
        got.kind.startswith("text/") or re.search(r"[/+](xml|json|javascript|x-yaml|yaml)$", got.kind)
    ):
        raise Unreachable(f"This is no text but {got.kind}.")
    said = re.search(rb"<meta[^>]+charset\s*=\s*[\"']?([\w-]+)", got.data[:4096], re.I)
    charset = got.charset or (said[1].decode() if said else "") or "utf-8"
    try:
        text = got.data.decode(charset, "replace")
    except LookupError:
        text = got.data.decode("utf-8", "replace")
    if "html" in got.kind or (not got.kind and "<html" in text[:2000].lower()):
        page = html(text, got.url)
        if len(page.text) < 40:
            raise Unreachable(
                "There is hardly any text in this page. It may be one that is only filled in by its scripts, which are not run here."
            )
        return page
    if not text.strip():
        raise Unreachable("This page is empty.")
    return Page(got.url, name, text.strip())


def pieces(text: str, size: int) -> list[str]:
    """Parts of at most this many characters, cut between paragraphs where there is one."""
    out = []
    while len(text) > size:
        at = max(text.rfind("\n\n", size // 2, size), text.rfind("\n#", size // 2, size))
        at = at if at > 0 else size
        out.append(text[:at].strip())
        text = text[at:].strip()
    return [*out, text]


def passages(text: str, question: str, room: int) -> list[str]:
    """The paragraphs that have most of the words of a question, in the order of the page, each below its heading."""
    words = {w for w in re.findall(r"\w+", question.lower()) if len(w) > 2 or w.isdigit()}
    heading, all_of_it = "", []
    for i, paragraph in enumerate(re.split(r"\n\n+", text)):
        if paragraph.startswith("#"):
            heading = paragraph.split("\n")[0]
            continue
        there = set(re.findall(r"\w+", f"{heading} {paragraph}".lower()))
        # Also other endings of the same word, such as "climbed" for "climbing".
        hits = {w for w in words if w in there or (len(w) > 5 and any(t.startswith(w[:-2]) for t in there))}
        all_of_it.append((hits, i, heading, paragraph[: room // 2]))
    # A word that stands nearly everywhere says little.
    weight = {w: 1 / max(1, sum(w in hits for hits, *_ in all_of_it)) for w in words}
    found = [(sum(weight[w] for w in hits), *rest) for hits, *rest in all_of_it if hits]
    best = max((f[0] for f in found), default=0)
    found = [f for f in found if f[0] >= best / 3]
    chosen, used = [], 0
    for hit in sorted(found, key=lambda f: (-f[0], f[1])):
        if used + len(hit[3]) > room:
            break
        chosen.append(hit)
        used += len(hit[3])
    out, last = [], ""
    for _, _, above, paragraph in sorted(chosen, key=lambda f: f[1]):
        out.append(f"{above}\n\n{paragraph}" if above and above != last else paragraph)
        last = above
    return out
