from __future__ import annotations

import contextlib
import ipaddress
import os
import platform
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def lm_studio_home() -> Path | None:
    home = Path.home()
    return next((p for p in (home / ".lmstudio", home / ".cache" / "lm-studio") if p.is_dir()), None)


def read_env(file: Path) -> dict[str, str]:
    """KEY=value lines. They stay in here and are not passed on to the tool servers that CalHarness starts."""
    try:
        lines = file.read_text("utf-8-sig").splitlines()
    except OSError:
        return {}
    pairs = (
        line.strip().removeprefix("export ").partition("=")
        for line in lines
        if "=" in line and not line.lstrip().startswith("#")
    )
    return {key.strip(): value.strip().strip("\"'") for key, _, value in pairs}


def env_file() -> Path:
    """The .env file: the one in the main folder, or in its place the one CALHARNESS_ENV names. With that, CalHarness can run a second time with data of its own."""
    given = os.environ.get("CALHARNESS_ENV", "").strip().strip('"')
    if not given:
        return ROOT / ".env"
    file = Path(given).expanduser()
    if (
        not file.is_absolute() or not file.is_file()
    ):  # Started with the usual settings instead, it would open the usual data.
        raise SystemExit(
            f"CALHARNESS_ENV must be the full path of a .env file that is there, and it is {given!r}. The file may be empty."
        )
    return file


def place(path: str) -> Path:
    """A path from the settings. One without a drive starts in the folder of the .env file."""
    return env_file().parent / Path(path).expanduser()


def env(key: str, default: str) -> str:
    """What was set for this one start counts more than the .env file. Empty is the same as not set."""
    return os.environ.get(key) or read_env(env_file()).get(key) or default


# Names from before, and what they are called now. They still count in a .env file that has them, and the start says which line to change.
RENAMED = {
    "CALHARNESS_HOST": "CALHARNESS_HTTP_HOST and CALHARNESS_HTTPS_HOST",
    "CALHARNESS_AUTO_LOGIN_USER_ID": "CALHARNESS_AUTO_LOGIN_USER",
    "CALHARNESS_SHARE_DOMAIN": "CALHARNESS_SHARE_URL, such as https://share.example.com",
    "CALHARNESS_SHARE_HTTPS": "the start of CALHARNESS_SHARE_URL, https:// or http://",
    "CALHARNESS_SHARE_USE_HTTPS": "CALHARNESS_SHARE_PROXY_HTTPS",
}


def origin(key: str) -> str:
    """Where a setting comes from, for the start."""
    here, there = os.environ.get(key), read_env(env_file()).get(key)
    if here:
        return "set before the start" + (
            f", which counts more than {there} in the .env file" if there and there != here else ""
        )
    return "from the .env file" if there else "the usual one"


def about_start(config: Config) -> list[str]:
    """What this start goes by: its folders, and every setting that is not the usual one. Called before anything is made in the data folder."""
    file, db = env_file(), config.db_path
    named = "CALHARNESS_ENV" if os.environ.get("CALHARNESS_ENV", "").strip() else "the usual one"
    rows = [
        ("Program", str(ROOT)),
        ("Python", f"{platform.python_version()}, {sys.executable}"),
        ("Settings", f"{file} ({named}{'' if file.is_file() else ', not there'})"),
        ("Data", f"{config.data_dir.resolve()} ({origin('CALHARNESS_DATA')})"),
    ]
    if db.is_file():
        rows.append(
            (
                "Database",
                f"{db.name}, {db.stat().st_size / 1e6:,.1f} MB, last changed {datetime.fromtimestamp(db.stat().st_mtime):%d %b %Y %H:%M}",
            )
        )
    else:
        rows.append(("Database", f"There is no {db.name} in that folder, so this starts with a new and empty one."))
        with contextlib.suppress(OSError):
            rows += [
                ("", f"There is one in {p.parent}")
                for p in sorted(config.data_dir.resolve().parent.glob(f"*/{db.name}"))[:5]
            ]
    # Whom it signs in is nobody's business who sees this text.
    given = {
        k: v
        for k, v in {**read_env(file), **{k: v for k, v in os.environ.items() if v}}.items()
        if k.startswith("CALHARNESS_") and v and k not in ("CALHARNESS_ENV", "CALHARNESS_DATA")
    }
    rows += [
        (
            k,
            f"{'(not shown)' if k.startswith('CALHARNESS_AUTO_LOGIN_USER') else v} ({'set before the start' if k.startswith('CALHARNESS_AUTO_LOGIN_USER') and os.environ.get(k) else origin(k)}){f'. This is now {RENAMED[k]}: please change the line' if k in RENAMED else ''}",
        )
        for k, v in sorted(given.items())
    ]
    wide = max(len(name) for name, _ in rows)
    return [f"  {name:<{wide}}  {text}" for name, text in rows]


