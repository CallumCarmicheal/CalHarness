"""Runs the MCP servers in data/mcp.json. Each lives in its own task, so none can hold up another."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import os
import threading
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
import mcp_types as types
from mcp import Client, MCPError, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client
from mcp.shared._httpx_utils import create_mcp_http_client

from . import mcp_config, store
from .db import Database
from .mcp_config import scrub
from .tools import Options, Tool, ToolError, ToolResult

log = logging.getLogger("calharness")
START_TIMEOUT = 180  # The first run of npx or uvx downloads the server.
WAIT_FOR_START = 30  # How long a tool call waits for a server that is starting.
BACKOFF = (1, 2, 5, 15, 30, 60, 60)
STEADY = 60  # Seconds a server must run before earlier failures are forgotten.


class ErrorOutput:
    """The last lines a server wrote to stderr, in memory only."""

    def __init__(self) -> None:
        self.lines: deque[str] = deque(maxlen=200)

    def add(self, line: str) -> None:
        self.lines.append(line[:2000])

    def open(self):
        """A file for the child process. A thread copies what arrives until every holder has closed it."""
        read_end, write_end = os.pipe()

        def copy() -> None:
            with os.fdopen(read_end, encoding="utf-8", errors="replace") as source:
                for line in source:
                    self.add(line.rstrip())

        threading.Thread(target=copy, daemon=True).start()
        return os.fdopen(write_end, "w")


@asynccontextmanager
async def watched(transport, closed: asyncio.Event):
    """Passes a transport through and notes when the server's side ends, which the client does not announce."""
    async with transport as (read, write):
        send, receive = anyio.create_memory_object_stream(0)

        async def pump() -> None:
            try:
                async with send:
                    async for message in read:
                        await send.send(message)
            except (anyio.BrokenResourceError, anyio.ClosedResourceError):
                pass
            closed.set()

        async with anyio.create_task_group() as group:
            group.start_soon(pump)
            try:
                yield receive, write
            finally:
                group.cancel_scope.cancel()


def explain(error: BaseException, config: dict[str, Any]) -> str:
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    if isinstance(error, FileNotFoundError):
        if config.get("cwd") and not Path(config["cwd"]).is_dir():
            return f"The folder in cwd does not exist: {config['cwd']}"
        return f"{config.get('command')!r} was not found. Check that it is installed and on the PATH."
    if isinstance(error, TimeoutError):
        return "It did not answer in time."
    return scrub(str(error) or type(error).__name__, config)


