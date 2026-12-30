# CalHarness in the terminal

The investigation for 8zm in TODO.md, made on 27 Dec 2026. **Steps 1 to 3 are built**, see the next section. The rest of this file is the plan, and the tables under "Every feature" say what it should have in the end, not what is there.
It follows the server and the page, see WORKING.md.

## What is built (steps 1 to 3)
Start: `calharness`, with the folder `bin` in PATH, or `start-terminal`. With `-c` the chat that was used last opens. In a script: `calharness ask "…"`, with `--json`, `--save`, `-m`, `--chat`, `-c`, and text from a pipe. `login` and `logout` work without the screen too. `--server https://…` and `--certificate` are for another computer.

| File in `tui/` | What it does |
|---|---|
| `client.py` | The requests, the events, and the session in a file |
| `chat.py` | The open chat out of the events, no screen in it. The steps of `useChat.ts` and `tree.ts` |
| `commands.py` | Finding commands, the order of `commands.ts` and `slash.ts` |
| `themes.py` | The colours of `themes.ts`. A test compares the two lists |
| `options.py` | `tui.toml`: every option of the look, and the keys |
| `parts.py` | Messages and their parts, and the list of them that scrolls |
| `box.py`, `asking.py`, `windows.py` | The message box, the card of a call that waits, the small windows |
| `welcome.py` | The first start |
| `fields.py` | The two kinds of text boxes, with the keys for typing |
| `reading.py` | The keys in the chat while one reads, and back into the box |
| `acting.py` | Step 2: a chosen message, files, drafts, plan, goal, changed files, what the model sees |
| `aside.py` | A question on the side |
| `pages.py` | Pages in the place of the chat: generated images, the Library, and the path to them |
| `forms.py` | A page of rows to go through and change: fields, switches, choices, links, buttons. Cards and everything of step 3 say with `parts()` what is on them |
| `places.py` | Mounts and folders in the list, moving, their pages, a workspace, and adding a mount |
| `settings.py` | Every setting, for the user and for one chat, in one table (`SECTIONS`) |
| `tools.py` | Models, tool servers with their tools, and the settings of plugins |
| `working.py`, `sharing.py` | Sub-agents and tasks; links, people, export and import |
| `memories.py` | Memories of every level |
| `around.py` | The commands that open these, the account, and About |
| `cards.py`, `incard.py`, `fences.py` | Cards of plugins: as a page, in the chat itself, and where in a reply they stand |
| `steps.py` | Pages of plugins, such as Forge's saved sets, with a page for each step below them |
| `files.py`, `named.py` | Files of this computer and the clipboard, and what `#` names. The rules of `upload.ts`, `tags.ts` and `named.ts` |
| `moving.py` | The frames of pictures that move, each made once |
| `live.py`, `engine.py` | Live HTML and SVG: when a block runs and what it shows, and the process it runs in |
| `sidebar.py` | The two lists beside the chat |
| `app.py`, `style.tcss` | The app, its keys and commands, and where everything stands |
| `ask.py` | One question without the screen |

