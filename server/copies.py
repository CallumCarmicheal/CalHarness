"""A copy of a chat for others to read: only what its owner chose to show is in it. Used for shared links, and for the HTML and PDF files.

What is left out is left out here, on the server. The page never gets it, so it cannot be found there either."""

from __future__ import annotations

import base64
import html
import json
import re
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import unquote

from . import media, store, summaries, tags
from .images import Refused, find_image

WORK = ("batched", "each")
THINKING = ("full", "summary", "none")
TOOLS = ("full", "summaries", "none")
START = {
    "work": "batched",
    "line": False,
    "thinking": "full",
    "tools": "full",
    "notes": True,
    "versions": False,
    "raw": False,
    "agents": False,
}
TOOL_KEYS = (
    "type",
    "call_id",
    "name",
    "args",
    "input",
    "raw",
    "server",
    "tool",
    "status",
    "result",
    "full_length",
    "seconds",
    "images",
)
PICTURE = re.compile(
    r"""(?:file:/{2,3}|\b[a-z]:(?:/|\\{1,2}))[^\n"'<>|*?`]{1,400}?\.(?:png|jpe?g|gif|webp|avif|bmp)\b""", re.I
)


def options(given: Any) -> dict[str, Any]:
    given = given if isinstance(given, dict) else {}
    if given.get("tools") == "summary":  # Links from before there were batches.
        given = {**given, "tools": "full", "work": "batched", "line": True}
    if isinstance(given.get("thinking"), bool):
        given = {**given, "thinking": "full" if given["thinking"] else "none"}
    for key, of in (("work", WORK), ("thinking", THINKING), ("tools", TOOLS)):
        if given.get(key, START[key]) not in of:
            raise store.Invalid(f"{key} is one of {', '.join(of)}")
    return {k: given.get(k, v) if isinstance(v, str) else bool(given.get(k, v)) for k, v in START.items()}


def _question(p: dict) -> bool:
    """What the model asked, and what the user said, is part of the conversation."""
    return p.get("server") == "user" and p.get("tool") == "ask_user" and p["status"] != "error"


def _agent(p: dict, o: dict) -> dict[str, Any]:
    """Which of the agents in this copy the call started. It has a name of its own there, not its id."""
    at = (p.get("data") or {}).get("chat") or {}
    ref = o.get("refs", {}).get(at.get("id"))
    return {"chat": {"id": ref, "title": at.get("title", ""), "agent": True}} if ref else {}


def _tool(p: dict, o: dict) -> dict[str, Any]:
    out = {k: p[k] for k in TOOL_KEYS if k in p}
    if data := {k: v for k, v in (p.get("data") or {}).items() if k in ("steps", "diff", "path")} | _agent(p, o):
        out["data"] = data
    if o["raw"] and "original" in p:
        out["original"] = p["original"]
    return out


def _brief(p: dict, o: dict) -> dict[str, Any]:
    out = {k: p[k] for k in ("type", "call_id", "name", "server", "tool", "status", "seconds") if k in p}
    return {
        **out,
        "args": {},
        "brief": True,
        **({"data": agent} if (agent := _agent(p, o)) else {}),
        **({"images": _made([p])} if _made([p]) else {}),
    }


def _made(run: list[dict]) -> list[str]:
    """Pictures a tool made are part of the answer. Those the model only looked at are not."""
    return [
        u
        for p in run
        if p["type"] == "tool" and not str(p.get("tool")).startswith("view_image")
        for u in p.get("images") or []
    ]


def _thought(p: dict, o: dict) -> dict[str, Any]:
    if o["thinking"] == "full":
        return {k: p[k] for k in ("type", "text", "seconds", "summary") if k in p}
    return {"type": "reasoning", "text": "", "brief": True, **{k: p[k] for k in ("seconds", "summary") if k in p}}


def _line(run: list[dict], tools: list[dict], o: dict, said: str) -> list[dict]:
    """A batch as nothing but its summary."""
    if not tools:
        text = " ".join(p["summary"] for p in run if p.get("summary"))
        return (
            [{"type": "worked", "text": text, "images": [], "thought": sum(p.get("seconds") or 0 for p in run)}]
            if o["thinking"] != "none"
            else []
        )
    names = list(dict.fromkeys(str(t.get("tool") or t["name"]) for t in tools))
    return [{"type": "worked", "text": said or f"Used {', '.join(names)}", "images": _made(run)}]


