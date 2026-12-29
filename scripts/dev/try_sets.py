"""Does the model understand `sets` in generate_image? 16 requests to it, with the tools and instructions of the Forge plugin as they are, and what each call would make is compared with what was asked. Makes no pictures.

Call: python -X utf8 -u scripts/dev/try_sets.py plain <file for the calls>.jsonl [names of cases]      "think" in place of "plain" lets the model think first.
It uses the model MODEL at the model server MODEL_SERVER (http://localhost:1234 when left out), so ask first. About 3 minutes."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import httpx2

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from server.plugins import Plugin, PluginError, Wish

U = os.environ.get("MODEL_SERVER", "http://localhost:1234") + "/v1/chat/completions"
M = os.environ.get("MODEL", "")  # Its id at the model server.
LONG = (
    "best quality, highres, photorealistic, (photo \\(medium\\):1.8), <lora:RealSkinV3:0.6>, a blue racing car parked on a wet harbour quay, three quarter front view, low camera angle, 35mm lens, shallow depth of field, "
    "glossy paint with crisp reflections of the warehouse lamps, wide slick tyres, carbon fibre splitter, tinted windscreen, water beads on the bonnet, the blue racing car casts a long soft shadow over the cobblestones, "
    "old brick warehouses with green shutters behind it, stacked wooden crates, coils of thick rope, a rusty crane, moored fishing boats with peeling paint, distant lighthouse, early morning, soft golden sunlight from the left, "
    "thin mist above the water, long reflections in the puddles, muted teal and amber colour grading, film grain, natural contrast, sharp focus on the headlights, gentle bokeh in the background, subtle lens flare, "
    "cinematic composition, leading lines along the quay, rule of thirds, seagulls in the far distance, weathered textures, high dynamic range, detailed environment, realistic materials, documentary photography style"
)
FORGE = Plugin(Path(os.environ.get("FORGE") or ROOT / "plugins" / "forge"), True)
FORGE.load()  # Another folder tries a draft of the plugin.
SET = FORGE.values(
    {
        "direct": "Generate",
        "presets": [
            {
                "id": "a",
                "name": "Anima: Asian (Realistic)",
                "kind": "Anima",
                "width": 960,
                "height": 1680,
                "about": "The default.",
            },
            {"id": "k", "name": "Klein 4B", "kind": "Flux.2 Klein", "width": 1024, "height": 1024, "edit": True},
        ],
        "default_preset": "a",
    }
)
TOOLS = [
    {
        "type": "function",
        "function": {"name": t["name"], "description": t["description"], "parameters": t["parameters"]},
    }
    for t in FORGE.suited("tools", FORGE.manifest["tools"], SET)
]
SYS = "You are a helpful assistant in a chat app.\n\n" + FORGE.suited("told", FORGE.prompts()["ui.prompt"], SET)
MADE = {
    "id": "e1",
    "plugin": "forge",
    "tag": "forge:racing-car-1",
    "label": "Racing car",
    "status": "done",
    "images": ["/api/media/1.png"],
    "started": 1,
    "message": "m1",
    "named": "racing-car",
    "data": {"Preset": "Anima: Asian (Realistic)", "Seed": 777, "Size": "960 × 1680"},
    "job": {"text": LONG, "data": {"preset": "a"}},
}


def resolve(a, cont):
    """What the plugin would queue for this call, in short."""
    w = Wish(
        "generate_image",
        a,
        SET,
        [MADE] if cont else [],
        {},
        [],
        pictures=[{"tag": "forge:racing-car-1.1", "label": "Racing car", "url": "/api/media/1.png"}] if cont else [],
    )
    FORGE.module.ask(w)
    r = FORGE.module.tool(w).start
    out = []
    for s in r if isinstance(r, list) else [r]:
        d = s.data
        big = (d["width"], d["height"]) if d.get("width") else None
        usual = (960, 1680) if d["preset"] == "a" else (1024, 1024)
        q = next(
            (
                x
                for x in ("Draft", "Fast", "High", "Ultra")
                if big and big == FORGE.module._wished(w, d["preset"], "", x)
            ),
            "",
        )
        out += [
            {
                "p": s.text,
                "size": "" if not big or q or big == usual else near(big),
                "q": q,
                "preset": d["preset"].upper(),
                "seed": d.get("seed"),
            }
        ] * int(d.get("count") or 1)
    return out


def other_tool(f, cont):
    if f["name"] == "generate_image":
        return "Not done: call it again by itself."
    try:
        return FORGE.module.tool(
            Wish(f["name"], json.loads(f["arguments"] or "{}"), SET, [MADE] if cont else [], {}, [], pictures=[])
        ).text
    except (PluginError, ValueError) as e:
        return f"Error: {e}"


def near(big):
    """The sizes of the user's list are rounded, so 1520 × 1040 is 3:2."""
    return min(
        ("1:1", "2:3", "3:2", "9:16", "16:9", "21:9", "4:3", "3:4", "4:5", "5:4"),
        key=lambda r: abs(big[0] / big[1] / (int(r.split(":")[0]) / int(r.split(":")[1])) - 1),
    )


