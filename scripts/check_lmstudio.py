"""Checks how a model in your real LM Studio behaves with CalHarness.

    .venv\\Scripts\\python scripts\\check_lmstudio.py [--url http://localhost:1234/v1] [--model ID]

It lists models, then tests streaming, tool calling, both Continue methods and OpenUI output on one
loaded model. It never loads or unloads a model. The full output goes to data/lmstudio-check.txt.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.openui_lint import extract, lint  # noqa: E402
from server.continuation import instruction, judge  # noqa: E402
from server.llm import LLMError, LMStudio  # noqa: E402

REPORT = ROOT / "data" / "lmstudio-check.txt"
TIMEOUT = 180
CONTINUE_CASES = {
    "prose, cut inside a word": "Write a story of about 200 words about a lighthouse keeper. Only the story.",
    "code block": "Write a Python function that parses a CSV line with quoted fields, with comments. Only the code block.",
    "OpenUI block": "Show a table of the eight planets with their diameter in km and number of known moons.",
}
OPENUI_CASES = {
    "table": "Compare Python, Go and Rust in a table: typing, first release year (as numbers), typical use.",
    "carousel": "Show these pictures as a carousel with captions: https://example.com/a.jpg (Harbour), "
                "https://example.com/b.jpg (Forest), https://example.com/c.jpg (Desert).",
    "form": "Ask me with a form what you need to know to recommend a laptop: budget, main use, screen size.",
    "chart and tabs": "Sample data is fine: show monthly sales for January to June in tabs, one with a bar chart and one with a table.",
    "plain question": "In one sentence, why is the sky blue?",
}
WEATHER = {"type": "function", "function": {
    "name": "get_weather", "description": "Current weather for a city",
    "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
}}


class Checker:
    def __init__(self, url: str):
        self.url, self.llm = url, LMStudio()
        self.log: list[str] = []
        self.summary: list[str] = []
        self.model = ""

    def say(self, text: str = "") -> None:
        print(text, flush=True)
        self.log.append(text)

    def detail(self, text: str) -> None:
        self.log.append(text)

    def result(self, name: str, text: str) -> None:
        self.say(f"  {text}")
        self.summary.append(f"{name}: {text}")

    async def ask(self, messages: list[dict], until=None, **extra) -> dict:
        out = {"text": "", "reasoning": "", "calls": {}, "usage": None, "finish": None, "retag": False, "first": None}
        started = time.monotonic()
        stream = self.llm.stream(self.url, {"model": self.model, "messages": messages, **extra})
        try:
            async with asyncio.timeout(TIMEOUT):
                async for kind, value in stream:
                    if kind in ("text", "reasoning"):
                        out["first"] = out["first"] or time.monotonic() - started
                        out[kind] += value
                    elif kind == "retag":
                        out["reasoning"], out["text"], out["retag"] = out["text"], "", True
                    elif kind == "tool":
                        call = out["calls"].setdefault(value.get("index", 0), {"id": "", "name": "", "arguments": ""})
                        call["id"] = value.get("id") or call["id"]
                        function = value.get("function") or {}
                        call["name"] += function.get("name") or ""
                        call["arguments"] += function.get("arguments") or ""
                    else:
                        out[kind] = value
                    if until and until(out):
                        break
        finally:
            await stream.aclose()
        out["seconds"] = time.monotonic() - started
        return out

    async def models(self, wanted: str | None) -> bool:
        self.say("Models")
        models = await self.llm.models(self.url)
        for m in models:
            state = {True: "loaded", False: "not loaded", None: "state unknown"}[m["loaded"]]
            context = f", context {m['context_length']}" if m["context_length"] else ""
            self.say(f"  {m['id']}  ({state}{context}, vision: {m['vision']}, tools: {m['tools']})")
        if wanted:
            self.model = wanted
        else:
            usable = [m for m in models if m["loaded"] is not False]
            if not usable:
                self.say("\nNo model is loaded. Load one in LM Studio and run this again.")
                return False
            self.model = usable[0]["id"]
        self.say(f"\nTesting: {self.model}")
        self.summary.append(f"Model: {self.model}")
        return True

    async def streaming(self) -> None:
        self.say("\nStreaming")
        r = await self.ask([{"role": "user", "content": "Explain in about 100 words how tides work."}])
        self.detail(json.dumps(r, ensure_ascii=False, indent=1))
        tokens = (r["usage"] or {}).get("completion_tokens")
        writing = r["seconds"] - (r["first"] or 0)
        speed = f"{tokens / writing:.1f} tokens per second" if tokens and writing > 0 else "speed unknown"
        self.result("Streaming", f"{'works' if r['text'] else 'NO TEXT'}, first token after {r['first'] or 0:.1f} s, {speed}")
        self.result("Token usage in the stream", "reported" if r["usage"] else "NOT reported, so counts will be estimates")
        how = "none" if not r["reasoning"] else "closing tag only" if r["retag"] else "separated correctly"
        self.result("Reasoning", how)

    async def tools(self) -> None:
        self.say("\nTool calling")
        history = [{"role": "user", "content": "What is the weather in Oslo right now? Use the tool."}]
        r = await self.ask(history, tools=[WEATHER])
        self.detail(json.dumps(r, ensure_ascii=False, indent=1))
        if not r["calls"]:
            return self.result("Tool calling", "the model did NOT call the tool")
        call = r["calls"][min(r["calls"])]
        try:
            city = json.loads(call["arguments"])["city"]
        except (ValueError, KeyError, TypeError):
            return self.result("Tool calling", f"called {call['name']} with BAD arguments: {call['arguments'][:100]}")
        history += [
            {"role": "assistant", "content": r["text"], "tool_calls": [{
                "id": call["id"] or "call_1", "type": "function",
                "function": {"name": call["name"], "arguments": call["arguments"]}}]},
            {"role": "tool", "tool_call_id": call["id"] or "call_1", "content": '{"temperature_c": -7, "sky": "snow"}'},
        ]
        r = await self.ask(history, tools=[WEATHER])
        self.detail(json.dumps(r, ensure_ascii=False, indent=1))
        used = "7" in r["text"] or "snow" in r["text"].lower()
        self.result("Tool calling", f"works (city: {city}), and the answer {'uses' if used else 'IGNORES'} the result")

    async def continuing(self, system: str) -> None:
        self.say("\nContinue (the | marks where the reply was cut)")
        wins = {"prefill": 0, "instruction": 0}
        for name, prompt in CONTINUE_CASES.items():
            history = [{"role": "user", "content": prompt}]
            if name.startswith("OpenUI"):
                history.insert(0, {"role": "system", "content": system})
            r = await self.ask(history, until=lambda o: len(o["text"]) >= 330)
            if len(r["text"]) < 200:
                self.result(f"Continue, {name}", "skipped, the reply was too short")
                continue
            old = r["text"][:300].rstrip()
            while len(old) > 150 and not old[-3:].isalpha():  # End inside a word where possible.
                old = old[:-1]
            for method in wins:
                messages = history + [{"role": "assistant", "content": old}]
                if method == "instruction":
                    messages.append({"role": "user", "content": instruction(old)})
                verdict = None

                def decided(o: dict) -> bool:
                    """Judge the text as it arrives, exactly as the app does, then collect a little more."""
                    nonlocal verdict
                    if verdict is None:
                        now = judge(old, o["text"], False, method == "instruction")
                        verdict = None if now.kind == "wait" else now
                    return verdict is not None and (verdict.kind != "ok" or len(o["text"]) >= 400)

                r = await self.ask(messages, until=decided)
                if verdict is None or verdict.kind == "ok":  # Judge again with all the text, to show the join.
                    verdict = judge(old, r["text"], True, method == "instruction")
                self.detail(f"--- {name} / {method} / {verdict.kind}\nOLD: {old}\nRAW: {r['text']}\nJOINED FROM: {verdict.text}")
                if verdict.kind == "ok":
                    wins[method] += 1
                meaning = {"ok": "continues", "empty": "NOTHING returned", "restart": "RESTARTED the reply", "wait": "unclear"}
                self.result(f"Continue, {name}, {method}", f"{method}: {meaning[verdict.kind]}")
                if verdict.kind == "ok":
                    self.say(f"      …{old[-45:]}|{verdict.text[:60]}…".replace("\n", "⏎"))
        self.say("  Read the joins above: they should flow on, with no lost or doubled words.")
        best = "prefill" if wins["prefill"] and wins["prefill"] >= wins["instruction"] else "instruction" if wins["instruction"] else "neither"
        self.result("Best Continue method", f"{best} (prefill {wins['prefill']}/3, instruction {wins['instruction']}/3)")

    async def openui(self, system: str) -> None:
        self.say("\nOpenUI with the compact prompt")
        good = 0
        for name, prompt in OPENUI_CASES.items():
            r = await self.ask([{"role": "system", "content": system}, {"role": "user", "content": prompt}], max_tokens=6000)
            blocks, notes = extract(r["text"])
            problems = [e for b in blocks for e in lint(b)]
            self.detail(f"--- {name}\n{r['text']}\nPROBLEMS: {problems} NOTES: {notes}")
            if name == "plain question":
                fine, text = not blocks, "answered in plain text" if not blocks else "used OpenUI where text was enough"
            elif not blocks:
                fine, text = False, "NO OpenUI block" + (" (hit the token limit)" if r["finish"] == "length" else "")
            else:
                fine = not problems
                text = "valid" if fine else "PROBLEMS: " + "; ".join(problems[:3])
                text += f" ({'; '.join(notes)}, which the app will tolerate)" if notes else ""
            good += fine
            self.say(f"  {name}: {text}")
        self.result("OpenUI", f"{good} of {len(OPENUI_CASES)} replies as wanted")

    async def run(self, wanted: str | None) -> int:
        self.say(f"LM Studio at {self.url}\n")
        system = (ROOT / "server" / "prompts" / "openui-compact.txt").read_text(encoding="utf-8").replace(
            "{{MODE}}", "Write normal markdown for ordinary answers. Use an openui-lang block when a table, chart, "
            "image, form or other visual answer helps, and you may write markdown around it.")
        try:
            if not await self.models(wanted):
                return 1
            for step in (self.streaming(), self.tools(), self.continuing(system), self.openui(system)):
                try:
                    await step
                except TimeoutError:
                    self.result("Timed out", f"a reply took more than {TIMEOUT} s, so the rest of that part was skipped")
                except LLMError as error:
                    if error.code == "unreachable":
                        raise
                    self.result("Failed", str(error))
        except LLMError as error:
            self.say(f"\n{error}")
            return 1
        finally:
            await self.llm.close()
            REPORT.parent.mkdir(exist_ok=True)
            REPORT.write_text("\n".join(["SUMMARY", *self.summary, "", "DETAILS", *self.log]), encoding="utf-8")
        self.say("\nSummary\n" + "\n".join(f"  {line}" for line in self.summary))
        self.say(f"\nFull output: {REPORT}")
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Check a real LM Studio model against CalHarness.")
    parser.add_argument("--url", default="http://localhost:1234/v1")
    parser.add_argument("--model", help="model id (default: the first loaded model)")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(asyncio.run(Checker(args.url.rstrip("/")).run(args.model)))


if __name__ == "__main__":
    main()