def _steps(run: list[dict], o: dict, said: str) -> list[dict]:
    tools = [p for p in run if p["type"] == "tool"]
    if o["work"] == "batched" and o["line"]:
        return _line(run, tools, o, said)
    out: list[dict] = []
    for p in run:
        if p["type"] == "reasoning":
            if o["thinking"] != "none":
                out.append(_thought(p, o))
        elif o["tools"] == "full":
            out.append(_tool(p, o))
        elif o["tools"] == "summaries":
            out.append(_brief(p, o))
        elif p is tools[0] and _made(run):
            out.append({"type": "worked", "text": "", "images": _made(run)})
    if said and out and o["tools"] != "none" and o["work"] == "batched":
        out[0]["worked"] = {"text": said, "steps": len(out)}
    return out


def _parts(parts: list[dict], o: dict, names: dict[str, str]) -> list[dict]:
    out, run, parts = [], [], store.settle(parts)
    # What was summed up can go on after a question. Then the summary stands at the first part of it.
    said = {
        id(parts[a]): parts[a]["worked"]["text"]
        for a, b in summaries.runs(parts)
        if (parts[a].get("worked") or {}).get("steps") == b - a
    }
    for p in [*parts, None]:
        if p and (p["type"] == "reasoning" or p["type"] == "tool" and not _question(p)):
            run.append(p)
            continue
        if run:
            out += _steps(run, o, said.get(id(run[0]), ""))
            run = []
        if not p:
            break
        if p["type"] == "tool":
            out.append({**_tool(p, o), **{k: p[k] for k in ("ask", "answers", "late") if k in p}})
        elif p["type"] == "text":
            out.append({"type": "text", "text": tags.readable(p["text"], names)})
        elif p.get("said"):
            out.append({k: p[k] for k in ("type", "said", "given")} | {"text": tags.readable(p["text"], names)})
        elif p.get("named") and p["type"] != "context":
            if o["raw"]:
                out.append({k: p[k] for k in ("type", "url", "name", "text", "named") if k in p})
        elif p["type"] == "image":
            if not p.get("given"):  # It stands where it was made.
                out.append({k: p[k] for k in ("type", "url", "name") if k in p})
        elif p["type"] == "file":
            out.append(
                {"type": "file", "name": p["name"], "text": p["text"], "size": len(p["text"])}
                if o["raw"]
                else {"type": "file", "name": p["name"], "text": "", "size": p.get("size") or len(p["text"])}
            )
        elif p["type"] == "context" and o["raw"]:
            out.append(
                {
                    **{k: p[k] for k in ("type", "text", "title", "at", "quiet") if k in p},
                    **(
                        {"about": {k: p["about"][k] for k in ("message", "title", "text", "card") if k in p["about"]}}
                        if p.get("about")
                        else {}
                    ),
                }
            )
    return out


def _message(m: dict, o: dict, names: dict[str, str]) -> dict[str, Any]:
    usage = (
        {
            k: m["usage"].get(k)
            for k in ("prompt_tokens", "completion_tokens", "estimated", "tokens_per_second", "finish_reason")
        }
        if m["usage"]
        else None
    )
    extras = [
        {
            "id": e["id"],
            "plugin": "",
            "status": "done",
            "shared": True,
            **{
                k: e[k]
                for k in (
                    "title",
                    "label",
                    "note",
                    "images",
                    "partial",
                    "stopped",
                    *(("data", "seconds") if o["raw"] else ()),
                )
                if k in e
            },
        }
        for e in m["extras"] or []
        if tags.usable(e)
    ]
    notes = (
        {
            **{k: m["compact"].get(k) for k in ("model", "at", "auto", "edited", "messages", "before", "after")},
            "text": tags.readable(m["compact"]["text"], names),
        }
        if m["compact"] and o["notes"]
        else None
    )
    return {
        **{k: m[k] for k in ("id", "parent_id", "role", "model", "created_at")},
        "chat_id": "",
        "status": "stopped" if m["status"] == "streaming" else m["status"],
        "error": m["error"],
        "parts": _parts(m["parts"], o, names),
        "usage": usage,
        "extras": extras or None,
        "undo": None,
        "suggestions": None,
        "compact": notes,
        "pinned": False,
        "form_state": None,
    }