def port() -> int:
    given = env("CALHARNESS_PORT", "8765")
    if not given.isdigit() or not 0 < int(given) < 65536:
        raise SystemExit(f"CALHARNESS_PORT must be a number from 1 to 65535, and it is {given!r}. See the .env file.")
    return int(given)


def address(key: str, usual: str = "127.0.0.1") -> str:
    given = env(key, usual).lower().replace("localhost", "127.0.0.1")
    try:
        return str(ipaddress.IPv4Address(given))
    except ValueError:
        raise SystemExit(
            f"{key} must be an address such as 0.0.0.0 or 192.168.1.20, and it is {given!r}. See the .env file."
        ) from None


def host() -> str:
    """Where plain HTTP listens besides this computer: every network it is in, or one address of its own."""
    return address("CALHARNESS_HTTP_HOST", address("CALHARNESS_HOST"))


def https_host() -> str:
    """The same for HTTPS."""
    given = address("CALHARNESS_HTTPS_HOST", address("CALHARNESS_HOST"))
    if switch("CALHARNESS_HTTPS") and given == "127.0.0.1" and host() != given:
        raise SystemExit(
            "CALHARNESS_HTTPS_HOST is only this computer, and plain HTTP is open to the network, which is sent to HTTPS and would find nothing there. Set CALHARNESS_HTTPS_HOST to 0.0.0.0, or CALHARNESS_HTTP_HOST to 127.0.0.1. See the .env file."
        )
    return given


def listening(host: str) -> str | list[str]:
    """This computer always gets in at 127.0.0.1, also when one address of a network was named."""
    return host if host in ("127.0.0.1", "0.0.0.0") else ["127.0.0.1", host]


def https_port() -> int:
    given = env("CALHARNESS_HTTPS_PORT", str(port() + 1))
    if not given.isdigit() or not 0 < int(given) < 65536 or int(given) == port():
        raise SystemExit(
            f"CALHARNESS_HTTPS_PORT must be a number from 1 to 65535 and another one than CALHARNESS_PORT, and it is {given!r}. See the .env file."
        )
    return int(given)


def share_port() -> int | None:
    given = env("CALHARNESS_SHARE_PORT", "")
    if not given:
        return None
    if (
        not given.isdigit()
        or not 0 < int(given) < 65536
        or int(given) == port()
        or switch("CALHARNESS_HTTPS")
        and int(given) == https_port()
    ):
        raise SystemExit(
            f"CALHARNESS_SHARE_PORT must be a number from 1 to 65535 and another one than the other ports, and it is {given!r}. See the .env file."
        )
    if not share_url():
        raise SystemExit(
            "CALHARNESS_SHARE_PORT needs CALHARNESS_SHARE_URL, the address that your reverse proxy is reached by. See the .env file."
        )
    return int(given)


def share_host() -> str:
    return address("CALHARNESS_SHARE_HOST")


def share_url() -> str:
    given = env("CALHARNESS_SHARE_URL", "").lower()
    if not given and (old := env("CALHARNESS_SHARE_DOMAIN", "").lower()):
        given = f"http{'s' * switch('CALHARNESS_SHARE_HTTPS', '1')}://{old.removeprefix('https://').removeprefix('http://')}"
    return given


def share_https() -> bool:
    return not share_url().startswith("http://")


