"""Stands in for cloudflared: says what it was started with, and writes what the real one writes."""

import json
import os
import sys
import time

with open(os.environ["FAKE_CLOUDFLARED"], "a", encoding="utf-8") as file:
    file.write(json.dumps({"args": sys.argv[1:], "token": os.environ.get("TUNNEL_TOKEN"), "pid": os.getpid()}) + "\n")
mode = os.environ.get("FAKE_CLOUDFLARED_MODE", "")


def say(text: str) -> None:
    print("2026-12-27T01:00:00Z", text, file=sys.stderr, flush=True)


say("INF Requesting new quick Tunnel on trycloudflare.com...")
if mode == "refused":
    say("ERR failed to request quick Tunnel: 429 Too Many Requests")
    sys.exit(1)
say("INF |  https://some-quiet-words.trycloudflare.com                    |")
say("INF Registered tunnel connection connIndex=0")
for n in range(4000):  # More than a pipe holds, so it stands still if nobody reads.
    say(f"INF a line that nobody needs, number {n}")
open(os.environ["FAKE_CLOUDFLARED"] + ".written", "w").close()
time.sleep(1 if mode == "ends" else 600)