def plain(path: str) -> str:
    """One way to write a path, also in `localImages.ts`."""
    path = path.replace("\\\\", "\\")
    if path.lower().startswith("file:"):
        path = unquote(re.sub(r"^file:/{2,3}(localhost/)?", "", path, flags=re.I))
    return path.replace("\\", "/").lower()


def make(
    chat: dict,
    messages: list[dict],
    path: list[dict],
    o: dict,
    scrub: Callable[[str], str],
    agents: Sequence[tuple[dict, list[dict], list[dict]]] = (),
) -> dict[str, Any]:
    """`media` and `pictures` are what it names. Whoever calls this keeps only those its owner may show."""
    within = {**o, "refs": {a["id"]: f"agent-{n}" for n, (a, _, _) in enumerate(agents, 1)}}

    def shown(messages: list[dict], path: list[dict]) -> list[dict]:
        names = tags.titles(messages)
        return [_message(m, within, names) for m in (messages if o["versions"] else path)]

    def walk(value: Any) -> Any:
        return (
            scrub(value)
            if isinstance(value, str)
            else [walk(v) for v in value]
            if isinstance(value, list)
            else {k: walk(v) for k, v in value.items()}
            if isinstance(value, dict)
            else value
        )

    body = walk(
        {
            "title": chat["title"],
            "messages": shown(messages, path),
            "agents": [
                {
                    "id": within["refs"][a["id"]],
                    "title": a["title"],
                    "messages": shown(all_, its),
                    "leaf": a["active_leaf_id"],
                }
                for a, all_, its in agents
            ],
        }
    )
    texts = [
        p["text"]
        for m in [*body["messages"], *(m for a in body["agents"] for m in a["messages"])]
        for p in m["parts"]
        if p["type"] == "text"
    ]
    return {
        **body,
        "leaf": chat["active_leaf_id"],
        "options": o,
        "at": store.now(),
        "media": sorted(media.names_in(json.dumps(body))),
        "pictures": list(dict.fromkeys(hit[0] for t in texts for hit in PICTURE.finditer(t))),
    }


def allowed(pictures: list[str], folders: list[str]) -> list[str]:
    """Those pictures of this computer that are there, in folders its owner may show pictures from."""
    out = []
    for path in pictures[:500]:
        try:
            find_image(real(path), folders)
            out.append(path)
        except Refused:
            pass
    return out


def real(path: str) -> str:
    path = path.replace("\\\\", "\\")
    return (
        unquote(re.sub(r"^file:/{2,3}(localhost/)?", "", path, flags=re.I))
        if path.lower().startswith("file:")
        else path
    )


def _data(path: Path, kind: str) -> str:
    return f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"


def to_html(template: str, copy: dict, folder: Path, folders: list[str], look: Any, remote: bool) -> str:
    """One file with everything in it: the page, the chat and its pictures. It loads nothing from anywhere, unless pictures from the web are allowed."""
    given: dict[str, str] = {}
    for name in copy["media"]:
        if found := media.find(folder, name):
            given[f"/api/media/{name}"] = _data(*found)
    for path in copy["pictures"]:
        try:
            given[plain(path)] = _data(*find_image(real(path), folders))
        except (Refused, OSError):
            pass
    data = json.dumps(
        {
            **{k: v for k, v in copy.items() if k not in ("media", "pictures")},
            "kind": "chat",
            "given": given,
            "look": look,
        },
        ensure_ascii=False,
    ).replace("<", "\\u003c")
    out = template.replace("<title>CalHarness</title>", f"<title>{html.escape(copy['title'])}</title>", 1)
    if remote:
        out = out.replace("img-src data: blob:", "img-src data: blob: https: http:", 1)
    head, found, rest = out.partition("__COPY__")
    if not found:
        raise RuntimeError("web/dist/copy.html has no place for the chat")
    return head + data + rest
