"""One question without the screen, for scripts: calharness ask "…", also with text from a pipe."""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from typing import Any

from .chat import Chat, clean, text_of
from .client import Client, Failed

DENIED = "This was asked from a script, where nobody can allow tools. Go on without it, and say so."


def words(args: argparse.Namespace) -> str:
    given = " ".join(args.text)
    piped = "" if sys.stdin is None or sys.stdin.isatty() else sys.stdin.read()
    if given == "-":
        given = ""
    return "\n\n".join(t for t in (given, piped.strip("\n")) if t.strip())


async def ask(client: Client, args: argparse.Namespace, text: str) -> int:
    """0 when there is an answer, 1 when it did not work, 2 when nobody is signed in."""
    if not (await client.me())["user"]:
        print("Nobody is signed in. Run: calharness login", file=sys.stderr)
        return 2
    id = args.chat
    if args.last:
        id = next(
            (c["id"] for c in await client.call("GET", "/chats") if not c["temporary"] and not c.get("parent_id")), None
        )
        if not id:
            raise Failed("There is no chat yet to go on with.")
    if not id:
        id = (
            await client.call(
                "POST",
                "/chats",
                {**({"model": args.model} if args.model else {}), **({} if args.save else {"temporary": True})},
            )
        )["id"]
    elif args.model:
        await client.call("PATCH", f"/chats/{id}", {"model": args.model})
    try:
        live, chat, sent, shown, refused = not args.json and sys.stdout.isatty(), Chat(), "", "", []
        done: dict[str, Any] | None = None
        async for event in client.events(f"/chats/{id}/events"):
            if event["type"] == "deleted":
                raise Failed("The chat was deleted.")
            chat.take(event)
            if not sent:
                sent = (await client.call("POST", f"/chats/{id}/send", {"text": text}))["message_id"]
                continue
            reply = next((m for m in chat.messages if m["id"] == sent), None)
            if part := chat.waiting:
                if part["call_id"] not in refused:
                    refused.append(part["call_id"])
                    print(f"Not allowed: {clean(part.get('tool') or part['name'])}", file=sys.stderr)
                    await client.call(
                        "POST",
                        f"/chats/{id}/approve",
                        {"call_id": part["call_id"], "decision": "deny", "reason": DENIED},
                    )
            if reply and live:  # Someone watches, so it comes as it is written. A file gets it at the end, as it is.
                now = clean(text_of(reply))
                if now.startswith(shown):
                    print(now[len(shown) :], end="", flush=True)
                    shown = now
            if reply and reply["status"] != "streaming" and not chat.running:
                done = reply
                break
        if not done:
            raise Failed("The connection ended before the reply did.")
        answer = text_of(done)
        if args.json:
            print(
                json.dumps(
                    {
                        "text": answer,
                        "status": done["status"],
                        "error": done["error"],
                        "model": done["model"],
                        "chat": id if args.save or args.chat or args.last else None,
                        "usage": done["usage"],
                        "not_allowed": len(refused),
                    },
                    ensure_ascii=False,
                )
            )
        elif live:
            print()
        else:
            print(answer)
        if done["error"] and not args.json:
            print(clean(done["error"]), file=sys.stderr)
        return 0 if done["status"] == "done" else 1
    finally:
        if not (args.save or args.chat or args.last):
            with contextlib.suppress(Failed):
                await client.call("DELETE", f"/chats/{id}")
