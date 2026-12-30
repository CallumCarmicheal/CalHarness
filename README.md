<img src="web/public/icon.svg" width="56" align="left" alt="">

# CalHarness

A chat app for the models that run on your own computer, in the browser and in the terminal. It is a small alternative to Open WebUI and similar apps: installed, it takes up about 110 MB.

<img src="docs/media/chat.png" alt="A chat about a project. The reply is a dashboard with a list, a warning and three charts, and one slice of the pie chart has its menu open. The settings of the chat are on the right.">

CalHarness sits between you and a model server such as [LM Studio](https://lmstudio.ai) or Strata. It keeps your chats, decides what goes into the context and runs tools for the model, and it asks you before a tool does something you might regret. There is no cloud part and no telemetry.

It started as a chat window that showed exactly what the model gets to read. A lot has been added since, but I try to keep it small. You need neither Docker nor PyTorch. Further down there is a [comparison with other apps](#compared-with-other-apps), and a list of what CalHarness cannot do yet.

## Getting started

You need [Python 3.11](https://www.python.org/downloads/) or newer and a running model server.

1. Download a [release](https://github.com/CallumCarmicheal/CalHarness/releases) and unpack it into its own folder.
2. Double-click `start-web.bat` for the browser or `start-terminal.bat` for the terminal. On Linux and macOS, run `sh start-web.sh` or `sh start-terminal.sh`.
3. Open <http://127.0.0.1:8765> if it does not open by itself. It asks for a name, a password and the address of the model server.

The first start takes about a minute because it downloads the Python packages. Chats and settings are stored in the `data` folder. To update, stop CalHarness with `stop.bat` or `sh stop.sh` and unpack a newer release over the old one.

<details>
<summary>Running from source</summary>

A clone does not include the built page, so `start-web.bat` and `start-web.sh` build it first. They use [pnpm](https://pnpm.io/installation), which downloads the right version of Node for you. If pnpm is missing they try npm, yarn and bun, in that order. Set `CALHARNESS_PAGE_TOOL=yarn` in `.env` to choose one yourself.

The lock file is for pnpm, so the others may install slightly newer packages.

</details>

## Features

### Charts, tables and forms in replies

Models can answer with [OpenUI](https://github.com/thesysdev/openui), a small language for interfaces. The picture above is one reply. Right-click a chart to copy its numbers, save it, or ask about one part of it. When you fill in a form, the answers go back to the model.

### Tools

Models can use MCP servers, search the web, and read, edit and run things in folders you add to a chat. There is also a Library for files you want to keep around. You decide for each tool whether it runs, asks first, or is off.

Thoughts and tool calls are folded into one line. Click it to see each step:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/steps-dark.png">
  <img src="docs/media/steps-light.png" alt="The opened steps of a reply: three thoughts, each with a summary, two files that were read, a search and an agent.">
</picture>

If clicking "allow" all day gets old, turn on auto-approve. A model then checks each call and lets the harmless ones through. You are still asked about deleting, passwords and system settings, with a note on what could go wrong:

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/media/question-dark.png">
  <img src="docs/media/question-light.png" alt="The app asks before a command runs. It shows that a stray semicolon would delete a whole folder, and recommends not to allow it.">
</picture>

The note comes from a model too, so read the command before you allow it. [docs/AUTO-APPROVE.md](docs/AUTO-APPROVE.md) explains how it decides.

### Images with Forge

The model writes a prompt, you edit it and press Generate. This needs [Stable Diffusion WebUI Forge](https://github.com/lllyasviel/stable-diffusion-webui-forge) and runs as a plugin. [docs/PLUGINS.md](docs/PLUGINS.md) shows how to write your own.

<img src="docs/media/forge.png" alt="An image prompt in a chat, with what to keep out, ideas for changes, the size and the Generate button. The finished picture of a mountain lake is below it.">

If you would rather choose the details yourself, ask for a mixer. The model suggests options, and the prompt changes as you pick them:

<img src="docs/media/forge-mixer.png" alt="A prompt mixer for a cabin by a lake, with a row each for season, time of day, weather and camera. The picked options are marked in the prompt in the same colours.">

One prompt can also have several versions. Each only says what is different, and the pictures end up side by side:

<img src="docs/media/forge-sets.png" alt="One prompt of a lake with four versions: clear sunset, thunderstorm, winter and starry night, with the four pictures beside each other.">

Forge gets one picture at a time, and the rest wait in CalHarness. You can change their order, pause them, and see roughly when each will be done.

### Terminal

`start-terminal` opens the same chats in a terminal. Terminals that support Sixel or the kitty protocol show pictures too. Everything can be reached by keyboard or mouse.

<img src="docs/media/terminal-forge.png" alt="The same chat in the terminal, with the picture in it.">

There is also a command, `calharness`, in the folder `bin`. Add that folder to your `PATH` to use it from anywhere, also in scripts:

```sh
git diff | calharness ask "Write a commit message for this"
```

| Command | |
|---|---|
| `calharness` | Opens the terminal. `start-terminal` does the same |
| `calharness web` | Opens the page in the browser. `start-web` does the same |
| `calharness serve` | Runs only the server, in a window that shows what it does. Press T there for the terminal, B for the browser. `start-server` does the same |
| `calharness stop` | Stops the server of its own folder, not one from another copy. `stop` does the same |
| `calharness --help` | Shows everything it can do |

All of them use the same server, so you can have several terminals and the page open at once. If a terminal had to start it, it ends shortly after the last one is closed. With `serve` it runs until you close its window. With `web` it keeps running without one, and there is an icon in the system tray that shows its title and addresses, and opens, restarts or stops it. GNOME needs an extension for tray icons.

The terminal is newer than the page. The monitor and the admin center are only in the browser so far.

### Monitor

<img src="docs/media/monitor.png" alt="The monitor: writing and reading speed, load, memory, temperature and power of the graphics card, and the memory each program uses.">

The monitor shows how fast the model reads and writes, what the graphics card is doing, how full the context is and what a reply cost in electricity. The numbers in this picture are sample data, not a benchmark. Graphics card readings need an NVIDIA card.

### Memories

The model can remember things for one chat or for a whole workspace, and also for a folder if you turn that on. You can read, change and delete everything it saved, tell it something to remember yourself, and see exactly which memories it gets.

### And the rest

- Edit any message, including the model's. Retry a reply and keep both versions, or fork the chat.
- See the exact text the model was sent, and what takes up the context.
- Give several people their own login and chats, and share a chat with them or by link.
- Let a model hand work to sub-agents, or work towards a goal over several turns.
- Start a temporary chat, which is kept only in memory and is gone when CalHarness closes.
- Lock the page when you walk away. Replies and pictures carry on, and your password opens it again.

## Model servers

| Server | What works |
|---|---|
| [LM Studio](https://lmstudio.ai) | Loading models, live progress and turning thinking off. The monitor also shows requests by other apps |
| [Strata, my fork](https://github.com/CallumCarmicheal/Strata) | Loading models, live progress even with several requests at once, and turning thinking off |
| Strata | Loading models and live progress |
| Others with an OpenAI-compatible API | Chat and tools |

The chats in the pictures are examples, but the images in them really came from Forge. The monitor picture shows the Strata fork only because it has the enhanced features. You do not need it, as LM Studio has them too.

## How it fits together

<img src="docs/media/parts.svg" alt="The browser and the terminal talk to the CalHarness server, which talks to the model server, tools and Forge.">

## Security

- Out of the box, only your own computer can reach it. You can change that in `.env`. Everyone has to sign in.
- **A command you allow can do anything you can do.** There is no sandbox. The same goes for plugins.
- Accounts separate people inside the app. Chats are not encrypted on disk, so anyone who can read the files can read them.
- Data only leaves your computer through things you turn on: web search, online tools, or links you share.

[.env.example](.env.example) lists the settings that are read at startup, such as the port, the data folder and HTTPS. If you find a security hole, [SECURITY.md](SECURITY.md) says how to report it.

## Compared with other apps

| | CalHarness | [Open WebUI](https://github.com/open-webui/open-webui) | [OpenCode](https://github.com/anomalyco/opencode) | [OpenChamber](https://github.com/openchamber/openchamber) | [Pi](https://github.com/earendil-works/pi) |
|---|---|---|---|---|---|
| Made for | Chat | Chat | Coding | Coding | Coding |
| Size | 110 MB, or 200 MB once the terminal was opened | Docker image, 270 MB (slim) or 1.6 GB to download | 213 MB | 430 MB | At least 125 MB |
| Also needs | Python | Docker | Nothing | Node | Node |
| In the browser | Yes | Yes | Yes | Yes | ? |
| In the terminal | Yes | ? | Yes | ? | Yes |
| Desktop app | No | Yes | Beta | Yes | ? |
| Phone app | No, but the page works on a phone | ? | ? | Beta | ? |
| Accounts for several people | Yes | Yes, also roles and groups | One password | One password | ? |
| Asks before a tool runs | Yes | ? | If you set it up | Depends on the mode | No |

A question mark means that I did not find it in their documentation, not that it is missing. I looked on 29 December 2026.
The sizes leave out Python, Node, Docker and the model server. I installed only CalHarness, on Windows. The others are added up from what each project publishes: the npm packages of Pi and OpenChamber, the terminal program of OpenCode, and the Docker image of Open WebUI for Linux, which is larger once it is unpacked. Open WebUI can also be installed with pip, which I did not measure.

Most of CalHarness is Python packages. The app itself is 13 MB. The terminal downloads another 80 MB the first time you open it, most of it for drawing live HTML there. With nothing going on, the server uses about 100 MB of memory, the tray icon 30 MB and each open terminal 60 MB.

What CalHarness cannot do yet:

- No voice, in or out. Open WebUI has both.
- No search by meaning in your documents. The model searches them by words, or reads them whole.
- No sandbox for commands.
- No video.
- For coding there is no Git or GitHub integration and no editor. If that is your main use, take one of the coding tools.
- Tasks cannot run on a schedule.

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

## License

[MIT](LICENSE). The licenses of the packages it uses are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
