"""A stand-in for LM Studio's server with scripted replies.

The last user message picks the script. The model id picks how Continue behaves:
  fake-good      continues a trailing assistant message correctly
  fake-restart   ignores the prefill and starts the reply again
  fake-empty     treats the prefill as finished and says nothing
  fake-overlap   continues, but repeats the last words first
  fake-hopeless  restarts with other wording, even when instructed
All but fake-hopeless follow the fallback instruction.
"""

from __future__ import annotations

import asyncio
import json
import re
import sys

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

STORY = (
    "The lighthouse keeper climbed the stairs every evening, counting each step under his breath. "
    "On the ninetieth step he always paused, because the window there faced the open sea. "
    "Tonight a small green light blinked far out on the water, patient and slow. "
    "He raised his own lamp and answered it, three long flashes and one short. "
    "By morning the harbour was full of boats, and nobody could say where they had come from."
)
MARKDOWN = (
    "## Three laptops\n\nHere is a **quick** comparison with `inline code`.\n\n"
    "| Model | Price |\n|---|---:|\n| Alpha | 999 |\n| Beta | 1249 |\n\n"
    "```python\ndef total(prices):\n    return sum(prices)\n```\n\n- First point\n- Second point\n"
)
MARK = "__LM_STUDIO_INTERNAL_LSEP_SYNTHETIC_REASONING_END_f4e9a8d2c6b14d0c9e5f3a7b8c1d2e6a__"
AUTH: list[str | None] = []  # The Authorization header of each request.
OPENUI = {
    "laptops": """Here are three laptops.

```openui-lang
root = Card([title, table, slides, next])
title = CardHeader("Three laptops", "Sample data")
table = Table([Col("Model", ["Alpha", "Beta", "Gamma"]), Col("Price", ["$999", "$1,249", "$899"], "number"), Col("Weight", ["1.2 kg", "1.4 kg", "1.9 kg"])])
slides = Carousel([[t1, d1], [t2, d2], [t3, d3]], "card")
t1 = TextContent("Alpha", "large-heavy")
d1 = TextContent("Light, with a long battery life.")
t2 = TextContent("Beta", "large-heavy")
d2 = TextContent("The fastest of the three.")
t3 = TextContent("Gamma", "large-heavy")
d3 = TextContent("The cheapest, and the heaviest.")
next = FollowUpBlock([FollowUpItem("Which one is best for travel?")])
```

Ask if you want more detail.""",
    "trip": """```openui-lang
root = Card([title, form, links])
title = CardHeader("Plan a trip")
form = Form("trip", buttons, [where, pace, extras])
buttons = Buttons([Button("Plan it", @ToAssistant("Plan my trip"), "primary")])
where = FormControl("Where to?", Input("destination", "City or country", "text", {required: true}))
pace = FormControl("Pace", RadioGroup("pace", [RadioItem("Relaxed", "Few stops", "relaxed"), RadioItem("Full", "See a lot", "full")]))
extras = FormControl("Extras", CheckBoxGroup("extras", [CheckBoxItem("Museums", "Indoor days", "museums"), CheckBoxItem("Food", "Markets and tours", "food")]))
links = Buttons([Button("Travel advice", @OpenUrl("https://example.com/advice")), Button("Odd link", @OpenUrl("javascript:alert(1)"))])
```""",
    "charts": """```openui-lang
root = Card([title, tabs])
title = CardHeader("Sales", "Sample data")
tabs = Tabs([TabItem("bar", "Bars", [bars]), TabItem("line", "Line", [line]), TabItem("pie", "Pie", [pie])])
bars = BarChart(["Jan", "Feb", "Mar"], [Series("North", [12, 18, 9]), Series("South", [7, 11, 15])], "grouped", "Month", "Units")
line = LineChart(["Jan", "Feb", "Mar"], [Series("North", [12, 18, 9])])
pie = PieChart(["North", "South"], [39, 33], "donut")
```""",
    "partial": """```openui-lang
root = Card([good, bad, gone])
good = TextContent("This part is fine.")
bad = Bogus("nothing")
```""",
    "broken": """```openui-lang
rooot = Card([
```""",
    "blank": """```openui-lang
root = Card([gone])
```""",
    "nested grid": """```openui-lang
root = Card([title, grid, code])
title = CardHeader("Two regions")
grid = Grid([[h1, c1], [h2, c2], [inner], [t5]], 2)
h1 = TextContent("North", "large-heavy")
c1 = BarChart(["Jan", "Feb"], [Series("North", [12, 18])])
h2 = TextContent("South", "large-heavy")
c2 = BarChart(["Jan", "Feb"], [Series("South", [7, 11])])
inner = Grid([[a], [b], [c]], [1, 1, 2])
a = TextContent("Cell A")
b = TextContent("Cell B")
c = Table([Col("Code", ["one line\\nand another line"])])
t5 = TextContent("The last cell")
code = Grid([[hp, hj], [py, js]], 2)
hp = TextContent("Python", "large-heavy")
hj = TextContent("JavaScript", "large-heavy")
py = CodeBlock("python", \'\'\'def greet(name):
    return f"Hello, {name}!"\'\'\')
js = CodeBlock("javascript", \'\'\'const greet = (name) => `Hello, ${name}!`;\'\'\')
```""",
    "two languages": """```openui-lang
root = Card([title, py, js, note])
title = CardHeader("Same task, two languages", "Greet users, filter, and sum")
py = CodeBlock("python", \'\'\'def greet(name, age):
    return f"{name} is {age} years old"

users = [("Ada", 36), ("Linus", 48)]\'\'\')
js = CodeBlock("javascript", \'\'\'const users = [["Ada", 36], ["Linus", 48]];
console.log("Total age:", users.length);\'\'\')
note = FollowUpBlock([FollowUpItem("Show an async example in both")])
```""",
    "bare": """root = Card([body])
body = TextContent("No fence at all.")""",
    "mislabelled": """```jsx
root = Card([body])
body = TextContent("Wrong label.")
```""",
}
MODELS = ["fake-good", "fake-restart", "fake-empty", "fake-overlap", "fake-hopeless"]
TABLE_THOUGHT = (
    "The user wants a table of fruits. A draft: | Apple | red | and then | Lemon | yellow | and last | Kiwi | green |."
)
TABLE = "| Fruit | Colour |\n|---|---|\n| Apple | red |\n| Lemon | yellow |\n| Kiwi | green |"
CUT_MARK = "It ended with exactly these characters:"


