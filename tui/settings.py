"""The settings: those of the user, and what one chat does its own way. The same ones under the same names as SettingsViews.tsx of the page. How this program looks has its own window (Look)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .chat import clean, one_line
from .commands import Command
from .forms import Form
from .places import access_field, inherited
from .windows import Palette

WEB = "internet"  # The id of its tools.
WEB_SEARCH = "Web search"
LOCKED = "An administrator set this for everyone."
SERVER = "The model server's"
# Levels of thinking, as in web/src/efforts.ts. A model can have others too.
EFFORTS = {
    "none": "Off",
    "minimal": "Minimal",
    "low": "Low",
    "medium": "Medium",
    "high": "High",
    "xhigh": "Extra high",
    "max": "Max",
}


def effort_name(level: str) -> str:
    return EFFORTS.get(level) or clean(level).capitalize()


# Of each: the key, what it is called, its kind, what it says of itself, and what else its field has. "only" is where it counts: "you" is not for a single chat, "admin" is for the whole CalHarness.
SECTIONS: list[tuple[str, str, str, list[tuple[str, str, str, str, dict[str, Any]]]]] = [
    (
        "Model",
        "Model server",
        "Where the program runs that has your models, and how to sign in to it.",
        [
            (
                "lmstudio_url",
                "Address",
                "text",
                "LM Studio and Strata are recognised by themselves, and any other server with the OpenAI API can chat too. LM Studio usually is at http://localhost:1234/v1. Strata shows its address under Serving.",
                {"only": "admin"},
            ),
            (
                "lmstudio_token",
                "API key",
                "secret",
                "Only needed if the server asks for one. It is never shown again.",
                {"only": "admin"},
            ),
        ],
    ),
    (
        "Model",
        "Model and prompt",
        "Which model answers, and what it is told before the chat starts.",
        [
            ("default_model", "Default model", "model", "", {"empty": "Whichever is loaded"}),
            (
                "system_prompt",
                "System prompt",
                "long",
                "What the model is told before the chat starts.",
                {"placeholder": "Empty"},
            ),
            (
                "language",
                "Preferred language",
                "text",
                "Such as English. For replies, titles, summaries and everything else the model writes, whatever language a file is in. What you ask for counts more. Empty: the model goes by what you write.",
                {"placeholder": "None"},
            ),
            (
                "language_2",
                "Second language",
                "text",
                "The model takes this one when it is not sure that it writes the first one well.",
                {"placeholder": "None"},
            ),
            (
                "language_2_models",
                "Models that always take the second language",
                "models",
                "A model can think that it writes the first one better than it does.",
                {"only": "you", "when": "language_2"},
            ),
            (
                "reasoning_effort",
                "Reasoning effort",
                "choice",
                "How long a model thinks before it answers. It counts for models that have this level, and the others use high, or do it their own way. /effort shows the levels of the model at hand. Where the model server does not tell them, an administrator can set them on the page, in the admin center, under Models, Capabilities.",
                {"of": {"": "High, where a model has it", **EFFORTS}},
            ),
            (
                "turn_context",
                "Tell the model the date and time",
                "switch",
                "Added to your message when an hour has passed or the day has changed.",
                {},
            ),
            (
                "project_notes",
                "Give the model the instructions of the project",
                "switch",
                "AGENTS.md, or else CLAUDE.md, at the top of the mount a chat is in. It is read when a chat begins and then stays the same, so that the model need not read the chat again.",
                {},
            ),
        ],
    ),
    (
        "Model",
        "Sampling",
        "How freely the model writes, and how much. An empty field uses the value set in the model server.",
        [],
    ),
    (
        "Model",
        "Long chats",
        "What the model gets of a chat that grows, before its context is full.",
        [
            (
                "send_thoughts",
                "Thoughts the model gets again",
                "choice",
                "Its earlier thoughts help it to stay on course, and take up context. Some models leave out old ones by themselves. A change makes the model read the chat again.",
                {"of": {"all": "All", "reply": "Within one reply", "none": "None"}},
            ),
            (
                "compact",
                "Shorten long chats for the model",
                "switch",
                "Before the context is full, the model writes notes on the older messages and gets those in their place. You keep every message, and attached texts can still be read. When off, the oldest messages are left out once nothing else fits.",
                {},
            ),
            (
                "compact_at",
                "Shorten when this full, in percent",
                "number",
                "Of the model's context. About a fifth of the context stays as the newest messages.",
                {"min": 30, "max": 95},
            ),
            (
                "memory_budget",
                "Tokens for memories",
                "number",
                "Up to this they go along word for word. Above it the model gets a headline of each, and reads the rest when it needs it. At most 15% of the context.",
                {"min": 100, "max": 20_000, "step": 100},
            ),
            (
                "attach_limit",
                "Characters of an attached text",
                "number",
                "Of a longer one the model gets the start, and reads the parts it needs in the Library.",
                {"min": 4000, "max": 5_000_000, "step": 1000},
            ),
        ],
    ),
    (
        "Replies",
        "Visual replies",
        "Charts, tables, forms and pictures in replies. How the terminal shows them is under Look and layout.",
        [
            (
                "ui_mode",
                "Visual replies",
                "choice",
                "Auto lets the model choose. Always makes every reply visual. Off tells it nothing about OpenUI.",
                {"of": {"auto": "Auto", "always": "Always", "off": "Off"}},
            ),
            (
                "openui_prompt",
                "Visual instructions",
                "choice",
                "Full covers every component but takes about three times the context.",
                {"of": {"compact": "Compact", "full": "Full"}},
            ),
            (
                "live_html",
                "Live HTML and SVG",
                "switch",
                "The model may draw, or build something small that works, right in the chat. It runs closed off from your chats, your files and the network. Only when visual replies are on Auto.",
                {},
            ),
            (
                "load_remote_images",
                "Load remote images",
                "switch",
                "On the page in the browser. An image address can carry text from your chat to the site that hosts it.",
                {"only": "you"},
            ),
            (
                "image_folders",
                "Image folders",
                "paths",
                "Replies may show images from these folders and the folders in them, and the model can ask to look at them. One full path per line. When empty, it asks you for a folder, or uses the mounts of the chat.",
                {"only": "admin", "placeholder": "None"},
            ),
        ],
    ),
    (
        "Replies",
        "After a reply",
        "What the model does once it has answered, and how it goes on when you ask it to.",
        [
            (
                "suggestions",
                "Suggest follow-up messages",
                "switch",
                "After a reply, the model writes up to four things you could say next. This does not slow down your next message.",
                {},
            ),
            (
                "during_reply",
                "Messages during a reply",
                "choice",
                "When the model gets what you write while it works. Messages with files always wait for the end of the reply.",
                {"of": {"step": "At its next step", "after": "After the reply"}},
            ),
            (
                "continue_mode",
                "Continue method",
                "choice",
                "Auto tries prefill first, then remembers what worked for each model.",
                {"of": {"auto": "Auto", "prefill": "Prefill only", "instruction": "Instruction only"}},
            ),
            (
                "recaps",
                "Recaps in the chat list",
                "switch",
                "The model writes after a reply where the chat stands, in the same request as the suggested messages when those are on.",
                {"only": "you"},
            ),
            (
                "finish_jobs",
                "Finish pictures that were cut off",
                "switch",
                "Pictures that were still to be made when CalHarness closed are made once you open it again. When this is off, you are asked.",
                {"only": "you"},
            ),
            (
                "smart_titles",
                "Smart chat titles",
                "switch",
                "After the first reply, the model is asked for a short title. Titles you typed yourself are never changed.",
                {"only": "you"},
            ),
        ],
    ),
    (
        "Replies",
        "Thinking and tool calls",
        "How the model's work is summed up. How it is folded in the terminal is under Look and layout.",
        [
            (
                "summaries",
                "Generate summaries for “Worked” sections",
                "switch",
                "After a reply, each longer thought gets a sentence and the whole section a short headline. This happens in the background and stops when you send a message.",
                {},
            ),
            (
                "summary_model",
                "Model for summaries",
                "model",
                "Also used when you ask for a new title. A model that is not loaded is loaded first, which takes memory. Not every model server does that by itself.",
                {"empty": "Same model"},
            ),
            (
                "summary_min",
                "Summarise thoughts longer than",
                "number",
                "In characters. A shorter thought is shown as it is. 0 summarises every thought.",
                {"min": 0, "max": 100_000, "step": 20},
            ),
            (
                "summary_tokens",
                "Tokens read per summary",
                "number",
                "A longer thought is cut in the middle, so its beginning and its conclusion are read. More is slower.",
                {"min": 500, "max": 32_000, "step": 500},
            ),
        ],
    ),
    ("Tools and files", "Tools", "", []),
    (
        "Tools and files",
        "Approval of tool calls",
        "Who decides whether a call may run that would otherwise ask you.",
        [
            (
                "approval",
                "Calls that would ask you",
                "choice",
                "Auto-approve only lets through what is clearly harmless and wanted. A picture is made with what its card has chosen. You are still asked about the rest, and always about deleting, passwords, system settings, publishing and the like. What you turned off stays off. With Plan first the model only looks and writes a plan, and nothing is changed until you accept it.",
                {"of": {"ask": "Ask me", "auto": "Auto-approve", "plan": "Plan first"}},
            ),
            (
                "judge_url",
                "Address of a System One server",
                "text",
                "Such as Jev of TypeSafe, https://api.typesafe.ai/v1/systemone, or a program of your own with the same API. It gets your newest messages in the chat and the whole call. If the address is not on this computer, they leave it. When empty or not reachable, the model decides.",
                {"only": "admin", "placeholder": "None"},
            ),
            (
                "judge_key",
                "Its API key",
                "secret",
                "Never shown again. It is forgotten when the address changes to another server.",
                {"only": "admin", "when": "judge_url"},
            ),
            ("judge_model", "Its model", "text", "", {"only": "admin", "when": "judge_url"}),
            (
                "judge_threshold",
                "How sure it must be",
                "number",
                "From 0.5 to 1. Below this you are asked.",
                {"only": "admin", "when": "judge_url", "min": 0.5, "max": 1, "step": 0.01, "whole": False},
            ),
            (
                "judge_llm",
                "Model that decides without it",
                "model",
                "It is asked in a request of its own, which takes a moment for each call.",
                {"only": "admin", "empty": "The model of the chat"},
            ),
            (
                "judge_rules",
                "What it should know",
                "long",
                "In your own words, for example: installing packages with pnpm is fine. This cannot lift the fixed rules.",
                {"only": "admin", "placeholder": "Nothing"},
            ),
            (
                "judge_advice",
                "Recommendations for risky calls",
                "switch",
                "In chats with auto-approve. For a call that stays yours to decide, the model looks at it meanwhile and says what could go wrong, and where. When off, the question has an answer that asks for it.",
                {"only": "admin"},
            ),
        ],
    ),
    (
        "Tools and files",
        "When it needs you",
        "For how long something waits for your answer. How the terminal calls you is under Look and layout.",
        [
            (
                "attention_sound",
                "Play a sound",
                "switch",
                "On the page in the browser: two soft notes when something needs your answer.",
                {"only": "you"},
            ),
            (
                "answer_limit",
                "Seconds a tool waits for your answer",
                "number",
                "0 waits for as long as you need. Without an answer in time the call is not allowed, and the model is told so. Under Tools each tool can have its own.",
                {"min": 0, "max": 86_400, "step": 30},
            ),
        ],
    ),
    (
        "Tools and files",
        "Files",
        "Taking back what the model changed, and what happens to files nothing uses.",
        [
            (
                "undo_files",
                "Be able to undo what the model changes in files",
                "switch",
                "Each reply can then put its files back. Only the lines that were replaced are kept, compressed, in CalHarness's own database: no copies of your files. When off, nothing is written for this. What a command changes cannot be undone.",
                {},
            ),
            (
                "undo_mb",
                "At most this many MB for that",
                "number",
                "For all chats. Above it, the oldest changes can no longer be undone.",
                {"only": "admin", "min": 1, "max": 1000},
            ),
            (
                "auto_update",
                "Update CalHarness at the next start",
                "switch",
                "A newer version is fetched by itself and put in place the next time CalHarness starts. It never restarts for that. When off, administrators are only told. CALHARNESS_DISABLE_AUTOUPDATE and CALHARNESS_DISABLE_UPDATES in the file .env count more.",
                {"only": "admin"},
            ),
            (
                "update_channel",
                "Updates to look for",
                "choice",
                "Pre-releases come sooner and are tried less. Stable versions count for both.",
                {"only": "admin", "of": {"stable": "Stable", "prerelease": "Pre-release"}},
            ),
            (
                "delete_unused_files",
                "Delete files that nothing uses any more",
                "switch",
                "When you take away an image, a message or a chat, its files are deleted too, also from the Library, unless something else still uses them. A file you moved out of the folder Attachments, described or changed always stays. When off, everything stays.",
                {"only": "admin"},
            ),
            (
                "library_summaries",
                "Describe the files of the Library",
                "switch",
                "While nothing else is to do, the model writes a short summary and tags for each text and image, so that you and it find them again. It stops the moment you need the model, and goes on later from where it was. Only a model that is loaded already is used, and images need one that can see.",
                {"only": "admin"},
            ),
            (
                "library_idle",
                "Minutes of quiet before that",
                "number",
                "Nothing written, clicked or changed here, and no other program using the model, as far as that is known.",
                {"only": "admin", "when": "library_summaries", "min": 1, "max": 1440},
            ),
            (
                "library_size_colours",
                "Colour large sizes in the Library",
                "switch",
                "The space that folders and files take on the drive. Off shows them all in grey.",
                {"only": "you"},
            ),
            (
                "library_size_yellow",
                "Yellow from this many GB",
                "number",
                "",
                {"only": "you", "when": "library_size_colours", "min": 1, "max": 100_000},
            ),
            (
                "library_size_red",
                "Red from this many GB",
                "number",
                "",
                {"only": "you", "when": "library_size_colours", "min": 1, "max": 100_000},
            ),
            (
                "library_token_colours",
                "Colour large numbers of tokens in the Library",
                "switch",
                "An estimate of what a model would read. Off shows them all in grey.",
                {"only": "you"},
            ),
            (
                "library_token_yellow",
                "Yellow from this many tokens",
                "number",
                "",
                {"only": "you", "when": "library_token_colours", "min": 1000, "max": 1_000_000_000},
            ),
            (
                "library_token_red",
                "Red from this many tokens",
                "number",
                "",
                {"only": "you", "when": "library_token_colours", "min": 1000, "max": 1_000_000_000},
            ),
            (
                "library_shared",
                "The model in “All workspaces” of the Library",
                "choice",
                "What it changes there is changed in each workspace. In a workspace with a password you are always asked.",
                {
                    "only": "you",
                    "of": {"ask": "Asks before it changes something", "allow": "May change it", "never": "Only reads"},
                },
            ),
        ],
    ),
    (
        "Tools and files",
        "Web search",
        "Whether the model may search the web and read pages, and who is asked.",
        [
            (
                "web_searxng",
                "Your own SearXNG",
                "text",
                "Its address, such as http://127.0.0.1:8888. The most private way: it is asked first, and passes your words on without saying who you are. Its settings.yml needs json below search, formats.",
                {"only": "admin", "placeholder": "None"},
            ),
            (
                "web_engines",
                "Search engines",
                "choices",
                "Each gets the words and the address of your network. DuckDuckGo often refuses programs, above all behind a VPN. Then the next one is asked. Exa answers most reliably. It is a company that makes a search engine for AI models, and without a key it answers a limited number of searches.",
                {"only": "admin", "of": {"duckduckgo": "DuckDuckGo", "exa": "Exa"}},
            ),
        ],
    ),
    (
        "Tools and files",
        "Goals",
        "How long a chat works on a goal by itself, and who says that it is reached. /goal sets one.",
        [
            (
                "goal_check",
                "Who says that a goal is reached",
                "choice",
                "The check is a short question of its own, to a model that did not do the work and only goes by what the chat shows. After every turn it is asked more often, which costs time on one graphics card.",
                {
                    "of": {
                        "model": "The model itself",
                        "checked": "The model, and then it is checked",
                        "always": "Checked after every turn",
                    }
                },
            ),
            ("goal_model", "Model that checks", "model", "", {"empty": "The model of the chat"}),
            (
                "goal_turns",
                "Turns until it stops",
                "number",
                "Then there is one last turn that sums up. 0 is no limit. Letting it go on counts from the start again.",
                {"min": 0, "max": 1000},
            ),
            (
                "goal_minutes",
                "Minutes until it stops",
                "number",
                "Without the time it waits for you. 0 is no limit.",
                {"min": 0, "max": 10_080, "step": 10},
            ),
        ],
    ),
    (
        "Tools and files",
        "Limits",
        "How far the tools may go in one reply.",
        [
            ("max_steps", "Tool steps per reply", "number", "", {"min": 1, "max": 200}),
            (
                "agent_steps",
                "Tool steps per sub-agent",
                "number",
                "Then it sums up what it found and what is missing.",
                {"min": 1, "max": 1000, "step": 10},
            ),
            (
                "agents_at_once",
                "Sub-agents at the same time",
                "number",
                "Others wait. More only helps if the model server answers several requests at once.",
                {"min": 1, "max": 8},
            ),
            ("tool_timeout", "Seconds per tool call", "number", "", {"min": 1, "max": 3600, "step": 10}),
            (
                "tool_result_limit",
                "Characters per tool result",
                "number",
                "Longer results are cut before the model gets them.",
                {"min": 1000, "max": 1_000_000, "step": 1000},
            ),
        ],
    ),
    (
        "CalHarness",
        "Name of this server",
        "What stands in the tab of the browser, above the sign-in, and where a new chat begins.",
        [
            ("title", "Title", "text", "For everyone who is signed in.", {"only": "admin", "limit": 80}),
            (
                "titles_linked",
                "Linked",
                "switch",
                "Both titles are the same, so visitors see the title as well.",
                {"only": "admin"},
            ),
            (
                "public_title",
                "Public title",
                "text",
                "For everyone who is not signed in. A shared chat shows its own title.",
                {"only": "admin", "limit": 80, "unless": "titles_linked"},
            ),
        ],
    ),
    (
        "CalHarness",
        "Monitor",
        "What the monitor page may read, and how often it measures.",
        [
            (
                "monitor_log",
                "Read timings from LM Studio's log",
                "switch",
                "LM Studio only writes there how far it is with reading a prompt and how much it could reuse. This also shows the time left in a chat. Only timings are read, never what was written. It works when LM Studio runs on this computer.",
                {"only": "admin", "feature": "log"},
            ),
            (
                "monitor_seconds",
                "Seconds between measurements",
                "number",
                "Nothing is measured while the monitor is closed.",
                {"only": "admin", "min": 1, "max": 10},
            ),
            (
                "energy_price",
                "Electricity price per kWh",
                "number",
                "Shows what your replies cost, from what the graphics card draws while CalHarness waits for them. The rest of the computer is not measured. A new price counts for earlier days too. 0 shows no cost.",
                {"only": "admin", "min": 0, "max": 1000, "step": 0.01, "whole": False},
            ),
            (
                "energy_currency",
                "Currency",
                "choice",
                "",
                {
                    "only": "admin",
                    "of": {
                        "": "Automatic",
                        **{
                            c: c
                            for c in "GBP EUR USD CAD AUD NZD CHF SEK NOK DKK PLN CZK HUF JPY CNY KRW INR BRL MXN ZAR".split()
                        },
                    },
                },
            ),
        ],
    ),
]
SAMPLING: list[tuple[str, str, dict[str, Any]]] = [
    (
        "temperature",
        "Temperature",
        {"min": 0, "max": 2, "step": 0.05, "begin": 0.8, "hint": "Higher is freer, lower is more predictable."},
    ),
    ("top_p", "Top P", {"min": 0, "max": 1, "step": 0.01, "begin": 0.95}),
    ("repeat_penalty", "Repeat penalty", {"min": 0, "max": 2, "step": 0.01, "begin": 1}),
    ("top_k", "Top K", {"min": 0, "max": 1000, "whole": True, "begin": 40}),
    (
        "max_tokens",
        "Max tokens",
        {"min": 1, "max": 1_000_000, "whole": True, "step": 100, "begin": 1000, "hint": "The longest a reply can get."},
    ),
    (
        "seed",
        "Seed",
        {
            "min": 0,
            "max": 2_147_483_647,
            "whole": True,
            "begin": 0,
            "hint": "The same seed with the same request gives the same reply, where the model server can do that.",
        },
    ),
]
# Older than the other settings of a chat, with a place of their own in it.
COLUMNS = {"system_prompt": "system_prompt", "ui_mode": "ui_mode", "default_model": "model", "sampling": "sampling"}
KEYS = {key: (section, field) for _, section, _, fields in SECTIONS for field in fields for key in [field[0]]}


def own_value(chat: dict[str, Any], key: str) -> Any:
    """What a chat sets for itself, or None where it follows the settings of its user."""
    return (
        (chat.get(COLUMNS[key]) or None if key != "system_prompt" else chat.get("system_prompt"))
        if key in COLUMNS
        else (chat.get("overrides") or {}).get(key)
    )


def change_of(key: str, value: Any) -> dict[str, Any]:
    """The same as a change of the chat. None is the way back."""
    return (
        {COLUMNS[key]: value if key != "sampling" or value else {}} if key in COLUMNS else {"overrides": {key: value}}
    )


def shown(app: Any, key: str, value: Any) -> str:
    """A value in the words of its field."""
    _, (_, _, kind, _, more) = KEYS.get(key, ("", ("", "", "", "", {})))
    if key == "sampling":
        return ", ".join(f"{label} {value[k]}" for k, label, _ in SAMPLING if k in value) or f"{SERVER} values"
    if kind == "switch":
        return "On" if value else "Off"
    if kind == "model":
        return app.name_of(value) if value else more["empty"]
    if kind == "choice":
        return more["of"].get(value, str(value))
    return one_line(str(value), 80) or "Empty"


def web_of(servers: list[dict[str, Any]]) -> dict[str, Any] | None:
    return next((s for s in servers if s["id"] == WEB), None)


def possible(app: Any, more: dict[str, Any]) -> bool:
    """Not what the model server cannot do, once it is known which one it is."""
    server = app.model_server
    return not server or "feature" not in more or more["feature"] in server.get("features", [])


class Section(Form):
    """One part of the settings, for the user or for the open chat."""

    def __init__(self, place: str, name: str, chat: str | None = None, at: str = ""):
        super().__init__(name, place)
        self.name_, self.chat, self.wanted = name, chat, at
        self.group, _, self.about, self.fields = next(s for s in SECTIONS if s[1] == name)
        self.more: dict[str, Any] = {}  # What else the server says about it.

    @property
    def one(self) -> dict[str, Any]:
        app: Any = self.app
        return app.chat.info if self.chat and app.chat_id == self.chat else {}

    async def fetch(self) -> None:
        app: Any = self.app
        app.settings = await self.get("/settings")
        if self.chat and self.name_ == "Model and prompt" and self.one.get("mount_id"):
            self.more["project"] = await self.get(f"/chats/{self.chat}/project")
        if self.name_ == "Files" and not self.chat and app.me.get("admin"):
            self.more["undo"] = await self.get("/file-changes")
        if self.name_ == WEB_SEARCH:
            self.more["web"] = web_of((await self.get("/servers"))["servers"])

    async def drawn(self) -> None:
        if self.wanted and self.rows():
            name, self.wanted = self.wanted, ""
            self.call_after_refresh(self.go_to, name)

    async def give(self, key: str, value: Any) -> Any:
        """Where it counts, and shown at once."""
        app: Any = self.app
        if self.chat:
            if (
                got := await app.ask("PATCH", f"/chats/{self.chat}", change_of(key, value))
            ) and app.chat_id == self.chat:
                app.chat.info = {**app.chat.info, **got}
                app.say()
        elif got := await app.ask("PATCH", "/settings", {key: value}):
            app.settings = got
            app.say()
        return got

    def field_of(self, spec: tuple[str, str, str, str, dict[str, Any]]) -> dict[str, Any] | None:
        app: Any = self.app
        key, label, kind, hint, more = spec
        settings, only, how = app.settings, more.get("only"), (app.settings.get("fixed") or {}).get(key)
        if (
            self.chat
            and only
            or only == "admin"
            and not app.me.get("admin")
            or how == "hidden"
            or not possible(app, more)
            or key not in settings
            or more.get("when")
            and not settings.get(more["when"])
            or more.get("unless")
            and settings.get(more["unless"])
        ):
            return None
        own, usual, whose, home = own_value(self.one, key) if self.chat else None, settings[key], "By default", None
        if self.chat and key in ("system_prompt", "default_model"):
            w = app.workspace
            home = (
                inherited(w, self.one, key)
                if key == "system_prompt"
                else (w["defaults"]["model"], w["name"])
                if w and w["defaults"].get("model")
                else None
            )
            usual, whose = (home[0], f"In “{home[1]}”") if home else (usual, whose)
        value = usual if own is None else own
        out: dict[str, Any] = {
            "name": key,
            "label": "Model of this chat" if self.chat and key == "default_model" else label,
            "hint": hint,
            "value": value,
            "off": LOCKED if how else "",
            "kind": kind,
            "save": lambda v: self.give(key, v),
            **{k: more[k] for k in ("min", "max", "step", "placeholder", "limit") if k in more},
        }
        if kind == "number":
            out["whole"] = more.get("whole", True)
            out["save"] = lambda v: self.give(key, usual if v is None else v)
        elif kind in ("choice", "choices"):
            out["options"] = [{"value": v, "label": name} for v, name in more["of"].items()]
        elif kind == "model":
            out = {
                **app.model_field(key, out["label"], value, more["empty"], out["save"]),
                "hint": hint,
                "off": out["off"],
            }
        elif kind == "models":
            names = {m["id"]: m["name"] for m in app.models}
            out |= {
                "kind": "choices",
                "options": [
                    {"value": id, "label": names.get(id) or app.name_of(id)} for id in dict.fromkeys([*value, *names])
                ],
            }
        elif kind == "paths":
            out |= {
                "kind": "long",
                "value": "\n".join(value),
                "save": lambda v: self.give(key, [p.strip() for p in v.split("\n") if p.strip()]),
            }
        if self.chat and own is not None:
            out |= {
                "changed": True,
                "note": f"Only in this chat. {whose}: {shown(app, key, usual)}",
                "reset": lambda: self.give(key, None),
            }
        elif home:
            out["note"] = f"This is the one of “{home[1]}”. A change counts only for this chat."
        elif not self.chat and key in (settings.get("usual") or {}):
            out |= {
                "note": f"For everyone: {shown(app, key, settings['usual'][key])}",
                "reset": lambda: self.give(key, None),
            }
        elif not self.chat and not only and app.chat.info and own_value(app.chat.info, key) is not None:
            out["note"] = f"The open chat has its own: {shown(app, key, own_value(app.chat.info, key))}"
        return out

    def sampling(self) -> list[dict[str, Any]]:
        app: Any = self.app
        usual, how = app.settings.get("sampling") or {}, (app.settings.get("fixed") or {}).get("sampling")
        mine = (self.one.get("sampling") or {}) if self.chat else usual
        if how == "hidden":
            return []

        def save(key: str) -> Callable[[Any], Any]:
            now = (self.one.get("sampling") or {}) if self.chat else app.settings.get("sampling") or {}
            return lambda v: self.give("sampling", {k: x for k, x in {**now, key: v}.items() if x is not None})

        out = []
        for key, label, more in SAMPLING:
            has = key in mine
            back = {"reset": lambda key=key: save(key)(None)} if has else {}
            out.append(
                {
                    "kind": "number",
                    "name": key,
                    "label": label,
                    "value": mine.get(key),
                    "placeholder": SERVER,
                    "off": LOCKED if how else "",
                    **({"usual": usual[key]} if self.chat and key in usual else {}),
                    "save": save(key),
                    "changed": bool(self.chat and has),
                    **more,
                    **back,
                }
            )
        return out

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        out: list[dict[str, Any]] = [{"kind": "text", "text": self.about, "tone": "muted"}]
        if self.name_ == "Sampling":
            return out + self.sampling()
        if self.name_ == WEB_SEARCH:
            out += self.web_switches()
        if self.name_ != WEB_SEARCH or (self.more.get("web") or {}).get("enabled"):
            out += [f for spec in self.fields if (f := self.field_of(spec))]
        if notes := self.more.get("project") if self.chat else None:
            if notes["on"]:
                said = (
                    f"This chat follows {notes['used']}."
                    + (" It has changed since." if notes["there"] else " It is gone now.") * bool(notes["changed"])
                    if notes["used"]
                    else f"{notes['there']} is not used in this chat yet."
                    if notes["there"]
                    else "There is no AGENTS.md or CLAUDE.md in this mount."
                )
                out.append({"kind": "text", "text": said, "tone": "muted"})
                if notes["changed"]:
                    out.append(
                        {
                            "kind": "button",
                            "id": "project",
                            "label": "Read it again" if notes["used"] else "Use it",
                            "key": "r",
                            "hint": "The model has to read the whole chat again",
                            "run": lambda: self.act("POST", f"/chats/{self.chat}/project"),
                        }
                    )
        if self.name_ == "Files" and self.chat and (w := app.workspace):
            if w["mounts"]:
                out.append({"kind": "heading", "text": "What this chat may do in the folders of this computer"})
            for m in w["mounts"]:
                up = inherited(w, self.one, "access")
                usual = up[0] if up and m["id"] == self.one.get("mount_id") else ""
                has = (self.one.get("access") or {}).get(m["id"])
                out.append(
                    access_field(
                        f"mount {m['id']}",
                        m["name"],
                        usual if has is None else has,
                        lambda v, m=m: self.access(m["id"], v),
                        hint=m["path"],
                        off="" if app.me.get("computer") else "You may not use the files of this computer.",
                    )
                )
        if (kept := self.more.get("undo")) and kept["changes"]:
            out.append(
                {
                    "kind": "button",
                    "id": "forget",
                    "label": "Forget what is kept for undoing",
                    "key": "f",
                    "danger": True,
                    "hint": f"{kept['changes']:,} changes, {max(1, round(kept['bytes'] / 1000)):,} KB. They can no longer be undone then.",
                    "run": lambda: self.act("DELETE", "/file-changes", said="They are forgotten"),
                }
            )
        if (
            self.name_ == "Approval of tool calls"
            and app.me.get("admin")
            and not self.chat
            and app.settings.get("judge_url")
        ):
            out.append(
                {
                    "kind": "button",
                    "id": "try",
                    "label": "Try the System One server",
                    "key": "t",
                    "hint": "Asks it about a harmless example",
                    "run": self.try_judge,
                }
            )
        if len(out) == 1:
            out.append({"kind": "text", "text": "There is nothing here that you can change.", "tone": "muted"})
        return out

    def web_switches(self) -> list[dict[str, Any]]:
        """The web is a source of tools like any other, so these two are kept there and not in the settings."""
        if not (web := self.more.get("web")):
            return []

        async def save(changes: dict[str, Any]) -> Any:
            got = await self.app.ask("PATCH", f"/servers/{WEB}", changes)  # type: ignore[attr-defined]
            if got:
                self.app.servers = got["servers"]  # type: ignore[attr-defined]
                self.more["web"] = web_of(got["servers"])
                self.app.say()  # type: ignore[attr-defined]
            return got

        out = [
            {
                "kind": "switch",
                "name": "enabled",
                "label": "Web search",
                "hint": "The model can search the web and read pages. The search words and the addresses of the pages leave this computer, through the network it uses now. You are asked first, until you allow it for good.",
                "value": web["enabled"],
                "save": lambda v: save({"enabled": v}),
            }
        ]
        if web["enabled"]:
            out.append(
                {
                    "kind": "switch",
                    "name": "by_default",
                    "label": "On in new chats",
                    "hint": "/web turns it on or off for one chat.",
                    "value": web["by_default"],
                    "save": lambda v: save({"by_default": v}),
                }
            )
        return out

    async def access(self, mount: str, value: str) -> Any:
        app: Any = self.app
        if (
            got := await app.ask("PATCH", f"/chats/{self.chat}", {"access": {mount: value}})
        ) and app.chat_id == self.chat:
            app.chat.info = {**app.chat.info, **got}
        return got

    def try_judge(self) -> None:
        async def go() -> None:
            self.app.tell("Asking…")  # type: ignore[attr-defined]
            if got := await self.app.ask("POST", "/judge/try", wait=120):  # type: ignore[attr-defined]
                self.app.tell(f"It works. It is {round(got['sure'] * 100)}% sure that a harmless example is safe.")  # type: ignore[attr-defined]

        self.app.run_worker(go())


class Settings(Form):
    """All parts of the settings, for the user or for the open chat."""

    def __init__(self, place: str, chat: str | None = None):
        super().__init__("Settings", place)
        self.chat = chat
        self.plugins: list[dict[str, Any]] = []

    async def fetch(self) -> None:
        app: Any = self.app
        app.settings = await self.get("/settings")
        self.plugins = (await self.get("/plugins" + (f"?chat={self.chat}" if self.chat else "")))["plugins"]

    def changed(self, name: str) -> int:
        """How many things of it the chat does its own way."""
        info = self.app.chat.info  # type: ignore[attr-defined]
        if name == "Sampling":
            return len(info.get("sampling") or {})
        if name == "Tools":
            return (
                bool(info.get("servers"))
                + bool((info.get("overrides") or {}).get("tool_policy"))
                + bool((info.get("overrides") or {}).get("knowledge_off"))
            )
        return sum(
            own_value(info, key) is not None
            for key, (section, field) in KEYS.items()
            if section == name and not field[4].get("only")
        )

    def sections(self) -> list[tuple[str, str, str]]:
        """Those with something in them for this user."""
        app: Any = self.app
        admin, fixed, out = app.me.get("admin"), app.settings.get("fixed") or {}, []
        for group, name, about, fields in SECTIONS:
            mine = [
                key
                for key, *_, more in fields
                if fixed.get(key) != "hidden"
                and not (more.get("only") == "admin" and not admin)
                and not (self.chat and more.get("only"))
                and possible(app, more)
            ]
            if mine or name == "Sampling" and fixed.get("sampling") != "hidden" or name == "Files" and self.chat:
                out.append((group, name, about))
        return out

    def parts(self) -> list[dict[str, Any]]:
        app: Any = self.app
        out: list[dict[str, Any]] = []
        if app.chat_id and app.chat.info:

            async def turn(to: str) -> bool:
                self.chat, self.at = app.chat_id if to == "chat" else None, ("element", "scope\0")
                self.load(quiet=True)
                return True

            out.append(
                {
                    "kind": "tabs",
                    "name": "scope",
                    "value": "chat" if self.chat else "you",
                    "options": [
                        {"value": "you", "label": "For all your chats"},
                        {"value": "chat", "label": "This chat only"},
                    ],
                    "save": turn,
                }
            )
        elif app.workspace_id:
            out.append(
                {
                    "kind": "button",
                    "id": "set-up",
                    "label": "Set up the new chat…",
                    "key": "n",
                    "hint": "Its own settings, before its first message. It then stands in the list already.",
                    "run": app.set_up,
                }
            )
        links: dict[str, list[dict[str, Any]]] = {
            "Model": [],
            "Replies": [],
            "Tools and files": [],
            "Plugins": [],
            "CalHarness": [],
        }
        for group, name, about in self.sections():
            n = self.changed(name) if self.chat else 0
            links[group].append(
                {
                    "kind": "link",
                    "name": name,
                    "label": name,
                    "value": f"{n} of its own" if n else "" if self.chat else about,
                    "hint": about,
                    "run": lambda name=name: app.go(Section(self.place, name, self.chat)),
                }
            )
        if not self.chat:
            links["Model"].append(
                {
                    "kind": "link",
                    "name": "Models",
                    "label": "Models",
                    "value": "Load and unload them",
                    "hint": "The models of the model server.",
                    "run": app.open_models,
                }
            )
        n = self.changed("Tools") if self.chat else 0
        links["Tools and files"].insert(
            0,
            {
                "kind": "link",
                "name": "Tools",
                "label": "Tools",
                "value": f"{n} of its own" if n else "Programs the model can call, and what each one is allowed to do.",
                "hint": "Programs the model can call, and what each one is allowed to do.",
                "run": lambda: app.open_tools(self.chat),
            },
        )
        if app.me.get("admin"):
            links["Plugins"] = app.plugin_links(self.plugins, self.chat, self)
        if not self.chat:
            links["CalHarness"] += [
                {
                    "kind": "link",
                    "name": "Look and layout",
                    "label": "Look and layout",
                    "value": "Colours, what is shown and the keys of the terminal",
                    "run": app.change_look,
                },
                {
                    "kind": "link",
                    "name": "This workspace",
                    "label": "This workspace",
                    "value": one_line((app.workspace or {}).get("name") or "", 60),
                    "hint": "Its name, mounts, system prompt, model, Library and password.",
                    "run": app.go_workspace,
                },
                {
                    "kind": "link",
                    "name": "Your account",
                    "label": "Your account",
                    "value": one_line(app.me.get("name") or "", 60),
                    "hint": "Your name, how you sign in, and where.",
                    "run": app.open_account,
                },
                {
                    "kind": "link",
                    "name": "Shared links",
                    "label": "Shared links",
                    "value": "Chats and files that others can open",
                    "run": app.open_links,
                },
                {
                    "kind": "link",
                    "name": "About CalHarness",
                    "label": "About CalHarness",
                    "value": "Which version is running, and where it keeps your data",
                    "run": app.open_about,
                },
            ]
        for group, rows in links.items():
            if rows:
                out += [{"kind": "heading", "text": group}, *rows]
        return out

    def find(self) -> None:
        """Every setting there is, wherever it stands."""
        app: Any = self.app
        rows = []
        for _, name, _ in self.sections():
            fields = [
                (k, label, hint)
                for k, label, _, hint, more in next(s[3] for s in SECTIONS if s[1] == name)
                if not (self.chat and more.get("only"))
                and not (more.get("only") == "admin" and not app.me.get("admin"))
                and possible(app, more)
            ]
            fields = [(k, label, more.get("hint", "")) for k, label, more in SAMPLING] if name == "Sampling" else fields
            rows += [
                Command(
                    k,
                    name,
                    label,
                    lambda name=name, k=k: app.go(Section(self.place, name, self.chat, k)),
                    words=clean(hint),
                )
                for k, label, hint in fields
            ]
        rows += [
            Command(p["label"], "More", p["label"], p["run"], words=clean(p.get("hint") or p.get("value") or ""))
            for p in self.parts()
            if p["kind"] == "link" and p["label"] not in {n for _, n, _ in self.sections()}
        ]
        app.push_screen(Palette(rows, title="Find a setting"), lambda c: app.start(c) if c else None)
