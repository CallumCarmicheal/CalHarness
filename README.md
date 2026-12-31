<div align="center">

<img src="web/public/icon.svg" width="72" alt="">

# CalHarness

A small chat app for the models that run on your own computer.<br>
In the browser and in the terminal, without Docker, a cloud or telemetry.

![License: MIT](https://img.shields.io/badge/license-MIT-c2703d)
![Python 3.11 or newer](https://img.shields.io/badge/python-3.11%2B-c2703d)
![Windows and Linux](https://img.shields.io/badge/runs%20on-Windows%20%7C%20Linux-c2703d)

[Get started](#getting-started) · [More pictures](#a-closer-look) · [What it cannot do yet](#what-it-cannot-do-yet) · [Comparison](#compared-with-other-apps)

</div>

<img src="docs/media/chat.png" alt="A chat about a project. The reply is a dashboard with a list, a warning and three charts, and one slice of the pie chart has its menu open. The settings of the chat are on the right.">

CalHarness sits between you and a model server such as [LM Studio](https://lmstudio.ai). It keeps your chats, decides what goes into the context and runs tools for the model. Installed, it takes up about 110 MB.

## What it does

- **Answers with more than text.** Replies can have charts, tables and forms you can click, as in the picture above.
- **Uses tools, and asks first.** MCP servers, web search, and reading, editing and running things in folders you choose.
- **Shows what the model sees.** Look at the exact text it was sent, and what fills up the context.
- **Lets you change anything.** Edit any message, including the model's, keep several versions of a reply, or fork the chat.
- **Keeps long chats going.** When the context fills up, older messages become notes. You can read them, delete them or have them written anew, and the messages themselves stay.
- **Remembers.** For one chat or a whole workspace. You can read, change and delete all of it.
- **Makes images** with [Forge](https://github.com/lllyasviel/stable-diffusion-webui-forge). The model writes the prompt, you edit it and press Generate.
- **Hands work to sub-agents,** several at once or in the background while you go on chatting. It can also work towards a goal over several turns.
- **Works for more than one person.** Everyone has their own login and chats, and can share them.
- **Watches your hardware.** Speed, graphics card, memory, and what a reply cost in electricity.
- **Runs in a terminal too,** with the same chats, by keyboard or mouse.

## A closer look

| <a href="docs/media/forge-sets.png"><img src="docs/media/small-forge-sets.jpg" alt="One prompt of a lake with four versions: clear sunset, thunderstorm, winter and starry night, with the four pictures beside each other."></a> | <a href="docs/media/terminal-forge.png"><img src="docs/media/small-terminal-forge.jpg" alt="The same chat in the terminal, with the picture in it."></a> | <a href="docs/media/monitor.png"><img src="docs/media/small-monitor.jpg" alt="The monitor: writing and reading speed, load, memory, temperature and power of the graphics card, and the memory each program uses."></a> |
|:---:|:---:|:---:|
| Four versions of one image | The same chats in a terminal | What your hardware is doing |

The rest is folded, so that you can open what interests you.

<details>
<summary><b>Tools, and what you are asked before they run</b></summary>
<br>

You decide for each tool whether it runs, asks first, or is off. Thoughts and tool calls are folded into one line. Click it to see each step:

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/steps-dark.png"><img src="docs/media/steps-light.png" alt="The opened steps of a reply: three thoughts, each with a summary, two files that were read, a search and an agent."></picture>

If clicking "allow" all day gets old, turn on auto-approve. A model then checks each call and lets the harmless ones through. You are still asked about deleting, passwords and system settings, with a note on what could go wrong:

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/media/question-dark.png"><img src="docs/media/question-light.png" alt="The app asks before a command runs. It shows that a stray semicolon would delete a whole folder, and recommends not to allow it."></picture>

The note comes from a model too, so read the command before you allow it. [docs/AUTO-APPROVE.md](docs/AUTO-APPROVE.md) explains how it decides.

For larger changes there is "Plan first": the model only looks and writes a plan, and changes nothing until you accept it. Commands that take long can run in the background, with their output and a stop button.

</details>

<details>
<summary><b>Images with Forge</b></summary>
<br>

The model writes a prompt, you edit it and press Generate. Forge runs as a plugin, and [docs/PLUGINS.md](docs/PLUGINS.md) shows how to write your own.

<img src="docs/media/forge.png" alt="An image prompt in a chat, with what to keep out, ideas for changes, the size and the Generate button. The finished picture of a mountain lake is below it.">

If you would rather choose the details yourself, ask for a mixer. The model suggests options, and the prompt changes as you pick them:

<img src="docs/media/forge-mixer.png" alt="A prompt mixer for a cabin by a lake, with a row each for season, time of day, weather and camera. The picked options are marked in the prompt in the same colours.">

One prompt can also have several versions. Each only says what is different, and the pictures end up side by side:

<img src="docs/media/forge-sets.png" alt="One prompt of a lake with four versions: clear sunset, thunderstorm, winter and starry night, with the four pictures beside each other.">

Forge gets one picture at a time, and the rest wait in CalHarness. You can change their order, pause them, and see roughly when each will be done.

</details>

<details>
<summary><b>Terminal</b></summary>
<br>

Everything can be reached by keyboard or mouse. Terminals that support Sixel or the kitty protocol show pictures too. The monitor and the admin center are only in the browser so far.

<img src="docs/media/terminal-forge.png" alt="The same chat in the terminal, with the picture in it.">

</details>

<details>
<summary><b>Monitor</b></summary>
<br>

How fast the model reads and writes, what the graphics card is doing, how full the context is and what a reply cost in electricity. Graphics card readings need an NVIDIA card.

<img src="docs/media/monitor.png" alt="The monitor: writing and reading speed, load, memory, temperature and power of the graphics card, and the memory each program uses.">

The numbers in this picture are sample data, not a benchmark. It shows my fork of Strata, and LM Studio works there too.

</details>

The chats in the pictures are examples, but the images in them really came from Forge.

## Getting started

You need [Python 3.11](https://www.python.org/downloads/) or newer and a running [model server](#model-servers).

1. Download a [release](https://github.com/CallumCarmicheal/CalHarness/releases) and unpack it into its own folder.
2. Double-click `start-web.bat` for the browser or `start-terminal.bat` for the terminal. On Linux and macOS, run `sh start-web.sh` or `sh start-terminal.sh`.
3. Open <http://127.0.0.1:8765> if it does not open by itself. It asks for a name, a password and the address of the model server.

The first start takes about a minute because it downloads the Python packages. Chats and settings are stored in the `data` folder.

When there is a newer release, the bell tells you. It is only installed when you press Update, or at the next start if you turn that on in Settings, About CalHarness. There you also choose between stable versions and pre-releases. If the new version does not start, the old one comes back. You can also stop CalHarness with `stop.bat` or `sh stop.sh` and unpack a newer release over the old one.

<details>
<summary>Running from source</summary>

A clone does not include the built page, so `start-web.bat` and `start-web.sh` build it first. They use [pnpm](https://pnpm.io/installation), which downloads the right version of Node for you. If pnpm is missing they try npm, yarn and bun, in that order. Set `CALHARNESS_PAGE_TOOL=yarn` in `.env` to choose one yourself.

The lock file is for pnpm, so the others may install slightly newer packages.

</details>

### Model servers

| Server | Loading a model | Also works |
|---|---|---|
| [LM Studio](https://lmstudio.ai) | With a click, or by itself when you send a message | Live progress and turning thinking off. The monitor also shows requests by other apps |
| [Strata, my fork](https://github.com/CallumCarmicheal/Strata) | With a click | Live progress even with several requests at once, and turning thinking off |
| [Strata](https://github.com/Niko1221/Strata) | With a click | Live progress |
| Others with an OpenAI-compatible API | In the server itself | Chat and tools only |

Press `Ctrl+P` and search for "Load or unload models". CalHarness never loads one by itself, as that takes graphics memory from everything else.

**Why the fork?** Strata runs models that do not fit on the graphics card, by keeping the rest in normal memory. My fork is for Windows with an NVIDIA card, and adds what helps when something like CalHarness uses it:

- **Several requests at once,** each with its own context and its own progress. A sub-agent can work while you go on chatting.
- **Graphics memory you control.** Set a limit, and change it while the model stays loaded. That makes room for Forge, and you can take the memory back afterwards.
- **Video.** Its API takes short MP4 clips, without their sound. CalHarness cannot send them yet.

There is no ready-made download, so you build it yourself. [Its README](https://github.com/CallumCarmicheal/Strata#readme) says how, and lists what is new in its desktop app.

## The command

Add the folder `bin` to your `PATH` to use `calharness` from anywhere, also in scripts:

```sh
git diff | calharness ask "Write a commit message for this"
```

| Command | |
|---|---|
| `calharness` | Opens the terminal. `start-terminal` does the same |
| `calharness ask "…"` | Asks one question and writes the answer as text, with what comes from a pipe. It is a temporary chat unless you add `--save` |
| `calharness web` | Opens the page in the browser. `start-web` does the same |
| `calharness serve` | Runs only the server, in a window that shows what it does. Press T there for the terminal, B for the browser. `start-server` does the same |
| `calharness stop` | Stops the server of its own folder, not one from another copy. `stop` does the same |
| `calharness --help` | Shows everything it can do |

<details>
<summary>How long the server keeps running</summary>

All of them use the same server, so you can have several terminals and the page open at once.

- A terminal that had to start it: it ends shortly after the last one is closed.
- `serve`: until you close its window.
- `web`: it keeps running without a window. An icon in the system tray shows its title and addresses, and opens, restarts or stops it. GNOME needs an extension for tray icons.

</details>

## Security

- Out of the box, only your own computer can reach it. You can change that in `.env`. Everyone has to sign in.
- **A command you allow can do anything you can do.** There is no sandbox. The same goes for plugins.
- Accounts separate people inside the app. Chats are not encrypted on disk, so anyone who can read the files can read them.
- Data only leaves your computer through things you turn on: web search, online tools, or links you share. Once a day, CalHarness asks GitHub for the newest version, which sends nothing about you or your chats. `CALHARNESS_DISABLE_UPDATES=1` in `.env` turns that off.

[.env.example](.env.example) lists the settings that are read at startup, such as the port, the data folder and HTTPS. If you find a security hole, [SECURITY.md](SECURITY.md) says how to report it.

## What it cannot do yet

- No voice, in or out. Open WebUI has both.
- No search by meaning in your documents. The model searches them by words, or reads them whole.
- No sandbox for commands.
- No video.
- For coding there is no Git or GitHub integration and no editor. If that is your main use, take one of the coding tools.
- Tasks cannot run on a schedule.

## Compared with other apps

| | CalHarness | [Open WebUI](https://github.com/open-webui/open-webui) | [OpenCode](https://github.com/anomalyco/opencode) | [OpenChamber](https://github.com/openchamber/openchamber) | [Pi](https://github.com/earendil-works/pi) |
|---|---|---|---|---|---|
| Made for | Chat, lite agentic | Chat, agentic with [Open Terminal](https://docs.openwebui.com/features/open-terminal/) | Coding | Coding | Coding |
| Size | 110 MB, or 200 MB once the terminal was opened | Docker image, 270 MB (slim) or 1.6 GB to download | 213 MB | 430 MB | At least 125 MB |
| Also needs | Python | Docker | Nothing | Node | Node |
| In the browser | Yes | Yes | Yes | Yes | ? |
| In the terminal | Yes | ? | Yes | ? | Yes |
| Desktop app | No | Yes | Beta | Yes | ? |
| Accounts for several people | Yes | Yes, also roles and groups | One password | One password | ? |

<details>
<summary>How I compared them, and where the 110 MB go</summary>

A question mark means that I did not find it in their documentation, not that it is missing. I looked on 29 and 30 December 2026.
The sizes leave out Python, Node, Docker and the model server. I installed only CalHarness, on Windows. The others are added up from what each project publishes: the npm packages of Pi and OpenChamber, the terminal program of OpenCode, and the Docker image of Open WebUI for Linux, which is larger once it is unpacked. Open WebUI can also be installed with pip, which I did not measure.

Most of CalHarness is Python packages. The app itself is 13 MB. The terminal downloads another 80 MB the first time you open it, most of it for drawing live HTML there. With nothing going on, the server uses about 100 MB of memory, the tray icon 30 MB and each open terminal 60 MB.

</details>

## Status

I use it every day on Windows 11 with an NVIDIA card. Linux is tested less and macOS not at all. Much of the code was written with AI. There are more than a thousand tests, but expect rough edges.

## Development

| Folder | |
|---|---|
| `server/` | The server, in Python with Starlette and SQLite |
| `web/` | The page, in React and TypeScript |
| `tui/` | The terminal, with Textual |
| `plugins/` | Plugins that are included |
| `tests/` | Tests, which use fake versions of the model server and Forge |

Start with [docs/WORKING.md](docs/WORKING.md). [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) explains why things are the way they are, and [docs/TODO.md](docs/TODO.md) lists what is planned.

<img src="docs/media/parts.svg" alt="The browser and the terminal talk to the CalHarness server, which talks to the model server, tools and Forge.">

## License

[MIT](LICENSE). The licenses of the packages it uses are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