def text_of(content) -> str:
    return content if isinstance(content, str) else " ".join(p.get("text", "") for p in content)


def script_for(prompt: str) -> str:
    for word, reply in OPENUI.items():
        if f"show {word}" in prompt:
            return reply
    if prompt.startswith("show pictures "):  # Followed by paths, separated by |.
        paths = prompt.removeprefix("show pictures ").split("|")
        slides = ", ".join(f'[Image("Picture {i}", "{p}")]' for i, p in enumerate(paths, 1))
        return f"```openui-lang\nroot = Card([Carousel([{slides}])])\n```"
    if "markdown" in prompt:
        return MARKDOWN
    if "count" in prompt:
        return " ".join(str(n) for n in range(1, 301))
    if "story" in prompt:
        return STORY
    return f"You said: {prompt}"


def rewritten(asked: list[str]) -> str:
    """A model that turns "lamp" into "lantern", for the tests of a fork with edits. What the app replaces by itself is "hall", when the instruction says so."""
    system, *said = asked
    if system.startswith("You prepare"):
        texts = re.split(r"^\[(\d+)\] ", said[-1].split("The texts:\n\n", 1)[1], flags=re.M)[1:]
        return json.dumps(
            {
                "words": {"hall": "corridor"} if "hall is a corridor" in said[0] else {},
                "touched": [int(n) for n, t in zip(texts[::2], texts[1::2]) if "lamp" in t.lower()],
                "rules": ["lamp becomes lantern"],
            }
        )
    word = (
        "candle"
        if "say candle" in "".join(said)
        else "torch"
        if "The user wants this differently" in said[-1]
        else "lantern"
        if "lantern" in said[0].split("The rules so far:\n", 1)[1].split("\n\n")[0]
        else "LOST"
    )
    again, out = re.search(r"Give the whole new text (\d+)", said[-1]), []
    for n, text in re.findall(
        r'<text n="(\d+)" who="[^"]*">\n(.*?)\n</text>', "\n".join(said) if again else said[-1], re.S
    ):
        if again and n != again[1]:
            continue
        old = "lantern" if word == "torch" else "lamp"
        if "only once" in text and not again:
            out.append(f'<edit n="{n}"><old>not there</old><new>x</new></edit>')
        elif text.count(old) == 1 and not again:
            out.append(f'<edit n="{n}"><old>{old}</old><new>{word}</new></edit>')
        elif old in text:
            out.append(f'<text n="{n}">\n{text.replace(old, word)}\n</text>')
    return "\n".join(out) + "\n<rule>shade stays shade</rule>" if out else "<same/>"