def share_domain() -> str:
    """As a browser says it in Host: small letters, and no port where it is the usual one."""
    given = share_url()
    if not given:
        return ""
    name, _, at = given.removeprefix("https://").removeprefix("http://").rstrip("/").partition(":")
    try:
        name = name.encode("idna").decode()
    except UnicodeError:
        name = ""
    if not re.fullmatch(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?", name) or at and not (at.isdigit() and 0 < int(at) < 65536):
        raise SystemExit(
            f"CALHARNESS_SHARE_URL must be an address such as https://share.example.com, and it is {given!r}. See the .env file."
        )
    return name if at in ("", "443" if share_https() else "80") else f"{name}:{at}"


def own_certificate() -> tuple[Path, Path] | None:
    given = [env("CALHARNESS_HTTPS_CERT", ""), env("CALHARNESS_HTTPS_KEY", "")]
    if not any(given):
        return None
    paths = [place(p) for p in given if p]
    if len(paths) < 2 or not all(p.is_file() for p in paths):
        raise SystemExit(
            "CALHARNESS_HTTPS_CERT and CALHARNESS_HTTPS_KEY belong together, and both have to be files that are there. See the .env file."
        )
    return paths[0], paths[1]


def switch(key: str, usual: str = "0") -> bool:
    given = env(key, usual).lower()
    if given not in ("1", "true", "yes", "on", "0", "false", "no", "off"):
        raise SystemExit(f"{key} must be 1 or 0, and it is {given!r}. See the .env file.")
    return given in ("1", "true", "yes", "on")


def update_locks() -> tuple[bool, bool]:
    """Whether updating from inside the app is off, and whether doing so by itself is. Both count more than the settings."""
    updates = switch("CALHARNESS_DISABLE_UPDATES")
    return updates, switch("CALHARNESS_DISABLE_AUTOUPDATE") or updates


@dataclass
class Config:
    data_dir: Path = field(default_factory=lambda: place(env("CALHARNESS_DATA", "data")))
    web_dir: Path = ROOT / "web" / "dist"
    port: int = field(default_factory=port)
    # Everyone has to sign in, wherever they come from. See users.py.
    host: str = field(default_factory=host)
    # As whom the page is signed in that opens at the start. None: it asks. Empty: the first user.
    auto_login: str | None = field(
        default_factory=lambda: (
            env("CALHARNESS_AUTO_LOGIN_USER_ID", "") or env("CALHARNESS_AUTO_LOGIN_USER", "")
            if switch("CALHARNESS_AUTO_LOGIN")
            else None
        )
    )

    # HTTPS on a port of its own, see certificate.py. Plain HTTP is then only there for this computer.
    https: bool = field(default_factory=lambda: switch("CALHARNESS_HTTPS"))
    https_port: int = field(default_factory=https_port)
    https_host: str = field(default_factory=https_host)
    https_names: list[str] = field(
        default_factory=lambda: [n.strip().lower() for n in env("CALHARNESS_HTTPS_NAMES", "").split(",") if n.strip()]
    )
    https_files: tuple[Path, Path] | None = field(default_factory=own_certificate)

    # A listener for shared links alone, which a public reverse proxy leads to. See public.py.
    share_port: int | None = field(default_factory=share_port)
    share_host: str = field(default_factory=share_host)
    share_domain: str = field(default_factory=share_domain)
    share_proxy_https: bool = field(
        default_factory=lambda: switch("CALHARNESS_SHARE_PROXY_HTTPS", env("CALHARNESS_SHARE_USE_HTTPS", "0"))
    )  # From the proxy to this port, for one on another computer.
    share_https: bool = field(default_factory=share_https)  # As the proxy is reached from outside.

    # Whether updating from inside the app is off, and doing it by itself. See updates.py.
    update_locks: tuple[bool, bool] = field(default_factory=update_locks)

    # LM Studio's folder, for its log and its command. None turns both off.
    lm_home: Path | None = field(default_factory=lm_studio_home)

    @property
    def reached(self) -> str:
        """Where others get in: with HTTPS, plain HTTP only sends them there."""
        return self.https_host if self.https else self.host

    @property
    def share_address(self) -> str | None:
        """What shared links start with at the proxy."""
        return f"http{'s' * self.share_https}://{self.share_domain}" if self.share_port and self.share_domain else None

    @property
    def db_path(self) -> Path:
        return self.data_dir / "chat.db"

    @property
    def mcp_path(self) -> Path:
        return self.data_dir / "mcp.json"

    @property
    def https_dir(self) -> Path:
        return self.data_dir / "https"

    @property
    def media_dir(self) -> Path:
        return self.data_dir / "media"

    @property
    def shared_dir(self) -> Path:
        """The pictures of encrypted links, each locked."""
        return self.data_dir / "shared"

    @property
    def library_dir(self) -> Path:
        return self.data_dir / "library"


NAME = "CalHarness"  # Of a server that nobody has named.
DEFAULT_SETTINGS = {
    "lmstudio_url": "http://localhost:1234/v1",
    "default_model": "",
    "load_options": {},  # How the user loaded each model last, by its key.
    "system_prompt": "",
    "language": "",  # What the model writes in, by its name. Empty: as each task says, mostly that of the user. See language.py.
    "language_2": "",  # When the model is more confident in this one.
    "language_2_models": [],  # Those that always take the second.
    "sampling": {},
    "reasoning_effort": "",  # A level of the model, see efforts.py. Empty: high where the model has it.
    "ui_mode": "auto",
    "live_html": True,  # Tell the model that it can show HTML and SVG of its own.
    "openui_prompt": "compact",
    "turn_context": True,
    "send_thoughts": "all",  # Or "reply": only between the tool calls of one reply. Or "none".
    "continue_mode": "auto",
    "during_reply": "step",  # What the user writes during a reply reaches the model at its next "step", or "after" the reply.
    "load_remote_images": True,
    "delete_unused_files": True,  # Images that no message, queue or draft uses any more.
    "auto_update": False,  # A newer version is made ready by itself and put in place at the next start, see updates.py.
    "update_channel": "prerelease",  # Or "stable": which releases count as newer. To be "stable" for new installations once there is a stable release.
    "compress_pictures": False,  # Made pictures become JPGs by themselves, see compress.py. One can always be done by hand.
    "compress_after": 24,  # Hours that they stay as they were made.
    "compress_quality": 92,
    "library_summaries": True,  # Describe the files of the Library while nothing else is to do. See describing.py.
    # From where on a folder or file of the Library is shown in yellow and in red: GB on the drive, and tokens.
    "library_size_colours": True,
    "library_size_yellow": 5,
    "library_size_red": 10,
    "library_token_colours": True,
    "library_token_yellow": 2_000_000,
    "library_token_red": 10_000_000,
    "library_shared": "ask",  # Whether the model may change what is in "All workspaces": "ask", "allow" or "never".
    "library_idle": 5,  # Minutes without anything before that starts.
    "image_folders": [],  # None until the user names one.
    "lmstudio_token": "",
    "smart_titles": True,
    "suggestions": True,
    "recaps": True,  # Where each chat stands, for the chat list.
    "finish_jobs": False,  # Pictures that were cut off when CalHarness closed are made as soon as a page is open again, without asking.
    "summaries": True,
    "compact": True,  # Replace old messages by notes, for the model only, before the context is full.
    "compact_at": 80,  # Percent of the context.
    "summary_model": "",  # Empty: the model that wrote the reply.
    "summary_tokens": 4000,
    "memory_budget": 1000,  # Tokens. Above it the model gets headlines, see memories.py.
    "summary_min": 240,  # Characters. A shorter thought is its own summary.
    "appearance": {},  # Belongs to the page, which checks it when reading.
    "max_steps": 20,
    "agent_steps": 100,  # The same for an agent. It sums up at the end, because nobody is there to let it go on.
    "agents_at_once": 2,
    "goal_turns": 25,  # After as many a goal stops, see goals.py. 0 is never.
    "goal_minutes": 120,
    "goal_check": "checked",  # Who says that it is reached: the "model", the model and then a check ("checked"), or a check after every turn ("always").
    "goal_model": "",  # Which model checks. Empty: the one of the chat.
    "tool_timeout": 120,
    "tool_result_limit": 30000,
    "attach_limit": 60_000,  # Characters. Of a longer text only the start is sent, and the model reads the rest in the Library.
    "answer_limit": 0,  # Seconds a tool waits for the user. 0 waits for as long as it takes.
    "undo_files": False,  # Keep how to take back what the model changed in files: the replaced lines, not whole files. See undo.py.
    "title": NAME,  # What this server is called, for those who signed in.
    "public_title": NAME,  # The same for everybody else, unless `titles_linked`.
    "titles_linked": True,
    "web_engines": ["duckduckgo"],  # Those that may be asked, see web_search.ENGINES.
    "web_searxng": "",  # The address of the user's own SearXNG, which is asked first.
    "undo_mb": 50,  # All of that together, for all chats.
    "project_notes": True,  # AGENTS.md of the mount a chat is in. See project.py.
    "answer_limits": {"images/view_images": 30},  # Its own for a tool, by server and name.
    "approval": "ask",  # Or "auto": a judge looks at a call first, and the user is only asked when it does not say yes. See judge.py. Or "plan": nothing is changed until a plan is accepted. See plan_first.py.
    "judge_url": "",  # A server with the System One API. Empty: the model decides.
    "judge_key": "",
    "judge_model": "jev-latest",
    "judge_threshold": 0.9,  # How sure that server has to be.
    "judge_llm": "",  # Which model decides without such a server. Empty: the one of the chat.
    "judge_rules": "",  # What the user wants a judge to know.
    "judge_advice": True,  # A call that the fixed rules keep for the user gets a recommendation by itself. Off: with a button.
    "attention_sound": True,  # When something waits for the user. Notifications are a choice of each browser.
    "registration": False,  # Whoever reaches the sign-in page can make an account.
    "show_looks": False,  # Users see when an administrator used "Proxy as" on them. Administrators always do.
    "monitor_log": True,
    "monitor_seconds": 1,
    "energy_price": 0.0,  # Per kWh. 0 shows no cost.
    "energy_currency": "",  # Such as EUR. Empty: as the browser's region.
    "setting_access": {},  # What users who are no administrators cannot change: "see" or "hidden", by setting.
    "model_rules": {},  # By the key of a model: `name` it has here, `off` when nobody can use it, and what it can do, over what the model server tells: `vision`, `context_length`, `efforts`.
    "load_by": "admins",  # Who loads and unloads models: "admins" or "everyone".
}

# What there is once for the whole server, and only administrators change. Every other setting belongs to each user:
# what is in the table `settings` is then only the default, see store.get_settings.
SERVER_LEVEL = {
    "lmstudio_url",
    "lmstudio_token",
    "load_options",
    "model_rules",
    "load_by",
    "setting_access",
    "auto_update",
    "update_channel",
    "delete_unused_files",
    "library_summaries",
    "library_idle",
    "compress_pictures",
    "compress_after",
    "compress_quality",
    "image_folders",
    "undo_mb",
    "title",
    "public_title",
    "titles_linked",
    "web_engines",
    "web_searxng",
    "answer_limits",
    "judge_url",
    "judge_key",
    "judge_model",
    "judge_threshold",
    "judge_llm",
    "judge_rules",
    "judge_advice",
    "registration",
    "show_looks",
    "monitor_log",
    "monitor_seconds",
    "energy_price",
    "energy_currency",
}
# These have ways of their own: the look is kept with the user, see Users.appearance.
USER_LEVEL = DEFAULT_SETTINGS.keys() - SERVER_LEVEL - {"appearance"}

# What a chat may set for itself, in `chats.overrides`. The system prompt, the model, visual replies and sampling
# can differ too, but have columns of their own.
CHAT_LEVEL = {
    "reasoning_effort",
    "language",
    "language_2",
    "library_size_colours",
    "library_size_yellow",
    "library_size_red",
    "library_token_colours",
    "library_token_yellow",
    "library_token_red",
    "openui_prompt",
    "live_html",
    "turn_context",
    "send_thoughts",
    "continue_mode",
    "during_reply",
    "suggestions",
    "summaries",
    "summary_model",
    "summary_tokens",
    "summary_min",
    "compact",
    "compact_at",
    "goal_turns",
    "goal_minutes",
    "goal_check",
    "goal_model",
    "max_steps",
    "agent_steps",
    "agents_at_once",
    "tool_timeout",
    "tool_result_limit",
    "attach_limit",
    "answer_limit",
    "approval",
    "undo_files",
    "project_notes",
    "memory_budget",
}