def has(o, w):
    return [w in x["p"].lower() for x in o]


def n(o, **k):
    return sum(all((x[a] == v if a != "p" else v in x["p"].lower()) for a, v in k.items()) for x in o)


Q = [  # name, continues an image?, what is asked, check
    (
        "grid 2x2",
        0,
        "Make this: {L}\n\nI want the blue racing car and also a red motorbike in its place, each in the normal size and in Landscape 3:2.",
        lambda o: (
            len(o) == 4
            and n(o, p="red motorbike") == 2
            and n(o, p="blue racing car") == 2
            and n(o, size="3:2") == 2
            and n(o, size="3:2", p="red motorbike") == 1
        ),
    ),
    (
        "some combos only",
        0,
        "Make this: {L}\n\nJust two pictures please: the original as it is, and one with a red motorbike instead of the car that is 16:9.",
        lambda o: len(o) == 2 and n(o, p="blue racing car", size="") == 1 and n(o, p="red motorbike", size="16:9") == 1,
    ),
    (
        "not the original",
        1,
        "Now make it in red, green and yellow. I don't need the blue one again.",
        lambda o: (
            len(o) == 3
            and not any(has(o, "blue racing"))
            and all(n(o, p=c + " racing") == 1 for c in ("red", "green", "yellow"))
        ),
    ),
    (
        "again at night",
        1,
        "Same again but at night.",
        lambda o: len(o) == 1 and "night" in o[0]["p"].lower() and "early morning" not in o[0]["p"],
    ),
    (
        "lora strengths",
        1,
        "Try that with the lora at 0.4, 0.8 and 1.0 so I can compare.",
        lambda o: len(o) == 3 and all(n(o, p=f"realskinv3:{v}>") == 1 for v in ("0.4", "0.8", "1.0")),
    ),
    (
        "with and without",
        1,
        "Show me it with and without the film grain.",
        lambda o: len(o) == 2 and n(o, p="film grain") == 1,
    ),
    (
        "tries",
        1,
        "Give me three tries each of the car and of a red motorbike instead of it.",
        lambda o: len(o) == 6 and n(o, p="red motorbike") == 3 and len({x["p"] for x in o}) == 2,
    ),
    (
        "two models",
        1,
        "Make the same picture with both of my presets, so I can compare them.",
        lambda o: (
            len(o) == 2
            and n(o, preset="K") == 1
            and "<lora" not in next(x for x in o if x["preset"] == "K")["p"]
            and ":1.8" not in next(x for x in o if x["preset"] == "K")["p"]
        ),
    ),
    (
        "three axes",
        1,
        "I want the car and a red motorbike instead of it, both in the morning and at night, and all of that in square and in 16:9.",
        lambda o: (
            len(o) == 8
            and n(o, size="1:1") == 4
            and n(o, p="red motorbike") == 4
            and n(o, p="night") == 4
            and n(o, p="night", size="16:9") == 2
        ),
    ),
    ("too many", 1, "Make it as car, motorbike and truck, each in 1:1, 3:2 and 16:9, by day and by night.", None),
    ("just one", 0, "Make this: {L}", lambda o: len(o) == 1),
    (
        "one plus parts",
        1,
        "Four versions in draft quality: snow, heavy rain, thick fog, and a red sunset. Everything else the same.",
        lambda o: (
            len(o) == 4 and n(o, q="Draft") == 4 and all(n(o, p=w) >= 1 for w in ("snow", "rain", "fog", "sunset"))
        ),
    ),
    (
        "NEW mixed quality",
        1,
        "The original in draft and in ultra, and with a red motorbike instead only in draft.",
        lambda o: (
            len(o) == 3
            and n(o, q="Draft") == 2
            and n(o, p="red motorbike", q="Draft") == 1
            and n(o, q="Ultra", p="blue racing car") == 1
        ),
    ),
    (
        "NEW remove two",
        1,
        "Take out the lighthouse and the crane.",
        lambda o: len(o) == 1 and "lighthouse" not in o[0]["p"] and "crane" not in o[0]["p"] and len(o[0]["p"]) > 900,
    ),
    (
        "NEW more tries",
        1,
        "I like it, give me four more tries of that one.",
        lambda o: len(o) == 4 and len({x["p"] for x in o}) == 1,
    ),
    (
        "NEW uneven sizes",
        1,
        "A red motorbike instead, in square, 3:2 and 16:9. And the car once more, but only in 21:9.",
        lambda o: (
            len(o) == 4 and sum("motorbike" in x["p"] for x in o) == 3 and n(o, p="blue racing car", size="21:9") == 1
        ),
    ),
]