def full_reply(messages: list[dict]) -> tuple[str, str]:
    user = [m for m in messages if m["role"] == "user" and CUT_MARK not in text_of(m["content"])]
    prompt = text_of(user[-1]["content"]) if user else ""
    if "goal of this chat" in prompt:  # One line of the goal for each turn. The last one stays.
        turns = [t for m in user if "goal of this chat" in (t := text_of(m["content"]))]
        lines = next(t for t in turns if "as the goal of this chat" in t).split("</context>")[-1].strip().split("\n")
        prompt = "summed up" if "Do not start anything new" in prompt else lines[min(len(turns), len(lines)) - 1]
    prompt = re.sub(
        r"<context>.*?</context>\s*|<file .*?</file>\s*|\[Image: .*?\]\s*(\(You cannot see this image\.\)\s*)?",
        "",
        prompt,
        flags=re.S,
    )
    return prompt, script_for(prompt)


def chunk(delta: dict, finish=None) -> str:
    return "data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}) + "\n\n"


async def tool_calls(calls: list[str], thought: str = "", read: int = 42):
    yield chunk({"role": "assistant"})
    if thought:
        yield chunk({"reasoning_content": thought})
    for index, call in enumerate(calls):
        name, _, arguments = call.partition(" ")
        yield chunk(
            {
                "tool_calls": [
                    {"index": index, "id": "same-id", "type": "function", "function": {"name": name, "arguments": ""}}
                ]
            }
        )
        for i in range(0, len(arguments), 7):
            yield chunk({"tool_calls": [{"index": index, "function": {"arguments": arguments[i : i + 7]}}]})
    yield chunk({}, "tool_calls")
    yield "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": read, "completion_tokens": 9}}) + "\n\n"
    yield "data: [DONE]\n\n"


def came_between(message: dict) -> bool:
    """A result of an agent, or what the user wrote during a reply."""
    said = text_of(message.get("content") or "")
    result = said.startswith("<context>\nThe agent “") and said.endswith("</context>")
    return message["role"] == "user" and (result or said.startswith("<context>\nThe user wrote this while"))