**There**: signing in, the first start in four steps as on the page (`welcome.py`: your account, the model server with a check, light or dark and the theme, a few first keys), the list of chats with folders and pinned ones, replies as they come, thoughts and tool calls on one line, approval in all its forms with changed arguments and a reason, questions of the model, stop, queue, regenerate, continue, versions, fork, editing the last message, goal, compaction, temporary chats, models, workspaces with their lock, search in all messages, commands of plugins, export as Markdown.
**Since step 2**: `Ctrl+X G`, or Esc and then Enter, chooses a message. Then a letter acts on it (C copy, E edit, R regenerate, P pin, F fork, X delete, V raw data, ← → versions) and Enter shows all of it; the right button of the mouse does the same. `@` finds files of the folder the app was started in, `#` names pictures and things of the Library, `/attach` takes a path, `Alt+V` the picture in the clipboard. `/plan`, `/goal`, `/notes`, `/diff`, `/undo`, `/context` and `/aside` are there, and suggestions with `Alt+1` or Tab.
**Typing** (`fields.py`): every text box has the keys of an editor. Ctrl+A selects everything, Ctrl+C, Ctrl+X and Ctrl+V copy, cut and paste, Ctrl+Z and Ctrl+Y (or Ctrl+Shift+Z) undo and redo, Ctrl with ← and → goes by word and with Shift selects, Ctrl+Backspace and Ctrl+Delete take a word, Ctrl+U and Ctrl+K the line up to its start or end. Ctrl+Home and Ctrl+End go to the ends of what is written first, and from there to those of the chat. Two clicks select a word, three a line, four everything, and the right button has a menu. Passwords are neither copied nor kept for undo. A new text box is a `Field` or an `Area`, and a test holds that.
**Writing and reading** (`reading.py`): the keys belong to the text box or to the chat, and Esc goes back and forth. The border of the box, the scroll bar and the bottom line show which. In the chat ↑ ↓ scroll, PgUp and PgDn go by page, Home and End to its ends, and Enter chooses the message one is reading. ↓ at the end stays there. Whatever is typed or pasted goes straight into the box, and Tab goes back too. What is open closes first, and from the box Esc stops a running reply. So during a reply `Ctrl+Up` goes into the chat, and Esc there only goes back. A question that comes while one reads waits until one goes back. The hints in the bottom line can be clicked.
**Pictures**: `Ctrl+X I`, `/pictures` or a click opens one as large as the terminal, with all others of the chat beside it: ← → next, + − 0 zoom, arrows move when zoomed, S saves, N names it in the message, O opens the browser. `/look` has how they are drawn, how high they are and the shape of a letter. "What the model sees" has the coloured bar of the page.
**Pages**: the first line is a path, "Chat name › Library › Notes", and each part goes there with a click; Esc goes one step back. `Ctrl+X K` or `/library` opens the Library, `Ctrl+X V` or `/generated` the generated images of the chat or the workspace, and both stand at the right end of that line. Tab goes between the page and the message box, so a thing of the Library can be named while writing. In the Library: folders, search, reading, changing in the app, older versions, new texts and files, renaming, moving and copying, also to other workspaces, the order (O: your own, newest or oldest first), Knowledge Bases, which chats use a file, several files at once (Space, or Ctrl and a click), and cleaning up what no chat uses or what is left on the disk. What is deleted there is gone for good, so it asks first and says where it is still used. Deleting a chat asks whether its files go too. Sharing a file and editing a picture are left to the browser.
**Cards of plugins** stand in the reply itself, open, where their code was, and those of a tool below its call. With the mouse one just uses what is there: a field, a button, or the right button for the menu. By keyboard `Ctrl+X F` or `/card` goes into the last card (of the chosen message, if there is one), and the same key or Esc goes back to the message. ↑ ↓ go through the fields, the buttons and the pictures it made; Enter changes or presses; ← → step through choices, numbers and tabs; Z puts a field back; M has the menu; Tab goes to the next card. Each button shows its letter. **Folding**: a click on the first line, or Enter, ← and → on it. A folded card keeps its line, and its pictures and progress fold with it, as on the page. Folding is kept for each card on this computer, and a card that was folded on the page starts folded. "As a page" at the right of the first line opens it alone, "Chat name › Fox in the snow", and `/cards` lists those of the chat. Everything comes from the plugin as data (TUI-PLUGINS.md), so a card of another plugin with a `panel` works the same way. A plugin without one keeps its code in the reply.
**Several prompts, and the mixer of Forge** (`mixing.py`, `partcard.py`): the parts `PromptSet`, `ImagePrompt` and `PromptMixer` of a visual reply are cards too, with the same keys. Above several prompts stands one card with a switch for each, the settings for all of them, and "Generate all 5" or "Generate 2 of 5". A mixer has a row for each option, ← → goes through its values, "Surprise me" picks for each, and each option has its own colour, that of the page, in its row and in the prompt. While the mouse is over a row or the keys are at it, its words in the prompt get a background, and a click on such words goes to their row. What is picked is kept under the names of the page, so both show the same. The server cannot read openui-lang, so the terminal describes these cards itself; what is missing is in TUI-OPENUI.md, "Not there".
**Pages of plugins**: `Ctrl+X Z`, Ctrl+P, `/forge:sets`, the menu of a card or of the open chat. Forge's saved sets are the first: "Chat name › Saved sets › Weathers". Enter goes a step further, and each row has letters for its own buttons, X for the one that takes away, which asks first. What a plugin writes for the user goes below what is in the message box. The page of a workspace has those that belong to it.
**What follows `Ctrl+X`** (`chords.py`): the key opens a list above the last line, by what each is about. A letter does it at once, ↑ ↓ ← → and Enter or a click do too, Esc or a click beside it closes it. "Ctrl+X more keys" in the last line opens it by mouse. It shows the keys as they are in `tui.toml`.
**Menus**: `Shift+F10`, `Ctrl+X X` or the right button of the mouse, on messages, pictures, chats of the list and everything on a page. Each row has the letter that does the same without the menu.
**Since step 3**, each a page with the same keys as a card, where a slash finds a row:
- **Folders and mounts**: the menu of one makes a chat or a folder in it, renames, moves, shares and removes it. `/folder`, `/move`, `/mount`, `/place` for the workspace with its prompt, model, mounts, Library and password.
- **`Ctrl+X S` or `/settings`**: everything the user can set, and on a second tab what this chat does its own way (`/chat-settings`). Z goes back to the general value. A slash finds a setting wherever it stands. Plugins are there with all their settings, also lists such as Forge's presets, whose entries are pages of their own. So are the account and About.
- **`Ctrl+X W` or `/tools`**: servers on and off, each tool's permission and how long it waits, a new server from a command, an address or JSON, and what LM Studio has. **`/models`** loads and unloads.
- **`Ctrl+X H` or `/agents`**, **`Ctrl+X J` or `/tasks`**, **`/memories`**: what works beside the chat, with a way to each, and to stop, start or leave it out.
- **`/share`**: links with their password, end and what they show, who opened them, the internet through Cloudflare or a proxy, and people here. A password of a link is shown until the app ends, and kept nowhere. **`/export`**: ZIP, JSON, Markdown, HTML, PDF, without what is ticked off. A file of the Library is shared from its menu. **`/import`** a path: a file of CalHarness or LM Studio.