class McpServer:
    def __init__(self, host: McpHost, name: str, config: dict[str, Any], known: dict[str, Any] | None):
        self.host, self.id, self.title, self.config = host, name, name, config
        self.status, self.error = "starting", ""
        self.output = ErrorOutput()
        self.client: Client | None = None
        self.changed = asyncio.Event()  # Any status change.
        self.closed = asyncio.Event()
        self.stale = asyncio.Event()  # The server says its tool list is different.
        self.scope = anyio.CancelScope()
        # Tools from last time, so a server that is late or away does not change the prompt.
        self._tools = [
            Tool(name, t["name"], t["description"], t["schema"], looks=t.get("looks") is True)
            for t in (known or {}).get("tools", [])
        ]
        self._notes = (known or {}).get("notes", "")
        self.task = asyncio.create_task(self._run())

    def tools(self) -> list[Tool]:
        return self._tools

    def notes(self) -> str:
        return self._notes

    def error_output(self) -> str:
        return scrub("\n".join(self.output.lines), self.config)

    def _set(self, status: str, error: str = "") -> None:
        self.status, self.error = status, error
        self.changed.set()
        self.changed = asyncio.Event()

    # --- connection -------------------------------------------------------

    @asynccontextmanager
    async def _transport(self):
        config = self.config
        if config.get("command"):
            parameters = StdioServerParameters(
                command=config["command"],
                args=[str(a) for a in config.get("args", [])],
                env={k: str(v) for k, v in config.get("env", {}).items()},
                cwd=config.get("cwd") or None,
            )
            with self.output.open() as errors:
                async with stdio_client(parameters, errlog=errors) as streams:
                    yield streams
            return
        headers = {k: str(v) for k, v in config.get("headers", {}).items()}
        if config.get("type") == "sse" or config["url"].rstrip("/").endswith("/sse"):
            async with sse_client(config["url"], headers=headers) as streams:
                yield streams
            return
        async with create_mcp_http_client(headers=headers) as http:
            async with streamable_http_client(config["url"], http_client=http) as streams:
                yield streams

    async def _on_message(self, message: Any) -> None:
        if isinstance(message, types.ToolListChangedNotification):
            self.stale.set()

    async def _load(self, client: Client) -> None:
        self.stale.clear()
        tools, cursor = [], None
        if client.server_capabilities.tools is not None:
            while True:
                page = await client.list_tools(cursor=cursor, cache_mode="refresh")
                tools += page.tools
                cursor = page.next_cursor
                if not cursor:
                    break
        self._tools = [
            Tool(
                self.id,
                t.name,
                t.description or t.title or "",
                t.input_schema,
                looks=bool(t.annotations and t.annotations.read_only_hint),
            )
            for t in tools
        ]
        self._notes = client.instructions or ""
        await self.host.remember(self)

    async def _run(self) -> None:
        with self.scope:
            failures = 0
            while True:
                started = time.monotonic()
                self.closed.clear()
                try:
                    with anyio.fail_after(START_TIMEOUT) as limit:
                        async with Client(
                            watched(self._transport(), self.closed), message_handler=self._on_message
                        ) as client:
                            await self._load(client)
                            limit.deadline = float("inf")
                            self.client = client
                            self._set("ready")
                            await self._serve(client)
                    problem = "The server stopped."
                except Exception as error:  # noqa: BLE001 - whatever went wrong is told to the user
                    problem = explain(error, self.config)
                finally:
                    self.client = None
                if time.monotonic() - started > STEADY:
                    failures = 0
                if failures >= len(BACKOFF):
                    self._set("failed", f"{problem} It failed too often, so CalHarness stopped trying.")
                    return
                self._set("retrying", problem)
                await anyio.sleep(BACKOFF[failures])
                failures += 1
                self._set("starting", problem)
        self._set("stopped")

    async def _serve(self, client: Client) -> None:
        while True:
            waits = [asyncio.create_task(e.wait()) for e in (self.closed, self.stale)]
            try:
                await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for wait in waits:
                    wait.cancel()
            if self.closed.is_set():
                return
            await self._load(client)

    async def stop(self) -> None:
        self.scope.cancel()
        done, _ = await asyncio.wait([self.task], timeout=10)
        if not done:
            self.task.cancel()

    # --- calls ------------------------------------------------------------

    async def _ready(self) -> Client:
        try:
            async with asyncio.timeout(WAIT_FOR_START):
                while not self.client:
                    if self.status in ("failed", "stopped"):
                        break
                    await self.changed.wait()
        except TimeoutError:
            pass
        if not self.client:
            raise ToolError(f"The server {self.title} is not running. {self.error}".strip())
        return self.client

    async def call(self, tool: str, args: dict[str, Any]) -> ToolResult:
        client = await self._ready()
        closed = asyncio.create_task(self.closed.wait())
        work = asyncio.create_task(client.call_tool(tool, args))
        try:
            await asyncio.wait([work, closed], return_when=asyncio.FIRST_COMPLETED)
            if not work.done():
                raise ToolError(f"The server {self.title} stopped during the call.")
            return convert(work.result())
        except MCPError as error:
            raise ToolError(scrub(str(error), self.config)) from None
        except (OSError, anyio.ClosedResourceError, anyio.BrokenResourceError) as error:
            raise ToolError(f"The connection to {self.title} was lost. {explain(error, self.config)}") from None
        except ToolError:
            raise
        except Exception as error:  # noqa: BLE001 - the call is answered with it
            # Over HTTP a lost server only shows when it is used, so connect again.
            self.closed.set()
            raise ToolError(f"{self.title} did not answer properly. {explain(error, self.config)}") from None
        finally:
            closed.cancel()
            if not work.done():
                work.cancel()
                await asyncio.wait([work], timeout=2)