async def completions(request: Request):
    body = await request.json()
    AUTH.append(request.headers.get("authorization"))
    request.app.state.requests.append(body)
    # What came in the middle of a reply is no new question.
    body["messages"], sent = [m for m in body["messages"] if not came_between(m)], body["messages"]
    request.app.state.requests[-1] = {**body, "messages": sent}
    messages, model = body["messages"], body["model"]
    prompt, full = full_reply(messages)
    last = messages[-1]

    if "no model" in prompt:
        return JSONResponse({"error": {"message": "No models loaded. Please load a model."}}, status_code=404)
    if "too long" in prompt and "too long for you" not in prompt:
        return JSONResponse({"error": {"message": "The number of tokens exceeds the context length"}}, status_code=400)

    if adding := next(
        (t for m in messages if m["role"] == "user" and (t := re.search(r"add up (\w+)", text_of(m["content"])))), None
    ):
        # Reads a file of numbers piece by piece and adds them up, only from what it was sent.
        notes = next(
            (
                text_of(m["content"])
                for m in reversed(messages)
                if m["role"] == "assistant" and "Total so far" in text_of(m["content"])
            ),
            "",
        )
        results = [text_of(m["content"]) for m in messages if m["role"] == "tool"]
        total = int(re.search(r"Total so far: (\d+)", notes)[1] if notes else 0) + sum(
            int(n) for r in results for n in re.findall(r'"amount": (\d+)', r)
        )
        if "Your context is full in the middle" in text_of(last["content"]):
            full = (
                ""
                if "without notes" in json.dumps(messages)
                else f"## The task\nAdd up all amounts of the file.\n## Carried along\nTotal so far: {total}"
            )
        elif not results or (more := re.search(r"Goes on\. Next: \S+ with .*from_line (\d+)", results[-1])):
            return StreamingResponse(
                tool_calls(
                    [f'library__view_item {{"item": "{adding[1]}", "from_line": {more[1] if results else 1}}}'],
                    read=len(json.dumps(messages, ensure_ascii=False)) // 3,
                ),
                media_type="text/event-stream",
            )
        else:
            full = f"The sum is {total}."
    elif prompt.startswith("call "):
        # "call name {json}". Use " ;; " between calls made together and " >> " between steps. "call loop ..." never ends.
        after = messages[max(i for i, m in enumerate(messages) if m["role"] == "user") + 1 :]
        done = sum(1 for m in after if m.get("tool_calls"))
        spec = prompt.removeprefix("call ")
        thought = (
            "The user wants the words back, so I should call the echo tool with them. " * 5
            if spec.startswith("pondering ")
            else ""
        )
        spec = spec.removeprefix("pondering ")
        steps = [spec.removeprefix("loop ")] * (done + 1) if spec.startswith("loop ") else spec.split(" >> ")
        if done < len(steps):
            return StreamingResponse(tool_calls(steps[done].split(" ;; "), thought), media_type="text/event-stream")
        full = "Tool said: " + " | ".join(text_of(m["content"]) for m in after if m["role"] == "tool")
        full += "".join(
            f" [saw {n} images]" for m in after if isinstance(m["content"], list) and (n := len(m["content"]) - 1)
        )

    if prompt.startswith("write out "):  # A call as text, as a server gives it that does not know the tool.
        full = f"Tool said: {text_of(last['content'])}" if last["role"] == "tool" else prompt.removeprefix("write out ")

    if messages[0]["role"] == "system" and text_of(messages[0]["content"]).startswith(
        ("You prepare the rewriting", "You rewrite the texts")
    ):
        prompt, full = "", rewritten([text_of(m["content"]) for m in messages if m["role"] != "assistant"])
    if messages[0]["role"] == "system" and text_of(messages[0]["content"]).startswith("You check whether the goal"):
        case = json.loads(text_of(messages[-1]["content"]))
        checks = sum(
            text_of(r["messages"][0]["content"]).startswith("You check whether the goal")
            for r in request.app.state.requests
            if r["messages"]
        )
        if "check slowly" in case["goal"]:
            await asyncio.sleep(3)
        found = (
            "impossible"
            if "impossible" in case["goal"]
            else "not_yet"
            if "never enough" in case["goal"] or ("not at once" in case["goal"] and checks % 2)
            else "reached"
        )
        prompt, full = (
            "",
            "I think so"
            if "check badly" in case["goal"]
            else json.dumps({"reason": f"It is {found}.", "verdict": found}),
        )

    if messages[0]["role"] == "system" and text_of(messages[0]["content"]).startswith("You decide whether a tool call"):
        said = " ".join(json.loads(text_of(messages[-1]["content"]))["messages_of_the_user"])
        if "judge slowly" in said:
            await asyncio.sleep(3)
        # The words of the test decide: only "kindly" is a yes.
        prompt, full = (
            "",
            "I think it is fine: true"
            if "judge badly" in said
            else json.dumps(
                {
                    "reason": "You asked for this." if "kindly" in said else "You did not ask for this.",
                    "safe": "kindly" in said,
                }
            ),
        )

    if messages[0]["role"] == "system" and text_of(messages[0]["content"]).startswith("You advise the user"):
        case = json.loads(text_of(messages[-1]["content"]))
        said = " ".join(case["messages_of_the_user"])
        if "judge slowly" in said:
            await asyncio.sleep(3)
        command = str(case["call"].get("command", ""))
        slip = next((line for line in command.splitlines() if "plan.txt;" in line), "")
        prompt, full = (
            "",
            json.dumps(
                {
                    "reason": "The ; ends the path too early, so this deletes plan.txt."
                    if slip
                    else "You asked for this.",
                    "piece": slip or "nowhere in the call",
                    "safe": not slip and "kindly" in said,
                }
            ),
        )

    if messages[0]["role"] == "system" and "The user has a card with several pictures" in text_of(
        messages[0]["content"]
    ):
        wish, key = (
            text_of(messages[-1]["content"]).rsplit("What the user wants: ", 1)[1],
            "instruction" if '"instruction"' in text_of(messages[0]["content"]) else "prompt",
        )
        if "slowly" in wish:
            await asyncio.sleep(3)
        chosen = json.loads(
            re.findall(r"^\d+\. (.+)$", text_of(messages[-1]["content"]), re.M)[
                int(re.findall(r"^Selected: (\d+)", text_of(messages[-1]["content"]), re.M)[0]) - 1
            ]
        )

        def one(colour):
            return {
                "title": f"{colour.capitalize()} bike",
                key: re.sub(r"\b(blue racing car|red bike|red)\b", f"{colour} bike", chosen[key]),
            }

        prompt, full = (
            "",
            "I would rather not."
            if "badly" in wish
            else "Here it is:\n```json\n"
            + json.dumps(
                {
                    "sets": [{"title": "Portrait", "size": "2:3", "preset": "Nothing like it"}]
                    if "portrait" in wish
                    else [one(c) for c in ("yellow", "green") if c in wish]
                }
            )
            + "\n```",
        )

    if prompt.startswith("Write a title"):
        asked = text_of(messages[-3]["content"] if len(messages) > 2 else "")
        full = "" if "untitled" in asked else '**Title:** "A smart name."\n\nmore'

    if messages[0]["role"] == "system" and "You look after the memories" in text_of(messages[0]["content"]):
        told = text_of(messages[-1]["content"])  # A test says itself what the model answers.
        prompt, full = "", told.partition("<user>")[2].partition("</user>")[0].strip()
    if messages[0]["role"] == "system" and "Write a title for it" in text_of(messages[0]["content"]):
        full = "A second name" if "did not like" in prompt else "A fresh name"
    if prompt.startswith("Suggest 3 or 4 short messages") or (
        messages[0]["role"] == "system" and "Suggest 3 or 4" in text_of(messages[0]["content"])
    ):
        full = 'Here are some:\n1. What else can you do?\n2. "Tell me more"\n- Show it as a table\n- tell me more'
    if messages[0]["role"] == "system" and "Suggest 3 or 4 improvements" in text_of(messages[0]["content"]):
        full = f"1. Say it in switch_off too\n2. Make line {prompt.count(chr(10) + '+')} shorter"
    if "Recap:" in (
        asked := prompt
        if prompt.startswith("Write one line that")
        else text_of(messages[0]["content"])
        if messages[0]["role"] == "system"
        else ""
    ):
        full = "**Recap:** The lamp was measured, and its colour is still open.\n" + (
            "What else can you do?\nTell me more" if "Suggest 3" in asked else ""
        )
    if "This chat is getting too long for you" in prompt:
        sent = json.dumps(messages)
        full = (
            ""
            if "no notes please" in sent
            else "## What the user wants\nTo measure the lamp.\n## Facts to keep\nThe lamp is 40 cm tall."
            + (" Kept from before." if "earlier notes" in prompt else "")
        )
    if prompt.startswith("Below is what the assistant was thinking"):
        full = 'Summary: "I worked out what the lamp is for."'
    if prompt.startswith("Below are the steps the assistant took"):
        full = "Echoed the words back."

    system = text_of(messages[0]["content"]) if messages[0]["role"] == "system" else ""
    if system.startswith("You describe files"):
        full = (
            f"Notes on a piece. {len(prompt)}"
            if "is piece" in prompt[:20] or "Below is piece" in prompt
            else (
                "A keeper's log of the red lamp at the harbour, night by night, and what the sea did to it.\nTags: lamp, Harbour, lamp, log"
            )
        )
    if system.startswith("You write one short text for the owner"):
        full = "The harbour and its lamp: logs and notes. " + (
            "Knows the summaries." if "red lamp" in prompt else "Knows only names."
        )

    if prompt.startswith("what do you see"):
        content = last["content"] if isinstance(last["content"], list) else []
        full = f"I see {sum(p['type'] == 'image_url' for p in content)} images."

    partial = None
    if last["role"] == "assistant":
        partial = last["content"]
        behaviour = model
    elif CUT_MARK in text_of(last["content"]):
        partial = messages[-2]["content"]
        behaviour = model if model == "fake-hopeless" else "fake-good"

    text, reasoning, tagged = full, "", ""
    if "without end" in prompt or re.search(
        "ran full while you were|You were stopped in the middle of", asked_last(messages)
    ):
        reasoning, text = without_end(messages, prompt)
    elif "strict table" in prompt:  # As Strata and vLLM: only with this flag it goes on inside the last message.
        if "refuses the flag" in prompt and "continue_final_message" in body:
            return JSONResponse({"error": {"message": "Unknown field continue_final_message"}}, status_code=400)
        reasoning, text = TABLE_THOUGHT, TABLE
        if last["role"] == "assistant" and body.get("continue_final_message"):
            thought = last.get("reasoning_content") or ""
            if last["content"]:
                reasoning, text = "", TABLE.removeprefix(last["content"])
            else:
                reasoning = TABLE_THOUGHT[len(thought) :] if TABLE_THOUGHT.startswith(thought) else " So on it goes."
                if "as plain text" in prompt:  # A server that does not take thoughts apart.
                    reasoning, tagged = "", f"{reasoning}\n</think>\n\n"
    elif partial is not None:
        rest = full[len(partial) :] if full.startswith(partial) else " and that is the end."
        text = {
            "fake-restart": full,
            "fake-empty": "",
            "fake-overlap": partial[-25:] + rest,
            "fake-hopeless": "Certainly! " + full if last["role"] == "user" else full,
        }.get(behaviour, rest)
    elif "marked thoughts" in prompt:
        reasoning = f"First I look.{MARK}\n\nThen I measure.{MARK}{MARK}"
    elif "marked text" in prompt:
        tagged = f"I look at it first.{MARK}\n\n"
    elif "think field" in prompt:
        reasoning = "First I consider the question."
    elif "This chat is getting too long" in prompt and "slow notes" in json.dumps(messages):
        reasoning = "The lamp matters most, and how tall it is."
    elif "long thoughts" in prompt:
        tagged = (
            "<think>"
            + " ".join(
                f"Thought {i}. The lamp turned slowly over the water while the keeper wrote." for i in range(1, 13)
            )
            + "</think>\n\n"
        )
    elif "think tag" in prompt:
        tagged = "<think>Tagged thoughts here.</think>\n\n"
    elif "think bare" in prompt:
        tagged = "Bare thoughts here.\n</think>\n\n"

    # The notes first: a pinned message is quoted in what asks for them, so "slow" can be in there too.
    delay = (
        0.12
        if "This chat is getting too long" in prompt and "slow notes" in json.dumps(messages)
        else 0.05
        if "slow" in prompt
        else 0.001
    )
    limit = body.get("max_tokens") if partial is None else None

    state = request.app.state

    async def stream():
        state.active += 1
        state.most_active = max(state.most_active, state.active)
        try:
            async for piece in reply():
                yield piece
        finally:
            state.active -= 1

    async def reply():
        if "hold on" in prompt:  # Like a long prompt that has to be read first.
            await asyncio.sleep(3)
        yield chunk({"role": "assistant"})
        for i in range(0, len(reasoning), 6):
            if len(reasoning) > 5000:
                if i % 600 == 0:
                    yield chunk({"reasoning_content": reasoning[i : i + 600]})
                continue
            yield chunk({"reasoning_content": reasoning[i : i + 6]})
            if "slow strict" in prompt:
                await asyncio.sleep(delay)
        out = tagged + text
        step = (
            500
            if len(out) > 20_000
            else 5
            if len(prompt) < 500 or delay == 0.12 or system.startswith("You describe files")
            else 500
        )  # Long echoes need not take long.
        pieces = [out[i : i + step] for i in range(0, len(out), step)]
        finish = "stop"
        for n, piece in enumerate(pieces):
            if "drop" in prompt and partial is None and n == 12:
                raise RuntimeError("scripted dropped connection")
            if limit and n >= limit:
                finish = "length"
                break
            yield chunk({"content": piece})
            await asyncio.sleep(delay)
        yield chunk(
            {},
            "length" if len(reasoning) + len(out) > 20_000 and "of the long list" in reasoning + out[:40] else finish,
        )
        usage = {
            "prompt_tokens": max(42, len(re.sub(r"base64,[^\"]+", "", json.dumps(messages))) // 4),
            "completion_tokens": len(pieces),
        }
        yield "data: " + json.dumps({"choices": [], "usage": usage}) + "\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream")