**Visual replies** are drawn: text, tables, charts, tabs, forms with their buttons, pictures. `Ctrl+X Tab` goes into the last one, Tab into that of a chosen message, and a click does the same. Every part, and how it was built: TUI-OPENUI.md.

**Pictures that move** (GIF, and WEBP, PNG and AVIF with frames) play in the chat, in visual replies and large. Only while they can be seen, and with only the lines of the screen sent that changed. P stops and plays one in the large view, and in its menu; `/look` has them all stand still. A frame is made once in about 10 ms and kept, at most 96 MB for all. Four at once took 20 % of a core at 10 to 20 frames a second in Windows Terminal, and up to a whole one in their first round. One that is too large to keep is made anew each time and may go slower. Its colours are fewer than those of a still one.

**Live HTML and SVG** (`html-live`, `svg`) run in the reply where the terminal shows real pictures. A click uses a block at once; `Ctrl+X Tab` goes into one, then the keys are its own and Esc comes back out, where Tab leads to the next one. Its menu shows it as large as the terminal, starts it again, copies its code, opens it in the browser, and asks the model to fix it. `/look` turns all of it off. How it works, what it lacks and what keeps it in: TUI-LIVE.md.

**Pictures in the making** stand below their reply: how far each is, how long it still takes, and its preview, which goes on in the large view and becomes the picture there. "Stop" is a click, or `Ctrl+X G` and S; T makes one that did not work once more. The terminal asks once a second, and only while the line can be seen. Previews stay in memory, the last two of each.

**What waits for Forge** stands above the pictures of "Generated images", with the time each will probably be done. Q or ↑ goes into it. There F makes one the next, Shift+↑ ↓ moves it, E puts it at the end, X takes it out, and P holds all of them back or goes on. By mouse a line is dragged onto another, and the right button has the same.

