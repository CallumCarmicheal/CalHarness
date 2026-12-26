from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .images import pictures_folder

ROOT = Path(__file__).resolve().parent.parent


def lm_studio_home() -> Path | None:
    home = Path.home()
    return next((p for p in (home / ".lmstudio", home / ".cache" / "lm-studio") if p.is_dir()), None)


@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("CALHARNESS_DATA", ROOT / "data")))
    web_dir: Path = ROOT / "web" / "dist"
    port: int = field(default_factory=lambda: int(os.environ.get("CALHARNESS_PORT", "8765")))
    # Not configurable on purpose: the server can start programs through MCP.
    host: str = "127.0.0.1"

    # LM Studio's folder, for its log and its command. None turns both off.
    lm_home: Path | None = field(default_factory=lm_studio_home)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "chat.db"

    @property
    def mcp_path(self) -> Path:
        return self.data_dir / "mcp.json"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"


DEFAULT_SETTINGS = {
    "lmstudio_url": "http://localhost:1234/v1",
    "default_model": "",
    "system_prompt": "",
    "sampling": {},
    "ui_mode": "auto",
    "openui_prompt": "compact",
    "turn_context": True,
    "send_thoughts": "all",  # Or "reply": only between the tool calls of one reply. Or "none".
    "continue_mode": "auto",
    "load_remote_images": True,
    "delete_unused_files": True,  # Images that no message, queue or draft uses any more.
    "image_folders": [pictures_folder()],
    "lmstudio_token": "",
    "smart_titles": True,
    "suggestions": True,
    "recaps": True,  # Where each chat stands, for the chat list.
    "summaries": True,
    "compact": True,  # Replace old messages by notes, for the model only, before the context is full.
    "compact_at": 80,  # Percent of the context.
    "summary_model": "",  # Empty: the model that wrote the reply.
    "summary_tokens": 4000,
    "summary_min": 240,  # Characters. A shorter thought is its own summary.
    "appearance": {},  # Belongs to the page, which checks it when reading.
    "max_steps": 20,
    "tool_timeout": 120,
    "tool_result_limit": 30000,
    "monitor_log": True,
    "monitor_seconds": 1,
    "energy_price": 0.0,  # Per kWh. 0 shows no cost.
    "energy_currency": "",  # Such as EUR. Empty: as the browser's region.
}

# What a chat may set for itself, in `chats.overrides`. The system prompt, the model, visual replies and sampling
# can differ too, but have columns of their own.
CHAT_LEVEL = {
    "openui_prompt", "turn_context", "send_thoughts", "continue_mode", "suggestions", "summaries", "summary_model", "summary_tokens", "summary_min",
    "compact", "compact_at",
    "max_steps", "tool_timeout", "tool_result_limit",
}