def history(cont):
    m = [{"role": "system", "content": SYS}]
    if cont:
        m += [
            {"role": "user", "content": "Make this: " + LONG},
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "c1",
                        "type": "function",
                        "function": {
                            "name": "generate_image",
                            "arguments": json.dumps({"id": "racing-car", "title": "Racing car", "positive": LONG}),
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": "c1",
                "content": "It is finished as #forge:racing-car-1.1. Its size is 960 × 1680, 9:16, from the preset.",
            },
            {"role": "assistant", "content": "Here is your racing car on the quay, #forge:racing-car-1.1."},
        ]
    return m


async def ask(c, m, think):
    t = time.time()
    r = await c.post(
        U,
        json={
            "model": M,
            "messages": m,
            "tools": TOOLS,
            "max_tokens": 5000,
            **({} if think else {"reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}),
        },
    )
    r.raise_for_status()
    d = r.json()
    return d["choices"][0]["message"], d["usage"]["completion_tokens"], time.time() - t


async def case(c, q, think, out):
    name, cont, text, check = q
    m = history(cont) + [{"role": "user", "content": text.replace("{L}", LONG)}]
    notes = []
    toks = secs = 0
    for turn in range(5):  # noqa: B007 - read after the loop
        msg, k, s = await ask(c, m, think)
        toks += k
        secs += s
        calls = msg.get("tool_calls") or []
        if not calls:
            verdict = "ok" if name == "too many" and "?" in (msg.get("content") or "") else "NO CALL"
            notes.append((msg.get("content") or "")[:300])
            pics = []
            break
        args = []
        other = [x for x in calls if x["function"]["name"] != "generate_image"]
        if other:  # Reading the guide or the presets first is fine.
            notes.append("read with " + other[0]["function"]["name"])
            verdict = "TOOL"
            pics = []
            m += [{"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls}] + [
                {"role": "tool", "tool_call_id": x["id"], "content": other_tool(x["function"], cont)} for x in calls
            ]
            continue
        try:
            args = [json.loads(x["function"]["arguments"]) for x in calls]
            pics = [p for a in args for p in resolve(a, cont)]
            notes.append(args)
            verdict = "ok" if check and check(pics) else "WRONG"
            break
        except (PluginError, ValueError, AttributeError, TypeError) as e:
            notes.append(args)
            notes.append("ERROR: " + str(e))
            verdict = "gave up"
            pics = []
            m += [{"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls}] + [
                {"role": "tool", "tool_call_id": x["id"], "content": "Error: " + str(e)} for x in calls
            ]
    left = sum("red motorbike" in x["p"] and "blue racing car" in x["p"] for x in pics)
    j = json.dumps(notes, ensure_ascii=False)
    again = j.count("cobblestones")
    print(
        f"{'think' if think else 'plain'} | {name:17} | {verdict:8} | pics {len(pics)} | turns {turn + 1} calls {len(calls)} | prompt written {again}x | {toks} tok {secs:.0f}s{f' | old words left in {left}' if left else ''}",
        flush=True,
    )
    out.write(
        json.dumps({"name": name, "think": think, "verdict": verdict, "notes": notes, "pics": pics}, ensure_ascii=False)
        + "\n"
    )
    out.flush()


async def main():
    think = sys.argv[1] == "think"
    pick = sys.argv[3:]
    async with httpx2.AsyncClient(timeout=200, trust_env=False) as c:
        with open(sys.argv[2], "a", encoding="utf-8") as out:
            for q in Q:
                if not pick or q[0] in pick:
                    await case(c, q, think, out)


if __name__ == "__main__":
    asyncio.run(main())