**Memories** (`/memories`, or E in the menu of a mount or folder): "Where" goes through the levels, T tells the model something to remember, and below it stands what it did, with a way back. "From above", "What the model gets" and "What is remembered" unfold.

**A new chat before its first message**: `/chat-tools` chooses its tools and what each may do; nothing is made until something is said. `/chat-settings`, or "Set up the new chat" in the settings, makes the chat right away, and what was typed goes along.

**Lock**: `Alt+L`, `/lock` or the menu of the user. Everything goes off the screen and out of the app until the password is given, also after leaving and starting again. Only this terminal is locked, not the page. A workspace with a password is locked by itself, in its menu.

**Another server**: F2 or a click on "Change" while signing in, and also when nobody answers. The address is kept once somebody signed in there, in `server.json` beside the options. `--server`, or a `CALHARNESS_URL` that was changed since, counts more. Nothing of one server is shown on another.

**The list of chats** is built as on the page. At the top a new chat, the workspace with its menu, search in this workspace, and "Folders" or "Recent". Then pinned chats, mounts, folders in folders, and the others by day, each with how long ago it was. A chat with sub-agents has their number before its name, and up to three stand below it on a dotted line. At the bottom the user with their menu, the settings, and a dot that says whether the model server answers. `Ctrl+B` gives it the keys. The same key or Esc goes back to the message: ↑ ↓ reach every part, → and ← unfold and fold, Enter opens, and the letters stand at its end (N new, W workspace, / find, R recent, M menu, U you, S settings, H hide). When the model server does not answer, a line above the user says so, and it or O opens its settings for administrators. Without the list the bottom line says it. Hidden by hand it stays hidden, also after a restart, and the bottom line names `Ctrl+B`: that lays the whole list over the chat, which does not move. It goes by itself once something was chosen in it, with Esc, or with a click beside it. H, or "Keep open" at its top, shows it for good again. `Ctrl+X [` shows and hides it in one go. What is folded is kept in `folds.json` beside the options.

**The list at the other side** (`Alt+B` goes into it and back, H in it hides it, and `Ctrl+X ]` or `/side` shows and hides it in one go) has the Library, generated images, what the model sees, cards, the sub-agents of this chat and what runs. By itself it shows from 160 columns; `/look` has both lists. Where one is hidden, a ≡ at that end of the first line shows it. `Ctrl+X B` goes from one list to the other and back to the message.

**Switching users**: the one who leaves is signed out, or stays signed in here and comes back without a password. It asks each time.

**Not there yet**: own texts of plugins and servers, the monitor, the admin center. What stays with the browser: `Ctrl+X O` opens the chat there.

