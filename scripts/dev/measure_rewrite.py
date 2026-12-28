"""How long `/fork-with-edits` takes, and where the time goes: today's single requests against one conversation. A made-up chat, never one of the user's.

Call: python -X utf8 -u scripts/dev/measure_rewrite.py [scan] [single] [talk] [talk-words]
It uses the user's model server, so ask them first. Each way stops after 100 seconds, and the times are reckoned up to 300,000 characters."""

from __future__ import annotations

import json
import random
import re
import sys
import time
from pathlib import Path

import httpx2

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from server.rewriting import SCAN, WRITE, Failed, _json, changed, joined, pieces  # noqa: E402

URL = "http://127.0.0.1:47831"
MOST, WHOLE = 100, 300_000
ROOM = 14_000  # What the app takes with a context as large as this one.
INSTRUCTION = "The program Forge is now called Comfy, everywhere. And all C++ code becomes C#, with the names and the comments kept as far as C# allows."
VERBS, NOUNS = "load resize blend encode sort cache measure split merge scan".split(), "Image Queue Palette Header Tile Sampler Report Folder Preset Mask".split()


def texts(seed: int = 5) -> list[tuple[str, str]]:
    r, out = random.Random(seed), []

    def name():
        return r.choice(VERBS) + r.choice(NOUNS) + str(r.randrange(10, 99))

    def code():
        f, t = name(), r.choice(NOUNS)
        return (f"```cpp\n// Asks Forge for the {t.lower()} and keeps it.\nstd::vector<{t}> {f}(const std::string& path, int limit) {{\n    std::vector<{t}> found;\n    std::unordered_map<std::string, int> seen;\n"
                f"    for (const auto& entry : std::filesystem::directory_iterator(path)) {{\n        if (static_cast<int>(found.size()) >= limit) break;\n        const auto key = entry.path().stem().string();\n"
                f"        if (seen[key]++ > {r.randrange(1, 9)}) continue;\n        found.push_back({t}{{key, entry.file_size()}});\n    }}\n    std::sort(found.begin(), found.end(), [](const {t}& a, const {t}& b) {{ return a.size > b.size; }});\n    return found;\n}}\n```\n")

    def prose(n, mention):
        lines = [f"The {r.choice(NOUNS).lower()} is read once and then {r.choice(VERBS)}d in step {r.randrange(1, 40)}, which took {r.randrange(5, 900)} ms in the last run.",
                 f"I would keep `{name()}` small, because the {r.choice(NOUNS).lower()} can be as large as {r.randrange(2, 64)} MB.", f"Whether {r.choice(NOUNS).lower()} {r.randrange(2, 90)} needs a second pass is still open.",
                 f"Then the {r.choice(NOUNS).lower()} goes to the next step, and nothing waits for it."]
        out = [r.choice(lines) + " " + (f"Forge answers after {r.randrange(1, 30)} s here. " if mention and k % 4 == 0 else "") for k in range(n)]
        return "".join(o + ("\n\n" if k % 5 == 4 else "") for k, o in enumerate(out))

    for n in range(16):
        out.append(("You", prose(2, n % 3 == 0)))
        out.append(("Thought", prose(26, n % 2 == 0)))
        if n % 3 == 1:
            out.append(("Summary", prose(3, n % 2 == 0)))
        out.append(("Reply", prose(6, n % 2 == 0) + ("\n" + code() + "\n" + prose(3, True) + ("\n" + code() if n % 4 == 0 else "") if n % 2 == 0 else "")))
    return out


