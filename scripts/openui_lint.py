"""A small structural check for openui-lang, for places where the real parser (JavaScript) is not available.

It checks syntax, component names, argument counts and references. It does not check argument types.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

COMPONENTS = json.loads(
    (Path(__file__).parent.parent / "server" / "prompts" / "openui-components.json").read_text(encoding="utf-8"))
STEPS = {"@ToAssistant", "@OpenUrl", "@Set", "@Reset", "@Run"}
TOKEN = re.compile(r"""\s+|(?P<string>'''.*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')"""
                   r"|(?P<number>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)"
                   r"|(?P<name>[@$]?[A-Za-z_]\w*)|(?P<mark>[\[\](){},:=])|(?P<bad>.)", re.S)
FENCE = re.compile(r"```[ \t]*([\w-]*)[ \t]*\n(.*?)(?:```|\Z)", re.S)


class LintError(Exception):
    pass


def extract(reply: str) -> tuple[list[str], list[str]]:
    """OpenUI blocks in a reply, and notes about how they were marked."""
    blocks, notes = [], []
    for label, code in FENCE.findall(reply):
        if label == "openui-lang":
            blocks.append(code)
        elif re.match(r"\s*root\s*=", code):
            blocks.append(code)
            notes.append(f"wrong fence label: {label or 'none'}")
    if not blocks and re.match(r"\s*root\s*=", reply):
        blocks.append(reply)
        notes.append("no code fence")
    return blocks, notes


class _Parser:
    def __init__(self, code: str):
        self.tokens = [(m.lastgroup, m.group()) for m in TOKEN.finditer(code) if m.lastgroup]
        self.at = 0
        self.defined: list[str] = []
        self.used: set[str] = set()
        self.errors: list[str] = []
        self.root = ""

    def peek(self, ahead: int = 0) -> tuple[str, str]:
        return self.tokens[self.at + ahead] if self.at + ahead < len(self.tokens) else ("end", "end of block")

    def take(self, expected: str | None = None) -> tuple[str, str]:
        token = self.peek()
        if expected and token[1] != expected:
            raise LintError(f"expected {expected} but found {token[1][:40]}")
        self.at += 1
        return token

    def run(self) -> None:
        while self.peek()[0] != "end":
            kind, name = self.take()
            if kind != "name":
                raise LintError(f"expected a statement but found {name[:40]}")
            self.take("=")
            if name in self.defined:
                self.errors.append(f"{name} is defined twice")
            self.defined.append(name)
            if name == "root":
                self.root = self.peek()[1]
            self.value()

    def items(self, end: str) -> int:
        count = 0
        while self.peek()[1] != end:
            self.value()
            count += 1
            if self.peek()[1] == ",":
                self.take()
            elif self.peek()[1] != end:
                raise LintError(f"expected , or {end} but found {self.peek()[1][:40]}")
        self.take(end)
        return count

    def value(self) -> None:
        kind, text = self.take()
        if kind in ("string", "number"):
            return
        if text == "[":
            self.items("]")
        elif text == "{":
            while self.peek()[1] != "}":
                if self.take()[0] not in ("name", "string"):
                    raise LintError("an object needs key: value pairs")
                self.take(":")
                self.value()
                if self.peek()[1] != "}":
                    self.take(",")
            self.take("}")
        elif kind == "name" and self.peek()[1] == "(":
            self.take()
            if self.peek()[0] == "name" and self.peek(1)[1] in (":", "="):
                raise LintError(f"{text} uses named arguments")
            count = self.items(")")
            self.call(text, count)
        elif kind == "name":
            if text not in ("true", "false", "null"):
                self.used.add(text)
        else:
            raise LintError(f"unexpected {text[:40]}")

    def call(self, name: str, count: int) -> None:
        if name in STEPS or name == "Action":
            return
        spec = COMPONENTS.get(name)
        if not spec:
            self.errors.append(f"unknown component {name}")
            return
        needed = max((i + 1 for i, p in enumerate(spec["params"]) if p in spec["required"]), default=0)
        if count < needed:
            self.errors.append(f"{name} needs {needed} arguments, got {count}")
        elif count > len(spec["params"]):
            self.errors.append(f"{name} takes at most {len(spec['params'])} arguments, got {count}")


def lint(code: str) -> list[str]:
    parser = _Parser(code)
    try:
        parser.run()
    except LintError as error:
        parser.errors.append(f"syntax: {error}")
        return parser.errors
    if "root" not in parser.defined:
        parser.errors.append("no root statement")
    elif parser.root != "Card":
        parser.errors.append("root is not a Card")
    parser.errors += [f"{n} is used but not defined" for n in sorted(parser.used - set(parser.defined)) if n[0] != "$"]
    parser.errors += [f"{n} is defined but never used" for n in parser.defined if n not in parser.used and n != "root"]
    return parser.errors