**Choices**
- **Everything works by keyboard alone and also by mouse** (the user, 28 Dec 2026). What is new gets a key that is shown on the screen, a click, and a place in the menu. The hints below a page are both: a key and something to click.
- **A page does not replace the chat**, which stays behind it as it was. Sending a message, opening another chat, or another workspace closes the pages. They ask the server again every 10 seconds while they are shown, every 2 while a picture is being made.
- **What can do harm asks first and says what it does**, and such a question begins at "Leave it": opening a link to the internet, taking one back, deleting a workspace, removing a server.
- **Settings have one table for each client.** A new one of the page (`settings.ts`, `ChatSettings.tsx`) has to be added to `SECTIONS` in `tui/settings.py` too.
- **The look** is that of the page as long as the user sets nothing else: theme, accent, dark or light, contrast and the key that sends. `/look` changes it at once and writes `tui.toml` (in `%APPDATA%\CalHarness` or `~/.config/calharness`; `CALHARNESS_TUI_HOME` names another folder). A file with a mistake in it is said and never written over.
- **Keys** are handled in one place (`_take_key`), with pairs such as `Ctrl+X N`, because terminals keep many keys for themselves. Each has a second way.
- **Any size of the window**: from 100 columns the list of chats is shown by itself, below 72 it covers the chat while it is open, below 16 lines the frames and the title go. The message box and the answers of a question always stay on the screen. Who reads further up stays at the same message when the width changes.
- **A question never takes a key that was meant for a message**: the card gets the keys only when the box is empty, and not in its first 0.4 seconds.
- **`ask` refuses** every tool that would need a yes, and says so on the error output. Nobody is there to allow it.
- **Text of models and tools** loses its control characters (`clean`), as a terminal would obey them. A link opens only after its address was shown.
- **An `@` counts only when the file was chosen from the list** or dropped on the window. In a text that was pasted it is a word, so nobody's text can attach a file. A path on another computer (`\\server\…`) is never looked at because of a paste.
- **Drafts** are kept on the server for every workspace, so they are there after a restart. The page reads them there only in workspaces with a password; in others it keeps its own in the browser. What is typed here counts more than what comes.
- **Texts are changed inside the app** (`Write`), and `Ctrl+G` takes them to the user's own editor. The plan is one line for each step.
- **The edge of the terminal** gets the colour of the app (OSC 11) and its own back at the end (OSC 111). `/look` turns that off.
- **Only the text of messages has a widest line.** The message box takes the whole width.
- **Pictures** (`pictures.py`, `sixel.py`, `terminal.py`, `viewer.py`): the terminal is asked before the app starts. Real pictures come by Sixel (Windows Terminal from 1.22, WezTerm, iTerm2, tmux with it) or kitty's way (kitty, Ghostty), half blocks in true colour anywhere else, names with `symbols = "ascii"`. Sixel is sent one piece for each line of the screen, with up to 255 colours for each, so that pictures scroll and get covered like text. A line that is not shown whole is drawn as blocks, and so is everything below an open window. Windows Terminal counts 10 × 20 dots for a letter whatever its font, and stretches them, so pictures are as fine as that and `letter_width` puts the shape right (46 % is assumed there). It has no way to show the untouched file. Only `/api/media/…` of the server is ever loaded, 40 MB and 60 million dots at most. All stays in memory, 96 MB at most, and goes when a workspace is locked or the user signs out.
- **Drawing** happens at most 25 times a second, and only the newest 24 messages at first. More come when one scrolls up.
- Textual is fixed to one version in `requirements-tui.txt`, which `tui/packages.py` installs when the terminal is opened for the first time. With a new one, look at the pictures again.

**Worth knowing about Textual**: `App.query` looks only at the screen on top, so everything of the chat goes through `self.main`. `on_resize` of the app comes before the new size counts. A single edge such as `margin-top` in the stylesheet does not win over a `margin` that is there, so write all four. A box whose children all want "all the room there is" (`1fr`) does not get the height it asked for. A chat that follows its end and gets shorter than the screen is moved below its top (`Log.scroll_offset` puts it right). There is no `+` between selectors.

**Tried** (28 Dec 2026): `tests/test_tui*.py` on Windows and in Ubuntu 24.04 (WSL), and the real app by keyboard in a Windows pseudo-terminal and in tmux: signing in, writing, five sizes of the window during a reply, stop, a question, leaving. In Ubuntu also starting the server from the app, up to the first account. Always with the fake model. Pictures by Sixel in Windows Terminal 1.25 itself, with samples drawn for it: in the chat, half scrolled out, below a window, large and zoomed, and on the page of generated images.
**Not tried**: kitty's way of pictures in a real kitty or Ghostty, Sixel in other terminals, the picture in the clipboard, two terminals writing the same draft at once, a real model, SSH, macOS, `bin/calharness` setting itself up, starting the server from the app on Windows.