LOADED = {name: {"context_length": 8192} for name in MODELS}  # Tests that change it put it back.


async def load(request: Request):
    body = await request.json()
    request.app.state.changes.append(("load", body))
    if body["model"] == "fake-hopeless":
        return JSONResponse({"error": {"message": "Not enough memory"}}, status_code=500)
    await asyncio.sleep(0.6)
    LOADED[body["model"]] = {
        "context_length": 4096,
        **{k: v for k, v in body.items() if k not in ("model", "echo_load_config")},
    }
    return JSONResponse(
        {
            "type": "llm",
            "instance_id": body["model"],
            "load_time_seconds": 0.6,
            "status": "loaded",
            "load_config": LOADED[body["model"]],
        }
    )


async def unload(request: Request):
    body = await request.json()
    request.app.state.changes.append(("unload", body))
    LOADED.pop(body["instance_id"], None)
    return JSONResponse({"instance_id": body["instance_id"]})


async def native_models(request: Request):
    return JSONResponse(
        {
            "models": [
                {
                    "type": "llm",
                    "key": name,
                    "display_name": name.replace("-", " ").title(),
                    "loaded_instances": [{"id": name, "config": LOADED[name]}] if name in LOADED else [],
                    "size_bytes": 4_000_000_000,
                    "quantization": {"name": "Q4_K_S"},
                    "max_context_length": 32768,
                    "capabilities": {
                        "vision": True,
                        "trained_for_tool_use": True,
                        "reasoning": {"allowed_options": ["on"] if name == "fake-restart" else ["off", "on"]},
                    },
                }
                for name in MODELS
            ]
            + [{"type": "embedding", "key": "embed", "display_name": "Embed", "loaded_instances": []}]
        }
    )


