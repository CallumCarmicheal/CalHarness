<img src="web/public/icon.svg" width="56" align="left" alt="">

# CalHarness

A small chat app for the models on your own computer, in the browser and in the terminal.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/chat-dark.png">
  <img src="docs/media/chat-light.png" alt="A chat about a project. The reply is a dashboard with a list of numbers, a warning and three charts.">
</picture>

CalHarness sits between you and a model server such as [LM Studio](https://lmstudio.ai). It keeps your chats, decides what goes into the context, runs tools for the model, and asks before anything you might regret. No cloud, no telemetry, nothing to sign up for.

It began as a chat window for one person who wanted to see what the model sees. It has grown a lot since, but the Python side is still about 100 MB, with no Docker and no PyTorch.

## Start

You need [Python 3.11](https://www.python.org/downloads/) or newer, and a model server that is running.

1. Download a release and unpack it into a folder of its own.
2. Double-click `start.bat`. On Linux and macOS, run `sh start.sh`.
3. The page opens at <http://127.0.0.1:8765>, and asks for your name and where the model server is.

The first start takes about a minute, as it fetches the Python packages. Your chats and settings go into the folder `data`. To update, unpack a newer release over the old one.

<details>
<summary>From the source</summary>

A clone comes without the built page, so `start.bat` and `start.sh` build it first. That takes [pnpm](https://pnpm.io/installation), which brings the right Node by itself. Without pnpm they use npm, then yarn or bun. `CALHARNESS_PAGE_TOOL=yarn` in `.env` lets you choose.

Only pnpm gets the exact versions this was tested with. The others may pick slightly newer packages.

</details>

## What it does

**Replies that are more than text.** A model can answer with tables, charts, forms and pictures, written in [OpenUI](https://github.com/thesysdev/openui). A form sends its answers back to the model.

**Tools, with your say.** MCP servers, files and commands in the folders you open, web search, and a Library of files that the model can read and write. Each tool is allowed, asked for or off.

**You see how it got there.** Thoughts and tool calls fold into one line that says what was done. Open the line to see the steps, and a step to see what went in and what came out.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/steps-dark.png">
  <img src="docs/media/steps-light.png" alt="The opened steps of a reply: three thoughts, each with a summary, two files that were read and one search.">
</picture>

**A chat you can take apart.** Edit any message, including the model's. Retry a reply and keep both, fork a chat, pin what must not be forgotten, or read the exact text the model was sent.

**Pictures with Forge.** The model writes the prompt, you change what you like and press Generate. This is a plugin for [Stable Diffusion WebUI Forge](https://github.com/lllyasviel/stable-diffusion-webui-forge), and [you can write your own](docs/PLUGINS.md).

**More than one person.** Everyone gets a login and their own chats, and can share one with another user or by link.

### Before something goes wrong

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/question-dark.png">
  <img src="docs/media/question-light.png" alt="The app asks before a command runs. It shows that a stray semicolon would delete a whole folder, and recommends not to allow it.">
</picture>

With auto-approve on, a model looks at each tool call and lets the harmless ones through. Deleting, passwords and changes to the system always stay with you, and come with a second opinion on what could go wrong. That opinion is a model's too, so read the command yourself. [How it decides](docs/AUTO-APPROVE.md)

### In the terminal

<img src="docs/media/terminal.png" alt="The same chat in the terminal, with its charts and table drawn as text.">

`calharness.bat`, or `sh calharness.sh`, opens the same chats in a terminal while the server runs. It works by keyboard alone and by mouse. Scripts can use it as well:

```sh
git diff | sh calharness.sh ask "Write a commit message for this"
```

The terminal is younger than the page. The monitor, the admin center and a few other things are only in the browser for now.

## How it fits together

<img src="docs/media/parts.svg" alt="The browser and the terminal talk to the CalHarness server, which talks to the model server, tools and Forge.">

The page and the terminal only show things. The work happens in the server, so both behave the same.

| Model server | |
|---|---|
| LM Studio | Loading models, live progress, queue |
| Strata | Loading models, live progress |
| Anything else with the OpenAI API | Chat and tools |

## Safety

- It listens on your own computer only, until you change that in `.env`. Everyone signs in with a password.
- **A command that you allow can do whatever you can do.** There is no sandbox. The same is true for plugins.
- Accounts keep the chats of several people apart in the app. They do not stop somebody who can open the files on the disk, which are not encrypted.
- Nothing leaves the computer unless you turn it on: web search, a tool that goes online, or a link you share.

[.env.example](.env.example) lists what can be set before the start: port, data folder, HTTPS and access from your network.

## State of things

It is used every day on Windows 11 with an NVIDIA card. Linux gets less testing, and macOS has not been tried. Much of the code was written with AI. More than a thousand tests keep an eye on it, but expect rough edges.

## Working on it

| | |
|---|---|
| `server/` | Python: Starlette and SQLite |
| `web/` | The page: React and TypeScript |
| `tui/` | The terminal: Textual |
| `plugins/` | Plugins that come with it |
| `tests/` | With stand-ins for the model server and Forge, so no real one is needed |

[docs/WORKING.md](docs/WORKING.md) has the commands and the style, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) the reasons behind things, and [docs/TODO.md](docs/TODO.md) what is next.

## Licence

[MIT](LICENSE). What it is built with is in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