def convert(result: types.CallToolResult) -> ToolResult:
    texts, images = [], []
    for item in result.content:
        if isinstance(item, types.TextContent):
            texts.append(item.text)
        elif isinstance(item, types.ImageContent):
            try:
                images.append((base64.b64decode(item.data, validate=True), item.mime_type))
            except (binascii.Error, ValueError):
                texts.append("[an image that could not be decoded]")
        elif isinstance(item, types.EmbeddedResource):
            resource = item.resource
            texts.append(
                resource.text if isinstance(resource, types.TextResourceContents) else f"[file: {resource.uri}]"
            )
        elif isinstance(item, types.ResourceLink):
            texts.append(f"[link: {item.name} {item.uri}]")
        else:
            texts.append(f"[{item.type} content, which CalHarness cannot show]")
    if not texts and not images and result.structured_content is not None:
        texts.append(json.dumps(result.structured_content, ensure_ascii=False))
    return ToolResult("\n\n".join(texts), images, bool(result.is_error))


class McpHost:
    def __init__(self, db: Database, path: Path):
        self.db, self.path = db, path
        self.servers: dict[str, McpServer] = {}
        self.config: mcp_config.Servers = {}
        self.problem = ""  # Why mcp.json could not be read.
        self._lock = asyncio.Lock()
        self._modified: float | None = None

    async def remember(self, server: McpServer) -> None:
        tools = [
            {"name": t.name, "description": t.description, "schema": t.schema, "looks": t.looks} for t in server.tools()
        ]
        await self.db.run(store.put_value, f"server_known:{server.id}", {"tools": tools, "notes": server.notes()})

    async def sync(self, force: set[str] = frozenset()) -> None:
        """Make the running servers match mcp.json and the user's choices."""
        async with self._lock:
            try:
                self._modified = self.path.stat().st_mtime if self.path.exists() else None
                self.config, self.problem = mcp_config.read(self.path), ""
            except (mcp_config.ConfigError, OSError, UnicodeDecodeError) as error:
                # A half-finished edit by hand must not stop what is running.
                self.problem = f"mcp.json was not loaded. {error}"
                return
            options = await self.db.run(store.server_options)
            wanted = {
                n: c for n, c in self.config.items() if not self.invalid(n) and Options.of(options.get(n)).enabled
            }
            gone = [s for n, s in self.servers.items() if n in force or wanted.get(n) != s.config]
            await asyncio.gather(*(s.stop() for s in gone))
            for server in gone:
                del self.servers[server.id]
            for name, config in wanted.items():
                if name not in self.servers:
                    known = await self.db.run(store.get_value, f"server_known:{name}")
                    self.servers[name] = McpServer(self, name, config, known)

    async def refresh(self) -> None:
        """Pick up edits made to mcp.json in another program."""
        if (self.path.stat().st_mtime if self.path.exists() else None) != self._modified:
            await self.sync()

    def invalid(self, name: str) -> str:
        try:
            mcp_config.check(name, self.config[name])
            return ""
        except mcp_config.ConfigError as error:
            return str(error)

    async def save(self, changes: dict[str, dict[str, Any] | None]) -> None:
        """Add, replace or (with None) remove servers. Hidden values keep their saved text."""
        servers = mcp_config.read(self.path)
        for name, config in changes.items():
            if config is None:
                servers.pop(name, None)
                await self.db.run(store.forget_server, name)
                continue
            mcp_config.check(name, config)
            servers[name] = mcp_config.unmask(config, servers.get(name, {}))
        mcp_config.write(self.path, servers)
        await self.sync()

    async def close(self) -> None:
        await asyncio.gather(*(s.stop() for s in self.servers.values()))