### Testing in Linux from Windows
WSL has Python but no pip. A copy of `pip` from `.venv-dev`, run with `python3 -m pip install --target /var/tmp/…`, brings the packages without changing the system (add `websockets`, as Ubuntu's own is too old). tmux then is the terminal: `send-keys`, `resize-window`, `capture-pane -p`. Textual makes pictures of itself with `export_screenshot()`.

## Proposal
1. **A second face of the same server**, over the API the page uses. Chats, queue, tools, permissions and users are the same, and a chat begun in one goes on in the other, also while a reply is written.
2. **Python with Textual** (MIT). It needs no Node, and was tried here, see "The trial".
3. **The whole screen**, as OpenCode does it, with a list of chats that can be hidden. Not lines that scroll away in the terminal: old messages have to stay alive, to be folded, edited and switched between versions.
4. **`calharness ask "…"`** for scripts, without the screen.
5. In a folder of its own, `tui/`, started by `calharness`. It imports nothing from `server/`, so the two can be worked on at once.

## What the others do
Read on 27 Dec 2026. Codex (Apache 2.0), OpenCode (MIT) and Mistral Vibe (Apache 2.0) from their code. Claude Code's code is not public and all rights are reserved: only its changelog was read, for how it behaves. Nothing was copied.

| | Codex | OpenCode | Claude Code | Mistral Vibe |
|---|---|---|---|---|
| Built with | Rust, Ratatui | TypeScript, OpenTUI | not public | Rust, Ratatui, in front of a Python server |
| Screen | Finished messages go to the terminal's own history; also a full screen | Full screen, side list, tabs | Both, `/tui` switches | Full screen |
| Connection | An app server | Client and server | – | Thin client of an app server |

What we take from them:

| Practice | From | Here |
|---|---|---|
| `/` commands, the most used first and not by alphabet | Codex | The same names as on the page |
| Ctrl+P opens the command palette | OpenCode | The same key and prefixes as the page |
| A leader key (Ctrl+X, then a letter) for what is used less, as terminals leave few keys free | OpenCode | Yes. The palette shows the keys |
| Esc stops the reply | Codex, OpenCode, the page | Yes |
| Scrolling: PgUp and PgDn from inside the box (Claude Code), keys for a line, half a page and a page (OpenCode), a view of its own for reading with Ctrl+O or Ctrl+T (Claude Code, Codex) | see left | PgUp and PgDn from the box, and no second view |
| The keys go to the editor or to the chat, and one key changes between them | Crush (Tab) | Esc, as Tab takes a suggestion. Typing goes back by itself |
| Esc twice goes back to an earlier message | Codex | No longer: the second Esc goes back to the box. Esc, then Enter |
| A message sent during a reply waits in the queue | Codex (Tab) | Enter queues, as on the page |
| Ctrl+G writes the message in the user's own editor | Codex, Claude Code | Yes |
| Approval as a short list: yes, yes and do not ask again, no, no and say what to do instead | Codex | `1` to `4`, and only while the box is empty, so that a message cannot approve by accident |
| Leaving a question never counts as yes | Codex | Yes |
| Long tool results folded, with a key for all of it | Claude Code (Ctrl+O) | Yes |
| Only what can be seen is drawn, older messages load on scrolling up | Vibe | Yes. This matters most for speed |
| Terminal put back in order however the program ends | Vibe, Claude Code | Yes, with a test |
| Text from outside loses its control characters before it is shown | Codex | Yes: results of tools are untrusted |
| Links as real links, and as `label (address)` where the terminal has none | Claude Code | Yes |

Trouble they had, to test from the start: flicker, the view jumping when a reply ends while one reads further up, lines lost on paste, Shift+Enter (Windows Terminal passes it on since 1.25), Ctrl+C with a half-written message, AltGr and other keyboards, selecting text while a reply is written, tmux and SSH.

## The trial
A throwaway client of about 60 lines, outside the project, against a temporary server with the fake model. Real keys through a Windows pseudo-terminal (ConPTY), 120 × 34, Python 3.14, Textual 8.2.8.

| Measured | Result |
|---|---|
| Start until usable, empty or short chat | 0.6 to 1.0 s |
| Start until usable, chat of 240 messages, newest 30 drawn | 1.3 s |
| Key until it shows, that chat | 3 ms usual, 20 ms at worst |
| The same while a reply is written | 5 ms usual, 35 ms at worst |
| Tool call until the question shows | 56 ms |
| Key until the answer shows | 31 ms |

One run each on one computer, so they show the size and not more. **Not tried**: a real model, SSH, tmux, scrolling back through a long chat.

Why not something else:
- **prompt_toolkit**: good for a line of input, but lists, panels, folding and streamed markdown would all be ours to write.
- **Ink or OpenTUI**: need Node or Bun, which the user does not have on the PATH.
- **Ratatui**: the fastest, and Vibe chose it for a quick start and a single file. It would bring Rust, a build for each system and a third language. The API stays the same, so changing to it later stays possible.

**Size**: Textual and what it needs are about 9 MB. BRIEF.md asks for "under about 100 MB"; the whole environment had 154 MB when this was measured.

## Every feature
**Same**: works alike. **Differently**: the same result in another way. **Browser**: a key opens the page at that place.

### Chat
| Feature | In the terminal |
|---|---|
| Replies as they are written, markdown, coloured code | Same |
| Thoughts, tool calls, "Worked" lines and summaries, folded | Same |
| Stop, regenerate, also with another model, continue, undo continue | Same |
| Edit a message, versions of it, delete, fork, pin a message | Same, on the chosen message |
| Queue: see, change, remove, pause, send now | Same |
| Suggestions for the next message | Same, by number |
| Copy a message, a code block, raw data | Same, also over SSH (OSC 52) |
| Quotes of a card or picture in a message | Same, as one line |
| "New since you were here" | Same. The page keeps this in the browser, so each has its own place |
| Marks at the side to jump between messages | Differently: a list to choose from |

### Message box
| Feature | In the terminal |
|---|---|
| `/commands` with completion, also those of plugins | Same |
| `#` and `@` with completion | Same |
| Drafts, the same ones as on the page | Same in workspaces with a password. In others the page keeps them in the browser |
| Attach files | Same: a path, or completion. Dropping a file on the window gives its path |
| Paste a picture | Same on this computer. Over SSH only by path |
| How full the context is | Same, in the bottom line |
| Send a file in full, keep it through compaction | Same |

### Tools and safety
| Feature | In the terminal |
|---|---|
| Approve once, in this chat, always, the whole server, deny with a reason | Same |
| Change the arguments first | Same, in the editor |
| Questions of the model: choice, several, text, switch | Same |
| Changes of files as a diff, undo | Same |
| Auto-approve, its reasons and its recommendation | Same. The recommendation comes by itself, or as the last answer of the question. What the model thought stands in the opened call |
| Servers, tools and permissions, per chat too | Same (built) |
| Add or change an MCP server | Same: a command, an address or JSON, in the editor (built) |
| Access to mounts (read, write, execute) | Same |
| Web search: settings, on or off for a chat, what was found as links | Same. `/web` for this chat, and "Web" in the bottom line while it is on. W on a chosen reply lists its pages |

### Around the chat
| Feature | In the terminal |
|---|---|
| Chats, folders, mounts, pinned, search in all messages | Same |
| Rename, move, delete, temporary chats, smart titles | Same. Moving is a list, not dragging |
| Workspaces: switch, lock, unlock, settings | Same |
| Command palette with `>` `@` `#` `!` `:` | Same |
| Plan and goal, with their commands | Same |
| Compaction and its notes | Same |
| What the model sees | Same, as a tree to unfold |
| Ask on the side | Same |
| Sub-agents, tasks, alerts | Same. Alerts by the terminal's own notification and bell |
| Memories | Same, `/memories`: every level with its switches, the box, search and what the model gets (built) |
| Fork with edits | Same, with the change shown as a diff |
| Import and export (Markdown, JSON, ZIP, HTML, PDF) | Same, to a path. Choosing parts of an import: differently, as a list to tick |
| Share, links and passwords | Same |

### Settings and running it
| Feature | In the terminal |
|---|---|
| Settings, for everyone, a user and a chat | Same, one list with a search |
| Models: choose, load, unload | Same |
| Title and public title of the server | Same. They stand above the sign-in and where a new chat begins |
| Sampling, prompts | Same. Long texts in the editor |
| Theme and accent | Same colours. Sizes, fonts, backgrounds and CSS mean nothing here |
| Plugins on and off, their settings | Same. Lists such as Forge's presets are pages of their own (built) |
| Monitor | Differently: numbers, bars and small curves |
| Admin center, users, invites | Same |
| Own texts of plugins and servers, with the model beside them | Differently: the text in the editor, the talk as a chat |
| Library: list, search, read, change, attach, Knowledge Bases | Same (built) |

### Pictures and visual replies
| Feature | In the terminal |
|---|---|
| Pictures | Same where the terminal can draw them. Otherwise as coloured blocks, and a key opens the browser |
| Tables, lists, steps, tabs, callouts, code of visual replies | Differently: as text |
| Charts of all kinds | Differently: drawn with characters, pies and radar as bars, or as a table |
| Forms and buttons of visual replies | Same: fields and choices, and one form in both |
| Values that change (`$`), queries and sums in visual replies | Browser |
| Live HTML and SVG | Browser |
| Forge: write a prompt, generate, progress, stop, again, attach | Same, in the reply, and also as a page |
| Editing a picture with a mask | Browser |

**Only in the browser**: live HTML and SVG, painting on a picture, and how the page itself looks. For these a key opens the page at the right place.

## What is needed beside the terminal
- **Signing in**: the ordinary `POST /api/session` with email and password, asked for once. The session is kept in a file of the user's own profile, never the password, and shows under "browsers" like any other. No way around the password.
- **Starting**: if no server answers at the address of this folder, the terminal starts one without a window (`tui/server.py`, `server/running.py`). It ends by itself later. One that is stopped while a terminal is open is not started again without a question.
- **What the page does by itself today**: the path of a chat and its versions, which model answers, colours worked out from a theme, making pictures smaller, words for forms, choosing parts of an import. Small ones are written again in Python with the same cases as the tests of the page. Larger ones are better moved to the server.
- **Visual replies**: a reader for openui-lang in Python, built, see TUI-OPENUI.md. The setting that asks the model for them belongs to the chat, so it stays as it is and the terminal shows what comes.
- **Plugins**: they say what a card holds, as data, and the terminal draws it. See TUI-PLUGINS.md.
- **Being there**: the terminal reports to `/api/session/here`, or workspaces lock while it is in use.
- Changes to `server/` for the terminal alone stay few.

## Steps
Each can be used by itself.
1. **Talk** (built on 28 Dec 2026): sign in, chats, replies as they come, tools and approval, stop, queue, `/commands`, palette, `ask`.
2. **Work** (built on 28 Dec 2026): edit, versions, fork, diffs and undo, attachments, `#` and `@`, plan, goal, context, compaction.
   Pictures, the coloured bar of the context, and the pages for the Library and generated images came right after it.
3. **Around it** (built on 28 Dec 2026): folders, workspaces, search, settings, models, tools, sub-agents, tasks, alerts, sharing, import and export.
4. **To see**: visual replies (TUI-OPENUI.md) and Forge (both built), monitor, admin center.

## Tests
- The code follows the same rules as everything else, see "Code style" in WORKING.md: `scripts/lint/run.py` before each commit, and `tests/test_code_style.py`. The search for copies reads `tui/` too.
- Textual's own way to press keys without a terminal, against the server and the fake model that are there.
- A few in a real pseudo-terminal: start, end, Ctrl+C, paste, resizing.
- A list of the page's commands compared with the terminal's, so that a new one on the page cannot be forgotten here.

## Much later: the terminal in the browser
Asked for on 27 Dec 2026, "for late in dev". The same terminal app in a tab of the browser. The first thing to look at is `textual-serve`, from the makers of Textual: it runs the app on the server and shows it in the page. It was not tried.
It must stand behind the sign-in of CalHarness, each user with a session of their own, since whoever reaches it is at the keyboard of the app. Nothing is built for it now.

Asked for again on 28 Dec 2026, "because why the hell not": Textual itself promises "Run your apps in the terminal or a web browser", so the app should need few changes. To find out when it is built:
- Whether real pictures, GIFs and live HTML arrive in that terminal of the browser. If not, the drawn ones have to do.
- Which keys the browser keeps for itself, such as `Ctrl+N`, `Ctrl+W` and `Alt+←`. Pairs after `Ctrl+X` are the second way.
- Copying and pasting, also of pictures, and opening links and files on the computer of the reader, not on that of the server.
- How a session of the page is handed to the app without a second sign-in, and that it ends when the tab is closed.
