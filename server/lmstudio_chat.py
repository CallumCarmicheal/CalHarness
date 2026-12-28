"""Reads a conversation file of LM Studio (*.conversation.json) and gives it the shape of our own export.

LM Studio keeps one line of messages, each with its versions. Ours is a tree, so what follows belongs to the version that was selected.
The result goes through transfer.read_file like any other file, which checks everything again.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

from .marks import blocks

# Only for LM Studio itself: how it named the chat, and its own question whether a tool may run.
SILENT = {"debugInfoBlock", "requestConfirmToolCall", "toolStatus"}
SHOWN = 4000  # Characters of something we do not know.
SAMPLING = {
    "temperature": "temperature",
    "topPSampling": "top_p",
    "topKSampling": "top_k",
    "minPSampling": "min_p",
    "repeatPenalty": "repeat_penalty",
}


def is_one(data: dict[str, Any]) -> bool:
    messages = data.get("messages")
    return (
        "format" not in data
        and isinstance(messages, list)
        and all(isinstance(m, dict) and isinstance(m.get("versions"), list) for m in messages)
    )


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _list(value: Any) -> list[dict[str, Any]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


def _name(item: dict[str, Any]) -> str:
    return next((v for k in ("name", "fileName", "fileIdentifier") if (v := _str(item.get(k)))), "unnamed")[:200]


class _Reader:
    def __init__(self) -> None:
        self.missing: Counter[str] = Counter()  # What could not be loaded, by kind.

    def _unknown(self, item: dict[str, Any]) -> dict[str, str]:
        """Shown as it is, so that nothing is lost without a word."""
        kind = _str(item.get("type")) or "unnamed"
        self.missing[f"part of a kind CalHarness does not know ({kind[:60]})"] += 1
        text = json.dumps(item, ensure_ascii=False, indent=1)
        fence = "`" * max(4, 1 + max((len(run) for run in re.findall("`+", text)), default=0))
        return {
            "type": "text",
            "text": f"*From LM Studio: {kind[:60]}*\n\n{fence}json\n{text[:SHOWN]}{'…' if len(text) > SHOWN else ''}\n{fence}",
        }

    def _plain(self, item: dict[str, Any]) -> dict[str, str]:
        if item.get("type") == "text":
            return {"type": "text", "text": _str(item.get("text"))}
        if item.get("type") in ("file", "image"):
            # The conversation only names it. LM Studio keeps the file somewhere else.
            self.missing["file"] += 1
            return {"type": "text", "text": f"[File that was not in the conversation: {_name(item)}]"}
        return self._unknown(item)

    def question(self, version: dict[str, Any]) -> list[dict[str, Any]]:
        content = _list(version.get("content")) or [
            c for s in _list(version.get("steps")) for c in _list(s.get("content"))
        ]
        return [self._plain(c) for c in content]

    def _result(self, content: Any) -> str:
        """Text, or the list of MCP parts written as JSON."""
        try:
            items = json.loads(content) if isinstance(content, str) else content
        except ValueError:
            return content
        if isinstance(items, list) and items and all(isinstance(i, dict) and "type" in i for i in items):
            return "\n".join(_str(i.get("text")) if i["type"] == "text" else f"[{i['type']}]" for i in items)
        return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)

    def reply(self, version: dict[str, Any], id: str) -> dict[str, Any]:
        """The parts, model, numbers and status of one version of a reply."""
        steps = _list(version.get("steps"))
        parts: list[dict[str, Any]] = []
        calls: dict[Any, dict[str, Any]] = {}
        round_, answered, info = 1, False, {}
        for item in _list(version.get("content")):  # A reply without steps.
            parts.append(self._plain(item))
        for step in steps:
            kind, style = step.get("type"), _dict(step.get("style"))
            if kind in SILENT:
                continue
            if kind != "contentBlock":
                parts.append(self._unknown(step))
                continue
            info = _dict(step.get("genInfo")) or info
            for item in _list(step.get("content")):
                if item.get("type") == "toolCallRequest":
                    if answered:
                        round_, answered = round_ + 1, False
                    calls[item.get("callId")] = call = self._call(item, round_, f"lm-{id}-{len(calls)}")
                    parts.append(call)
                elif item.get("type") == "toolCallResult" and item.get("callId") in calls:
                    calls[item["callId"]].update(result=self._result(item.get("content")), status="done")
                    answered = True
                elif item.get("type") == "text" and style.get("type") == "thinking":
                    seconds = re.search(r"([\d.]+) seconds", _str(style.get("title")))
                    found = [{"type": k, "text": t} for k, t in blocks("reasoning", _str(item.get("text")))]
                    if found and seconds and seconds[1].count(".") < 2:
                        found[-1]["seconds"] = float(seconds[1])  # It is known for all of them together.
                    parts += found
                elif item.get("type") == "text":
                    parts += [{"type": k, "text": t} for k, t in blocks("text", _str(item.get("text")))]
                else:
                    parts.append(self._plain(item))
        for step in steps:
            self._outcome(step, calls)
        stats = _dict(info.get("stats"))
        numbers = {
            "prompt_tokens": stats.get("promptTokensCount"),
            "completion_tokens": stats.get("predictedTokensCount"),
            "tokens_per_second": stats.get("tokensPerSecond"),
        }
        usage = {
            k: round(v, 1) if k == "tokens_per_second" else int(v)
            for k, v in numbers.items()
            if type(v) in (int, float) and 0 <= v < 1e12
        }
        stopped = stats.get("stopReason") == "userStopped"
        return {
            "parts": parts,
            "status": "stopped" if stopped else "done",
            "usage": usage or None,
            "model": _str(info.get("identifier"))
            or _str(info.get("indexedModelIdentifier"))
            or _str(_dict(version.get("senderInfo")).get("senderName"))
            or None,
        }

    @staticmethod
    def _call(item: dict[str, Any], round_: int, id: str) -> dict[str, Any]:
        args, name = _dict(item.get("parameters")), _str(item.get("name")) or "tool"
        return {
            "type": "tool",
            "call_id": id,
            "name": re.sub(r"[^\w-]", "_", name)[:64],
            "tool": name[:100],
            "server": _str(item.get("pluginIdentifier"))[:100],
            "args": args,
            "input": args,
            "step": round_,
            "status": "cancelled",
        }

    @staticmethod
    def _outcome(step: dict[str, Any], calls: dict[Any, dict[str, Any]]) -> None:
        """How a call ended is written in other steps, which can come before it."""
        if step.get("type") == "toolStatus" and (call := calls.get(step.get("callId"))):
            status = _dict(_dict(step.get("statusState")).get("status"))
            kind = _str(status.get("type"))
            if re.search("denied|declined|rejected", kind, re.I):
                call["status"] = "denied"
            elif re.search("fail|error", kind, re.I):
                call["status"] = "error"
            if "result" not in call and _str(status.get("error")):
                call["result"] = status["error"]
            if type(status.get("timeMs")) in (int, float):
                call["seconds"] = round(status["timeMs"] / 1000, 2)
        if step.get("type") == "requestConfirmToolCall" and (
            call := calls.get(_dict(step.get("request")).get("callId"))
        ):
            answer = _dict(_dict(step.get("response")).get("result"))
            given = answer.get("toolArgsOverride")
            if answer.get("type") == "deny":
                call["status"] = "denied"
            elif isinstance(given, dict) and given != call["args"]:
                call.update(input=given, changed=True)


def _sampling(data: dict[str, Any]) -> dict[str, float]:
    if data.get("usePerChatPredictionConfig") is not True:
        return {}
    out = {}
    for field in _list(_dict(data.get("perChatPredictionConfig")).get("fields")):
        name, value = SAMPLING.get(_str(field.get("key")).rsplit(".", 1)[-1]), field.get("value")
        if isinstance(value, dict):
            value = value.get("value") if value.get("checked") is True else None
        if name and type(value) in (int, float):
            out[name] = value
    return out


def convert(data: dict[str, Any], format: str, version: int) -> tuple[dict[str, Any], list[str]]:
    """The chat as our own export would write it, and what could not be loaded."""
    reader, rows, above, active = _Reader(), [], None, None
    made = data.get("createdAt") if type(data.get("createdAt")) is int else 0
    for number, message in enumerate(data["messages"]):
        versions = _list(message["versions"])
        selected = message.get("currentlySelected")
        chosen, here = (
            versions[selected]
            if type(selected) is int and 0 <= selected < len(versions)
            else versions[-1]
            if versions
            else None,
            [],
        )
        for index, one in enumerate(versions):
            role = one.get("role")
            if role not in ("user", "assistant"):
                reader.missing[f"message with the role “{_str(role)[:30]}”"] += 1
                continue
            row = {
                "id": f"{number}-{index}",
                "parent_id": above["id"] if above else None,
                "role": role,
                "created_at": made + number,
            }
            rows.append(row | ({"parts": reader.question(one)} if role == "user" else reader.reply(one, row["id"])))
            here.append((one, rows[-1]))
        if here:
            now = next((row for one, row in here if one is chosen), here[-1][1])
            if above:
                above["selected_child_id"] = now["id"]
            above, active = now, now["id"]
    first = next((p["text"] for r in rows if r["role"] == "user" for p in r["parts"]), "")
    title = " ".join((_str(data.get("name")) or first).split())
    chat = {
        "unnamed": not _str(data.get("name")).strip(),
        "title": title if len(title) <= 80 else title[:79] + "…",
        "system_prompt": _str(data.get("systemPrompt")).strip() or None,
        "sampling": _sampling(data),
    }
    missing = [f"{n} × {what}" if n > 1 else what for what, n in reader.missing.items()]
    return {"format": format, "version": version, "chat": chat, "messages": rows, "active": active}, missing