class Talk:
    """What is asked, with the times the server says."""

    def __init__(self, way: str) -> None:
        self.way, self.start, self.calls, self.read, self.cached, self.wrote, self.read_s, self.write_s, self.chars, self.failed = way, time.time(), 0, 0, 0, 0, 0.0, 0.0, 0, 0
        self.http = httpx2.Client(timeout=300)

    def ask(self, messages: list[dict], size: int) -> str:
        began, first, out, usage, timings = time.time(), None, "", {}, {}
        body = {"model": MODEL, "messages": messages, "temperature": 0.2, "max_tokens": size, "reasoning_effort": "none", "stream": True, "stream_options": {"include_usage": True}}
        with self.http.stream("POST", f"{URL}/v1/chat/completions", json=body) as answer:
            if answer.status_code != 200:
                raise SystemExit(answer.read().decode()[:400])
            for line in answer.iter_lines():
                if not line.startswith("data: {"):
                    continue
                part = json.loads(line[6:])
                usage, timings = part.get("usage") or usage, part.get("timings") or timings
                for c in part.get("choices") or []:
                    if said := (c.get("delta") or {}).get("content"):
                        first = first or time.time()
                        out += said
        end = time.time()
        cached = timings.get("cache_n") or ((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
        self.calls += 1
        self.cached += cached
        self.read += usage.get("prompt_tokens", 0) - cached
        self.wrote += usage.get("completion_tokens", 0)
        self.read_s += (first or end) - began
        self.write_s += end - (first or end)
        return out

    @property
    def over(self) -> bool:
        return time.time() - self.start > MOST

    def tell(self, whole: int) -> None:
        took = time.time() - self.start
        print(f"\n== {self.way}: {self.chars:,} of {whole:,} characters in {took:.0f} s, {self.calls} requests, {self.failed} failed\n"
              f"   read {self.read:,} tokens in {self.read_s:.0f} s ({self.read / max(self.read_s, .01):,.0f}/s), {self.cached:,} known already; wrote {self.wrote:,} in {self.write_s:.0f} s ({self.wrote / max(self.write_s, .01):.0f}/s)\n"
              f"   300,000 characters would take about {took / max(self.chars, 1) * WHOLE / 60:.1f} minutes", flush=True)


def look(new: str) -> str:
    left = len(re.findall(r"\bForge\b", new)), len(re.findall(r"```cpp|std::", new))
    return f"Forge left {left[0]} times, C++ {left[1]} times"


def scan(all_: list[tuple[str, str]]) -> None:
    talk, rules, hit, at = Talk("scan, today"), "", [], 0
    while at < len(all_) and not talk.over:
        batch, size = [], 0
        while at < len(all_) and (not batch or size + len(all_[at][1]) <= ROOM):
            batch.append((at + 1, *all_[at]))
            size += len(all_[at][1])
            at += 1
        body = "\n\n".join(f"[{n}] {who}:\n{text}" for n, who, text in batch)
        try:
            found = _json(talk.ask([{"role": "system", "content": SCAN}, {"role": "user", "content": f"The instruction:\n{INSTRUCTION}\n\nThe rules so far:\n{rules or 'None yet.'}\n\nThe texts:\n\n{body}"}], 2500))
            hit += found["touched"]
            rules = joined(rules, found["rules"])
        except Failed:
            talk.failed += 1
        talk.chars += size
    true = {n for n, (_, text) in enumerate(all_[:at], 1) if "Forge" in text or "```cpp" in text}
    talk.tell(sum(len(t) for _, t in all_))
    print(f"   touched: {len(true & set(hit))} of {len(true)} found, {len(set(hit) - true)} too many, {len(rules):,} characters of rules")


def single(all_: list[tuple[str, str]]) -> None:
    """As `_write` does it, only with the texts that are touched."""
    talk, rules, before, out = Talk("write, today"), "- Forge becomes Comfy", "", []
    for who, text in all_:
        if talk.over:
            break
        if "Forge" in text or "```cpp" in text:
            for piece in pieces(text, ROOM):
                said = f"The instruction:\n{INSTRUCTION}\n\nThe rules:\n{rules}\n\nWhat stands before it, already rewritten, only for you to know. Names that are in both have to be the same ones:\n<before>\n{before[-6000:]}\n</before>\n\nThe text to rewrite ({who}):\n<text>\n{piece}\n</text>"
                try:
                    text, more = changed(piece, talk.ask([{"role": "system", "content": WRITE}, {"role": "user", "content": said}], (len(piece) + 2000) // 2 + 1500))
                    rules = joined(rules, more)
                except Failed as error:
                    talk.failed += 1
                    print("  ", who, error)
        talk.chars += len(all_[len(out)][1])
        before += "\n\n" + text
        out.append(text)
    talk.tell(sum(len(t) for _, t in all_))
    print("  ", look("\n".join(out)))


TALK = WRITE.split("Answer in one of these ways")[0].replace("You rewrite one text of a chat", "You rewrite the texts of a chat, one part after another,") + """Each message brings some numbered texts. Names that you chose before stay the same.

Answer for each text that has to change, in order, and leave out those that stay as they are:
<edit n="3"><old>the exact text that is there, whole lines are fine, long enough to be there only once</old><new>what it becomes</new></edit>
One text can have several. When nothing in the message has to change, answer with <same/> only."""


def conversation(all_: list[tuple[str, str]], words: bool) -> None:
    """Everything in one conversation: looked at and changed in the same pass. With `words` the app has replaced plain words before."""
    talk, out = Talk("one conversation" + (", words by the app" if words else "")), {}
    told = f"The instruction:\n{INSTRUCTION}" + ("\n\nThe app has replaced Forge with Comfy already." if words else "")
    messages, at = [{"role": "system", "content": f"{TALK}\n\n{told}"}], 0
    all_ = [(who, text.replace("Forge", "Comfy") if words else text) for who, text in all_]
    while at < len(all_) and not talk.over:
        batch, size = [], 0
        while at < len(all_) and (not batch or size + len(all_[at][1]) <= 8000):
            batch.append((at + 1, *all_[at]))
            size += len(all_[at][1])
            at += 1
        messages.append({"role": "user", "content": "\n\n".join(f'<text n="{n}" who="{who}">\n{text}\n</text>' for n, who, text in batch)})
        answer = talk.ask(messages, 8000)
        messages.append({"role": "assistant", "content": answer})
        new = {n: text for n, _, text in batch}
        for n, old, to in re.findall(r'<edit n="(\d+)">\s*<old>\n?(.*?)\n?</old>\s*<new>\n?(.*?)\n?</new>\s*</edit>', answer, re.S):
            if int(n) in new and old and new[int(n)].count(old) == 1:
                new[int(n)] = new[int(n)].replace(old, to)
            else:
                talk.failed += 1
        out |= new
        talk.chars += size
    talk.tell(sum(len(t) for _, t in all_))
    print("  ", look("\n".join(out.values())))


if __name__ == "__main__":
    MODEL = httpx2.get(f"{URL}/v1/models", timeout=5).json()["data"][0]["id"]
    made = texts()
    print(f"{MODEL}\n{len(made)} texts, {sum(len(t) for _, t in made):,} characters, {sum('Forge' in t or '```cpp' in t for _, t in made)} touched")
    ways = {"scan": lambda: scan(made), "single": lambda: single(made), "talk": lambda: conversation(made, False), "talk-words": lambda: conversation(made, True)}
    for way in sys.argv[1:] or ways:
        ways[way]()