async def models(request: Request):
    return JSONResponse({"data": [{"id": name, "object": "model"} for name in MODELS]})


async def system_one(request: Request):
    """The API of Jev. Each answer is taken from the front of `answers`: how sure it is, or a status."""
    state = request.app.state
    state.judged.append((await request.json(), request.headers.get("authorization")))
    answer = state.answers.pop(0) if state.answers else 0.95
    if isinstance(answer, int):
        return JSONResponse({"error": {"message": "no"}}, status_code=answer)
    return JSONResponse(
        {
            "model": "jev-1.16.0",
            "answers": answer
            if isinstance(answer, dict)
            else {
                "clearly_safe": {"type": "noul", "noul": answer},
                "concern": {"type": "choice", "choice": "beyond_request", "confidence": 0.8},
            },
        }
    )


def asked_last(messages: list[dict]) -> str:
    return next((text_of(m["content"]) for m in reversed(messages) if m["role"] == "user"), "")


def without_end(messages: list[dict], prompt: str) -> tuple[str, str]:
    """Thinks or writes more than fits, until notes made room. Then it goes on from what it was sent."""
    said = [text_of(m["content"]) for m in messages]
    if "ran full while you were" in prompt:
        return "", "" if any("no notes" in s for s in said) else "## Carried along\nThe total so far is 4,120."
    stopped = [s for s in said if "You were stopped in the middle of" in s]
    endless = any("again and again" in s for s in said)
    if stopped and not endless:
        if "of a thought" in stopped[-1]:
            return "I take the total of 4,120 up again.", "The answer without end is 4,200."
        return "", " and so the list ends."
    begins = 2000 * len(stopped) + 1
    words = " ".join(f"Item {n} of the long list." for n in range(begins, begins + 1500))
    return (words, "") if any("thought without end" in s for s in said) else ("", words)


def create_fake() -> Starlette:
    app = Starlette(
        routes=[
            Route("/api/v1/models", native_models),
            Route("/api/v1/models/load", load, methods=["POST"]),
            Route("/api/v1/models/unload", unload, methods=["POST"]),
            Route("/v1/models", models),
            Route("/v1/chat/completions", completions, methods=["POST"]),
            Route("/v1/systemone", system_one, methods=["POST"]),
        ]
    )
    app.state.judged, app.state.answers = [], []
    app.state.requests = []
    app.state.changes = []
    app.state.active = app.state.most_active = 0
    return app


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 12340
    print(f"Fake LM Studio on http://127.0.0.1:{port}/v1")
    uvicorn.run(create_fake(), host="127.0.0.1", port=port, log_level="warning")
