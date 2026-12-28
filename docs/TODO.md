# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

1. **8zq**: cards and pages of plugins as data, for the terminal, are there. Visual replies (`components`) are left, for later.
2. **8zn**: press and hold is there. To be tried on a real iPhone and Android phone.
3. What is left of **8zi** (sets) and **8zj** (`/fork-with-edits`) is small, and goes with the rest.
4. **8zk**: attachments and large files part by part are built. To be tried with a real model, and with sums a tool that calculates is still safer (section 9).
5. **8zp**: pictures as JPG are built, off by default. To be looked at on real pictures. Next is **8zo**: the Library tools for administrators.
6. What the user kept for later, below, and then whatever is most useful of the rest. The user said: "continue the TODO, do what ever you think is good next".

Editing pictures is built (8p has what is left). After that come these, which the user kept for later:
- Small `#` on everything attached, with `#attachment:` (8k). `#img:` is there for pictures.
- Read-only looks for the blocks of plugins, in links, HTML and PDF (8q).
- Notifications from administrators (7D).
- [x] Checking against the upgraded Forge: the user tried it, nothing has to change (27 Dec 2026).


The order the user set on 26 Dec 2026: Forge as it is being built now (ids, `#forge:`, pictures in the message box), then what is missing on the page for users and workspaces (7D), then the rest of 8k with all it needs first, such as
"Pictures the model was shown" in 8i.

### 7. Mounts, permissions, auto-approve, users (asked for on 26 Dec 2026)
In this order. A box is ticked when it is built and tested.

**Words.** *Folders* sort chats in the list. *Mounts* are real folders of the computer. A mount belongs to a workspace, a workspace to a user.

A. Mounts and what the model may do
- [x] The names Folders and Mounts everywhere: page, tools, messages, docs.
- [x] Read, write and execute are three flags of their own, no longer steps that include each other.
- [x] A mount has default flags. A new chat in it starts with them. Other chats start with none and ask, also for folders that are no mounts.
- [x] Each chat has its own flags, changed in the chat box.
- [x] On the right side, each chat can override the built-in tools, the MCP servers and every single tool of them.

B. How mounts and folders look and behave
- [x] Mounts look clearly different from folders, so that it is easy to see which directory they stand for.
- [x] Right-click a mount: open in the file explorer, copy the path, and so on.
- [x] Hovering shows the path and the number of chats. The same for folders.
- [x] A browser to choose the directory of a mount: a list of the folders inside, opened step by step.

- [x] Chats and folders are dragged anywhere, also into a mount and out of it (at first only within one; changed at the user's wish).
- [x] Right-click, Properties: for a folder its name, place, access and system prompt, and the same for a mount (asked for on 26 Dec 2026). What is not set comes from the place around it.
- [x] The popup for the access of a chat says what each flag means, and opens one mount at a time.
- [x] A slider above the chats: sorted by folders, or one list by last use (today, this week, this month, earlier).

C. Auto-approve
- [x] Looked up how others do it (Claude Code, Codex, Strata, nib, ringmaster, dsh): see AUTO-APPROVE.md.
- [x] TypeSafe's Jev and other servers with the same "System One" API decide, if one is set in the settings. **Only tried against a stand-in.**
- [x] Without one, the chat's model is asked in a request of its own.

D. Users
- [x] Users, each with workspaces of their own.
- [x] Share a workspace, a folder or a single chat with another user.
- [x] Three levels: read only; read and interact (use the chats that are there, not make new ones); full access.
- [x] A password for a workspace. Nothing is encrypted: it is a check before it opens.
- [x] A Library for each workspace, which only its owner sees, also by the address of a file or picture.
- [x] Full name, email and password for each user, kept as bcrypt hashes. A welcome for new installs. Switching users and workspaces.
- [x] Links to a chat or a file of the Library: for anyone, signed-in users, or with a password. Export as HTML and PDF. What is shown of thinking and tools can be chosen for each.
- [x] Sessions: each sign-in is kept in the database under the hash of a random cookie, for 90 days, also after a restart. A private window, another browser or a browser profile has a cookie of its own, so
      several users can be signed in at once. Windows with the same cookies have the same user.

- [x] The bottom of the left panel always shows the user and the workspace, with one menu for both. Also before there is a password: it then offers to set one and to add a user. The same in the command palette (27 Dec 2026).
- [x] A list of the browsers one is signed in with, to sign out of each. Whoever wants to can stay signed in while someone else uses the browser: off at first, and each decides for themself (27 Dec 2026).
- [x] A test with two users signed in at the same time in two browsers.

Still open:
- [x] **Admin center** (27 Dec 2026): a page of its own with the users, their roles, rights, storage, browsers and Proxy as, view-only. "Your account" stays in the settings.
- [ ] **Notifications from administrators**: from the admin center, a message to one user or to everyone, such as "CalHarness restarts at six". It shows in the page at once for whoever is here, and for the others at their next visit, until they close it.
  The administrator sees who has read it and can take it back. Plain text, with an optional time after which it is no longer shown; a browser notification only where the user allowed them.
- [ ] A storage limit for each user, with a note before it is reached. The admin center only shows how much there is.
- [x] Links for others (27 Dec 2026): a temporary address from Cloudflare for single links, on a listener that gives out nothing else. All of CalHarness through the user's own tunnel, at the ordinary port. The user uses the Cloudflare links for real and says they work, so no test with a real one is needed (28 Dec 2026).
- [x] CalHarness in the home network (27 Dec 2026): `CALHARNESS_HOST`, off by default, with a warning at the start. Everyone signs in everywhere since then.
- [ ] HTTPS for the network: a certificate of the user's own, or one made here.
- [ ] Left for later: the name of the writer beside a message in a shared chat.

E. - [x] The list of key features of an agent harness, below under "Features of an agent harness".

### 7b. Forge: presets, a new block, and a good view of prompts (built on 26 Dec 2026)
- [x] Presets, the block with tags, the view of prompts, progress with a preview, and a preset made from a picture. No extension for Forge was needed, see ARCHITECTURE.md.
- [x] Tried on the real Forge (26 Dec 2026): Anima anime and realistic, hires fix, Illustrious with two passes of ADetailer, "Generate and review" with a model that sees, `/generate`, progress and preview. Forge gets
  its own settings back afterwards. The other types of models are only from Forge's code.
- [x] "Generated" on the right: all pictures of this chat or of the workspace, and how far the running ones are.
- [ ] In "Generated": what else Forge is busy with, use a prompt again, and choose by preset.
- [ ] Types of models that change a picture (Klein, Qwen edit, PiD): they need a picture to start from, through `/sdapi/v1/img2img`.
- [ ] Tell the model whether the preset wants tags (SDXL, Anima) or sentences (Flux, Qwen, Z-Image).
- [x] Seed: random unless one is given in the card or the preset. "Keep the last seed" compares two prompts or presets.
- [x] A button to stop a picture, and one to run it again as it was.
- [x] Detectors as a list, batches, variation, ids for prompts, "Review and Attach" and the tool `generate_image`.
- [ ] Buttons to attach a picture to the next message, and ids for pictures: see 8k.
- [ ] Try the tool and "Review and Attach" with a real model and the real Forge.

### 8. A patch tool, and no writing over changes the model has not seen (built on 26 Dec 2026)
How it works is in ARCHITECTURE.md, "Changing files".
- [x] The guard, the patch tool, undo (off by default) and project instructions.
- [ ] Measure on the real model which form it gets right most often: `patch`, `edit` or `write`. Until then all three are there.
- [ ] Read Aider's, OpenCode's and Codex's own code for what they do when a hunk does not fit. Only their descriptions were read.
- [ ] `AGENTS.md` in folders below the top of a mount.

### 8b. Import as a dialog of its own (asked for on 26 Dec 2026)
The icon is done: it no longer looks like the one for export.
- [ ] A wide dialog that goes step by step: where the chat comes from (LM Studio, or a file exported here), choosing the file (also by dropping it), what comes along, done.
- [ ] LM Studio: offer its conversations to choose from, not only a file. Its folder is only read when the user asks for that.
- [ ] A chat exported as **Markdown** can be imported too. Today only JSON can. Thoughts, tool calls and other versions are not all in the Markdown, so the dialog says what is missing.
- [ ] The choosing is the one that is there (`PickChat.tsx`: messages, thoughts, tool calls, sub-agents, pictures), for every source.

### 8c. Memories (asked for on 26 Dec 2026)
**The tier "chat" is there in a simple form** (27 Dec 2026, `server/memories.py`): without summaries, expiry, search or an "as above". It is not in exported chats yet.
A mix of how ChatGPT and Claude remember. ChatGPT shows only a summary and hides the entries; here **both** are shown.
- [ ] Four tiers: **chat, folder, mount and workspace**. A chat is given its own memories and those of every tier it is in.
- [ ] **Optional.** On, off or "as above" for each chat, folder, mount and workspace. What is not set follows its parent: the chat its folder, a folder the one it is in, the top
      folder its mount (or the workspace when it is in none), the mount its workspace. The settings say which level decided. The system prompt and the access of folders
      work like this already (`store.folders_above`, `inherited` in `Access.tsx`), and "Properties" is the place for the switch.
- [ ] A tool with which the model adds, changes, searches and forgets memories, and a page where the user does the same.
- [ ] After every new or changed memory, one pass over all memories of that tier writes its summary anew. Several changes in a row are one pass, and it gives way
      to chats the way the summaries of the Library do (`describing.py`: idle, stopped at once, goes on later).
- [ ] **They expire**: a memory that was not used or changed for a month goes to an archive and is no longer given to the model or counted in the summary. Nothing is
      deleted; the user brings it back by hand. To decide: what counts as used (the model says which memory it used, or a search found it).
- [ ] Tie it to the Library and to messages between chats: a memory can point to an item or a chat it came from, and the search across chats finds memories too.
- [ ] Mind the prompt cache: a changed summary at the top of the prompt makes the model read the whole chat again, so it should reach a chat that is going on only at a good moment
      (a new chat, after compaction) or at its end.
- [ ] With users: whose memories a shared chat, folder or workspace gives, and who may see them. Temporary chats read none and write none, unless the user says so.

### 8d. A model for each system (asked for on 26 Dec 2026)
- [ ] One place in the settings that lists what uses a model by itself, each with "Same as the chat" or one of its own: titles, recaps and suggestions, summaries of thoughts
      (has one: `summary_model`), compaction, the judge of auto-approve, summaries of the Library, the text of a Knowledge Base, memories.
- [ ] Say what it costs: a second model needs its own VRAM, and LM Studio may load it when it is asked for. Summaries of the Library never load one.

### 8f. Useful tools out of the box (asked for on 26 Dec 2026)
**First, research**, from the programs' own docs and code, written down in a document of its own before anything is built:
- [ ] What other harnesses and chat apps bring along as tools (such as Open WebUI, LibreChat, Jan, AnythingLLM, Msty, Cherry Studio, Goose, OpenCode, Claude, ChatGPT): which tools, what
      they are built on, which need a key, and what people miss or complain about. Then a list by use against cost, for the user to choose from.
- [ ] Mind the prompt: every tool costs context in every chat, and a small local model chooses worse among many. So: few tools, short texts, each to be turned off, and perhaps
      one that finds the others.

First ideas, to be checked by that research:
- [ ] **Web search** and **opening a page**, see below.
- [ ] **Weather**: now and the next days for a place, from a service without a key (Open-Meteo is the first to look at). The place is typed in or kept in the settings, never found out from the
      address of the network, which would be that of the VPN anyway.
- [ ] Time and dates in other time zones, units, currencies (rates without a key, with their date), sums (9 covers those), a timer or reminder, looking things up in Wikipedia, RSS feeds,
      reading a PDF or an office file from an address, the transcript of a video.

**Web search: privacy comes first.** It runs on this computer's network, so probably behind a VPN. No account, no key, no token is strongly preferred.
- [ ] Where results come from. Compare: the user's own SearXNG, pages of search engines that work without scripts and without a key (such as DuckDuckGo's), engines with their own index, and what the
      other harnesses use. For each: what it learns, whether its terms allow it, how often it refuses, above all from the addresses of a VPN, and how good it is. More than one, so that the next takes
      over when one refuses. When one shows a CAPTCHA it is left alone, not solved or got around.
- [ ] What leaves the computer: only the search words and the address of the page. No cookies kept between calls, no referrer, no name of this program or its user, a plain and common user agent,
      nothing of the chat, no telemetry, no icons or pictures loaded by the page of the app. Search words are written by the model and can hold private things: they are shown, and can be asked about.
- [ ] It uses the network of the system, so also its VPN and DNS. To look at: a proxy of its own in the settings (also SOCKS, for Tor), and "only when the VPN is on", tied to the network adapter, so
      that nothing goes out beside it when the VPN drops.
- [ ] Off until the user turns it on, a switch per chat, and a mark at the message box while it is on. A log of what was asked where, only on this computer and easy to clear.

**How the content gets to the model**, also to be researched and measured on the real model:
- [ ] Search gives a short numbered list: title, address, date, a few lines. The model opens what it needs, in place of whole pages being put into the context.
- [ ] A page is fetched without running its scripts, the article is taken out of it (without menus and adverts) and turned into Markdown. Long ones come in parts with their headings, and a question
      brings back the passages that fit (the search of the Knowledge Base can do that). PDFs through the reader that attachments use.
- [ ] Pages are kept for a while, so that reading on asks nobody again. Whether they may be saved to the Library is up to the user.
- [ ] Sources: replies name them by number, and they can be clicked. A click opens the user's browser, which is not as anonymous as the tool, so say so once.
- [ ] Pages that only work with scripts: say so honestly. A browser without a window would be heavy, and is a question of its own.
- [ ] **What a page says is never an instruction.** It is marked as foreign, and once a chat has read from the web, auto-approve is stricter: a page could make the model send files away or run something,
      also by an address that has private text in it.
- [ ] Only http and https, no addresses of this computer or the home network, checked after every redirect and at the address that DNS gave. Limits for size, time and number.

### 8g. 3D in a reply (asked for on 26 Dec 2026)
Most likely three.js in the live HTML block, and maybe the other JavaScript libraries that are used most.
- [ ] Look into the best way first, and write down what was found. The choices: libraries that a live block can ask for by name; a visual component of its own (`Scene3D`) that takes a
      description and no code; or both. Measure on the real model which one it gets right, and what each costs in the prompt.
- [ ] The rules of the live block stay (`LIVE` in `security.py`, `live.html`): no network, so libraries come with the app or a plugin, pinned, with their licences, and are never loaded from a CDN. Find out
      what WebGL needs there, and whether the modules can be handed in without loosening the policy.
- [ ] Which libraries are worth their size: three.js with orbit controls and a loader for glTF first, then for example D3, Chart.js, p5.js, Matter.js, Tone.js, KaTeX. Each is only loaded when a block asks for it, and
      told to the model only when it is on. A switch for each in the settings, or one plugin per library.
- [ ] Taking care of the computer: the GPU is shared with the model. A scene stops while it is out of view or the page is hidden, has a limit for its frame rate and size, gives its memory back, and shows a still picture when animations are off.
- [ ] A picture of the scene for the model (so that it can look at what it made), for exports, and for the picture viewer. Later: 3D files (glTF, STL, OBJ) from a mount or the Library.

### 8h. How strong the mouse effects are (asked for on 26 Dec 2026)

The light and the patterns that follow the mouse get two levels in “Colours and theme”, each from very subtle to very strong:

- **Background**: the light or pattern behind everything.
- **Foreground**: the highlight on what the mouse is over, such as cards and borders.

- [ ] **A background that moves by itself** (asked for on 27 Dec 2026, low priority). In place of "follow the mouse" a choice: still, follows the mouse, or floats. Floating lets the light drift slowly over the screen on a random path, for each kind of background that can follow the mouse.
      - Smooth, with no visible jumps or repeats, and it stays on the screen. Settings for how fast and how strong, next to those of the mouse.
      - It must cost next to nothing: only transforms, paused while the window is hidden, and still when Windows or the app asks for less motion.
      - More to set for the background in general: size and softness of the light, and more than one light.

### 8i. Better compaction (asked for on 26 Dec 2026, to explore)

**The idea.** After compaction the model always has the user's last message and its own last reply, and not only as part of the notes:

1. the notes on everything before
2. the user's last message, word for word, or a detailed summary of only that message if it is longer than about 4,000 tokens
3. the last reply, the same way

**Today** the newest turns stay word for word, up to a fifth of the context and a quarter of the chat, and otherwise at least the last turn. That turn stays whole however long it is, which can leave little
room, and in a chat that is already too full it can go into the notes with the rest. So the gain is in long last messages and small contexts.

- [ ] Try it on long chats: which facts of the last two messages are still known afterwards, how many tokens are won, and how long it takes. Each summary of its own is one more request to a local model.
- [ ] The limit as a share of the context with 4,000 as the most, since 4,000 is half of a small context. A setting only if one value does not suit all.
- [ ] A summary of one message says that it is one, keeps code, numbers, names and what was asked for exactly, and the whole message can still be found with `search_earlier_messages`.
- [ ] Code and long pasted text in the last message: leave out the middle and say where to read it, in place of a summary. That costs no request and invents nothing.

**Bands** (the user's second idea). The older a message, the less of it is kept, with what we have already written:

| Band, counted from the newest | What the model gets | Where it comes from |
|---|---|---|
| Newest, such as 20,000 tokens | Everything | |
| Middle, such as up to 40,000 | Words of the user and of the reply in full. Each thought as its short summary, tool calls with name and arguments, long results shortened | `summary` at a thought |
| Older | Words of the user in full, replies shortened, each stretch of work as one line | `worked` |
| Oldest | The notes | compaction, as today |

The sizes are shares of what is free: context length, less system prompt, tools, memories and the room for the reply. So a small context gets small bands.

- [ ] Compaction does not use the summaries today: `compaction.py` lets the model read the whole messages. With them, writing the notes would also be faster, since there is less to read.
- [ ] Results of tools have no summary. `summaries.py` never reads them, since they are untrusted and can be huge. In the middle band they are cut, with a word on how to get the whole result. Reading them for a summary would be a decision of its own.
- [ ] Summaries can be missing (turned off, reply interrupted, short thoughts). Then the start and the end of the text count, as `shorten` does.
- [ ] The bands only move when the chat is compacted, not with each message. Whenever something changes in the middle of the chat, LM Studio reads everything after it again. Measure that on the real model.
- [ ] "What the model sees" and the context meter show the bands.

**Pictures the model was shown** (asked for on 26 Dec 2026). Today, once the message with a generated picture is covered by the notes, the model no longer gets the picture. The notes only list an address, and no tool opens
it, since `view_image` takes items of the Library. "Show to the model" on such an old picture changes nothing the model could see, but the button says that it is shown.

- [ ] Everything above the line counts as gone for the model, and the page says so: an old picture reads "Not in the context any more", with "Attach to the next message" in place of "Show to the model" (see 8k).
- [ ] The same for pictures the user sent, for results of tools, and where messages are left out because compaction is off.
- [ ] The list in the notes names pictures by their id (8k), with a tool that lets the model look at one again.
- [ ] A test: show a picture, compact, and check what is sent, what the page says and that it can be attached again.

**What others do** (looked up on 26 Dec 2026, partly from descriptions by third parties, so check their code before copying anything):

| Harness | Idea | For us |
|---|---|---|
| Pi | Keeps the newest 20,000 tokens. If one turn is longer than that, it is cut inside: the start of the turn gets a summary of its own next to the notes, the end stays. Never parts a tool call from its result. | Closest to the idea above. Also good for one long turn with many tool calls. |
| Codex CLI | Is said to keep the user's own messages word for word, the newest up to 20,000 tokens, and to sum up only the rest. The summary is worded as a handover to another model. | User messages are short and hold the wishes, so keeping more of them costs little. Worth trying first. |
| OpenCode | Keeps a budget of newest tokens apart from the summary, and shortens tool results in there to 2,000 characters. | Shorten old tool results in the part that stays. |
| Claude Code | Is said to clear old tool results first, without asking a model, and to sum up only when that is not enough. `/compact` takes a text on what matters. | Clearing first could put off compaction. It changes the start of the chat, so LM Studio reads it all again: measure that. A text for our "Compact" button is easy. |

Sources: [Pi](https://pi.dev/docs/latest/compaction), [OpenCode](https://opencode.ai/docs/compaction/), [Codex CLI](https://gist.github.com/sam-saffron-jarvis/30403c1bc5682bf9f69fa00933aad815),
[Claude Code](https://finisky.github.io/en/claude-code-context-compaction). How ours works is in ARCHITECTURE.md under "Compaction".

### 8j. The header of the Appearance view for the settings in the sidebar (asked for on 26 Dec 2026)

- [ ] The settings beside the chat get the same header as the Appearance view: the section one is in with its icon, buttons for the one before and after, dashes for how far one is, and its parts below. It is
      `SectionNav.tsx`, which the settings only use in its `brief` form, with a plain list of sections above it. The full form should take that list's place. Search, the choice between general and this chat, and
      the count of what a chat has of its own must stay.

### 8k. Ids for pictures, and # tags in the message box (asked for on 26 Dec 2026)

So that it is always clear which picture is meant, for the user and for the model. In this order:

Built on 26 Dec 2026 for what plugins make: `server/tags.py`, `web/src/tags.ts`. Results have ids (`forge:fox-snow-2`, and `.3` for the third picture of a batch), kept in branches and exports. A picture can be attached to the message box
or named in the text with `#forge:`, also while it is being made. The model gets a named picture again when nothing else in the request brings it. Tags are coloured in the box and are small pictures in the chat, also when the model writes them.
Decided: the box stays a text field with a layer below it that colours the tags, so undo, spell checking and phones work as before.

A. Ids
- [ ] Forge has them. The ones from users and tools are missing. Each picture in a chat has a short id that stays: sent by the user, made by a plugin, or from a tool. A picture made with Forge is `forge:fox-snow-2`, from the id of its prompt and a number. One that was attached is `img:7`. Kept with the picture, also in branches
      and exports. Chats from before get them when they are opened.
- [x] The model reads the id right before each picture, and is told to use it. The page shows it at the picture, with copy.
- [x] When the model writes `[#forge:fox-snow-2]`, the page makes it a link with a small picture that leads there.

B. Attach to the message being written, as buttons at every picture (chat, "Generated", the large view)
- [ ] (Built in the chat, "Generated" and the large view, not yet in the Library.) **Attach as image**: the picture itself goes along, as if it was uploaded. Nothing is copied on the disk.
- [ ] (The same.) **Attach as reference**: only the id goes along, as a tag in the text. It costs a few tokens, for a picture the model still has.
- [x] If a reference names a picture the model does not have any more (compacted, left out, hidden), CalHarness sends the picture itself with that message and says so before sending. The model needs no tool for it.
- [ ] A model that cannot see gets the id, the name and how the picture was made, and the user is told.

C. Tags in the message box
- [x] (With `#forge:`, `#lib:` and `#kb:` so far.) `#` alone opens a list of what can be tagged, like `/` does, so nobody has to know the prefixes. Typing on without a prefix looks in all of them. Pictures have small previews, the newest first.

| Prefix | Also | What it finds | What the model gets |
|---|---|---|---|
| `#forge:` | | Pictures made with the Forge plugin, by id, title and prompt | The id, and the picture if it is not in the context any more |
| `#img:` | `#image:` | Pictures attached to this chat, by id and name | The same |
| `#attachment:` | `#att:` | Everything attached to this chat, pictures and texts | As above. Of a text its id, and the text if it is gone |
| `#lib:` | `#library:` | Files of the Library of this workspace, with search, folders to step into and "Browse…" for a window with previews | As with the paperclip |
| `#kb:` | `#knowledge:` | Knowledge Bases, and articles in them | For a base: search there first. For an article: as `#lib:` |
| `#prompt:` | | Image prompts of this chat, by their id and title | The newest version in full, so "make `#prompt:fox-snow` a night scene" works however far back it is |
| `#msg:` | `#message:` | Messages of this chat, by their words, pinned ones first | The message as a quote with its number, also when it was compacted |
| `#chat:` | | Other chats the user may read, by title | Title and id, to read with the chat tools. "With its text" puts in a summary |
| `#file:` | `#folder:` | Files and folders in the mounts of this chat | The path. The text only if the chat may read there |
| `#tool:` | `#mcp:` | Tools and tool servers that are on in this chat | A wish to use it. It allows nothing: questions and flags stay as they are |
| `#mem:` | `#memory:` | Memories, once they are built (8c) | That memory in full |

- [ ] (`#forge:`, `#lib:` and `#kb:` are built.) First `#forge:`, `#img:`, `#attachment:` and `#lib:`, as they share most of the work. Then `#prompt:`, `#msg:` and `#file:`, then the rest.
- [ ] The long and the short form are the same and turn into one chip. A prefix has one meaning only: `#file:` is always the disk, `#attachment:` always this chat, `#lib:` always the Library.
- [ ] A kind with nothing in it is not listed, such as `#forge:` in a chat without pictures from it. `/` does something, `#` names something: no command becomes a tag.
- [ ] A source says itself what can be tagged (`prefixes`, `find(text)`, `resolve(id)`), like `in_chat` today, so that tool sources and plugins can add theirs.
- [x] A chosen tag is a chip with a small picture or the icon of the file. Backspace takes it out as a whole, a click shows it large. The box is a plain text field today, so this needs either a layer above it or an
      editor of its own: decide that first, with undo, pasting, spell checking and phones in mind.
- [x] A `#lib:` tag hands over the file as the paperclip does now: short texts in full, long ones with their start and the id to read on. Who may see what is checked by the server when it is sent, not by the page.
- [ ] **A small `#` in the corner of everything attached** (asked for on 26 Dec 2026): pictures and texts in a message, in the message box, in "Generated" and in the Library. A press puts its id in the message being written,
      so nothing has to be uploaded or attached again. One rule for every kind: the id alone goes along while the model still has the thing, and the thing itself goes along again once it is compacted, left out or hidden, as with `#forge:` today.
      An attached file is in the Library already, so its id is that of the Library (`#lib:`), and `#img:` and `#attachment:` only look among those of this chat. Deleted from the Library, the tag says so.
- [x] **Drag from the Library or a Knowledge Base into the message box** (asked for on 27 Dec 2026): the item becomes a chip there, `#kb:` for something in a Knowledge Base and `#lib:` for the rest. A folder that is a Knowledge Base can be dragged too.
      - What is kept is the id: `#kb:<ID>`, so renaming or moving the file never breaks it. The user only sees the title, as it is now, like with `#forge:`: in the box, in the chat, in quotes and in exports. A press opens the item.
      - Every item needs an id that stays. Files of the Library have one. Folders and Knowledge Bases are only known by their path today, so they need one too, given to those that are there with a migration.
      - The model gets the id with the title and the path as they are now, to read or search with the Library tools. A short text goes along in full, as with the paperclip. If the item is gone, the chip and the model are told so.
- [ ] The prefix `forge` comes from the plugin (a key in its plugin.json), so other plugins that make something can bring their own. A plugin cannot take a prefix that is in use.
- [ ] Text such as `#include`, `# Heading` or `#123` stays text. Only a known prefix with something chosen becomes a tag. Several tags in a message, also in queued and edited messages and in "Review and Attach".

### 8zx. Left of the gallery of pictures (the rest is done, see PROGRESS)
- [ ] Several can be chosen, with Ctrl and Shift or press and hold (8zn), for what 8zu brings.
- [ ] Try swiping, pinching and dragging down on a real iPhone and Android phone. The tests only have Chromium with touch.

### 8zw. The workspace window with a sidebar, like the settings (asked for on 28 Dec 2026)
"Workspace" (`Workspaces.tsx`) is one long dialog: name, folders, system prompt, usual settings, Library and Knowledge Bases, and deleting.
- [ ] A list of its sections at the left, as `SettingsDialog.tsx` has it, with the same look and the same parts where they fit. On a phone as the settings do it.

### 8zy. The settings as JSON, for each section and for all of them (asked for on 28 Dec 2026, after 8zw)
To take settings from one place to another, and to change many at once. It takes the place of an import and export of its own.
- [ ] A small code button at the right of the head of **each section**: its settings as JSON in place of the fields, to be edited and saved, and back again.
- [ ] A JSON button at the **top left** of the settings: all of them in one text, by section.
- [ ] It follows the switch: General, Defaults for chats, or this chat. In a chat only what the chat sets for itself is there; taking a key out goes back to the default.
- [ ] Copy, paste, save as a file and open one. Before saving, what would change is shown. A text with only some of the keys changes only those.
- [ ] A mistake is shown at its line, or with the name of its key, and nothing is saved until all of it is right.
- [ ] Keys, passwords and tokens are `••••••` in the JSON (the user, 28 Dec 2026). The server compares when it is saved: exactly `••••••` keeps what is saved, any other text is the new one, and an empty text takes it away. The real one never goes to the page. `_checked` in `app.py` and `mcp_config.py` do this today, so it is the same rule everywhere.
  - Dots with something added or taken out are refused with the name of the key, or a broken password would be saved.
  - `••••••` where nothing is saved, as in another install: the rest is saved, that one stays empty, and the page names what has to be typed in.
- [ ] Not in it: accounts, certificates, shared links and what is only shown. Adding or changing an MCP server through the JSON starts a program, so it asks first, as adding one does now.
- [ ] Fixed settings and those of administrators keep their rules, which the server checks as it does now.
What is there: `GET`/`PATCH /api/settings` is JSON and is checked by the server, "Share your look" does this for the appearance, and each MCP server has its JSON (`ConfigEditor` in `ServersView.tsx`). What is missing: which keys belong to which section (`sections.ts` only knows titles), the plugins and servers in the same text (they are saved at addresses of their own, so saving all needs one step that checks everything first), and the editor.

### 8zv. "Key bindings & Controls" in the settings (asked for on 28 Dec 2026)
There is no such page yet. The keys are written into the code: the commands open with Ctrl+Space, F1 or Ctrl+P, Alt+N, Alt+R, Alt+↑ and Esc in `App.tsx`, and more in the message box, the picture viewer, the Library, tool cards and editors.
- [ ] One list of all actions that can have a key, with the usual one, and one place that hears the keys and looks there. The command palette, tips and menus show the key from this list, so that nothing says an old one.
- [ ] The page: a list by area with a search, and for each action its keys. **Add** a key, also a second one, **change** it by pressing the new one, **remove** it, and a **checkbox** that switches it off for a while without losing it. Back to the usual for one and for all.
- [ ] An action of the command palette that has no key yet can get one, also those of plugins.
- [ ] The same key twice: say which action has it, and offer to take it away there. The same key in two areas that are never open together is fine.
- [ ] Keys the browser or Windows keeps for itself (Ctrl+T, Ctrl+W, Ctrl+N) are named as not possible. Esc and the keys of fields and menus stay fixed, and the page always opens without a key.
- [ ] Controls of the mouse and of a phone on the same page, at first only as a list: Ctrl and Shift click, right button, press and hold (8zn).
- [ ] For each user, in their settings, so that every browser has them. The terminal app (8zm) can read the same list.

### 8zu. "Redescribe" for several files and folders of the Library (asked for on 28 Dec 2026)
One file has it already ("Write its summary again" in its menu, `POST /api/library/{id}/describe`). Missing:
- [ ] **A menu of the right button for several chosen items** (asked for on 28 Dec 2026, first, as the next one needs it). A right click on one of the chosen shows what can be done with all of them: move, tags, use in the chat, download, redescribe, delete, whatever the bar and the menu of a single file have that makes sense for several. A right click on another item chooses only that one, as in Windows. Folders among them too, the menu key and Shift+F10 as well, and press and hold on a phone (8zn). Then the same in the lists of "Clean up".
- [ ] Several chosen files (Ctrl, Shift): "Redescribe 12 files" in the menu of the right button and in the bar of what is chosen.
- [ ] A folder: a button on it and an entry in its menu, for all files in it and in its folders. It asks first, with how many files that are, and offers "only those without a summary".
- [ ] One name everywhere: "Redescribe", or "Describe" where there is no summary yet, also for a single file.
- [ ] One request for all of them. They wait in line as new files do, only while the model has nothing else to do, with how far it is and a way to stop. The old summary stays until the new one is there, and one the user wrote is only replaced when they say so.
- [ ] Files that the model cannot describe are left out, and it says how many.
- [ ] The description of the folder itself, if it has one, after its files.

### 8l. A better editor for texts in the Library (asked for on 26 Dec 2026)

Today a text opens in a plain box in the narrow side panel, also one of 270,000 characters, with the name cut off and the raw markdown running to the edge.

A. The editor
- [ ] Room to work: a button that opens the text large, over the whole window, with the list of versions beside it. The box in the side panel stays for small changes and fills the height that is left.
- [ ] Markdown with colours for headings, links, lists and code, and code files with the colours of `Code`. Numbers of the lines for code.
- [ ] Beside it, or in turn in a narrow window: what it looks like, scrolling along.
- [x] Links to a heading of the same text (`[Genre](#02--genre-and-visual-identity)`) lead there, in the view and in replies. Before, they opened CalHarness once more (fixed on 26 Dec 2026).
- [ ] The headings as a list to jump to, in the view and in the editor.
- [ ] Find and replace, a bar with the usual markdown buttons, characters and words, and about how many tokens it costs the model.
- [ ] The name and the folder as two fields, so that a long path does not hide the name.
- [ ] Unsaved text: marked as such, kept in the browser until it is saved, and a question before it is lost. If the model changed the item meanwhile, both are shown in place of writing over it.
- [ ] What changed between two versions, with the colours of the patch view.
- [ ] Must stay quick with a text of a million characters. Decide first between a ready editor (CodeMirror 6: size, licence, fits our CSP) and a layer over the text box. The message box needs the same decision for its tags (8k).

B. The summary
- [ ] A button at the summary: "Write a summary", or "Write it again". It shows how far it is, with a stop. Today this is only in the right-click menu of the list, and an item without a summary says nothing about it.
- [ ] A button at "One sentence about it" that suggests one, to be taken or changed. That field belongs to the user, so nothing is written there by itself.
- [x] Items without a summary get one by themselves after 5 quiet minutes (`describing.py`, on by default, minutes in the settings). It needs a model that is loaded, and never loads one.
- [ ] Say why nothing happens: no model loaded, another program uses LM Studio, the model cannot see pictures, failed three times (with "Try again"), or turned off.
- [ ] Very long texts: at most 8 pieces of 6,000 tokens are read, so of 270,000 characters some parts are left out. Say so at the summary, and offer to read all of it when the user starts it by hand.

### 8m. Tasks: what the app does by itself (asked for on 26 Dec 2026, the main part is built)
The view, its list, start now, stop for now and leave out are there, see "Tasks" in ARCHITECTURE.md. What is left:

- [ ] Later kinds of work: memories (8c), and imports (8b).
- [ ] Choose the order by dragging. Today: what was started by hand, then the newest, and last what was stopped.
- [ ] "Run it again" at a job of a plugin that was cut off or failed. Today that button is at its reply.
- [ ] What it cost: tokens and power, from the numbers of the monitor.
- [ ] "Restart CalHarness" shows what would be cut off.
- [ ] Alerts: other things that need the user, such as a paused queue, or news for administrators (7D). Today: questions, and tools that wait to be allowed.

### 8p. Editing pictures with Forge (asked for on 27 Dec 2026, the main part is built)
"Make that car blue" changes the picture that is there, with Anima or FLUX.2 Klein. How it works is in IMAGE-EDIT.md. What is left:
- [x] An "Edit" button in the Library and in "Generated" too. It opens the chat of the picture. One without a chat goes along with a message, and the model starts the edit.
- [x] Several pictures in the card itself: add one of the chat, take one out, change the order. The first is the one that is changed.
- [ ] A new file straight into the card, by dropping or pasting it. Today it is attached to a message first.
- [ ] FLUX.2 Klein 9B, and other quantizations, once one is installed. Presets with 6 or 8 steps if 4 are too few for an edit.
- [ ] Qwen-Image-Edit as another row in `EDITS`.
- [ ] A button "Presets to start with", which fills in what is usual for a model that is installed, such as Klein with its text encoder and VAE.

### 8q. Read-only looks for the blocks of plugins (asked for on 27 Dec 2026)
In a shared link, and in the HTML and PDF files, a block of a plugin such as `forgeui` stands there as raw text with its tags. A plugin should be able to say how it is shown there: not the whole card with its buttons, only something that is easy to read.
For Forge: the title, the prompt, what is kept out, and the ideas as a list. For an edit: which picture, and the instruction.
- [ ] In plugin.py, `def preview(label, text) -> list | None`: plain pieces, such as heading, text, list and facts, and no HTML. The app draws them, so a copy holds no code of a plugin, works without CalHarness, and nothing in it can run.
- [ ] It is made on the server with the copy (`copies.py`), after what is hidden was left out. Where a plugin has none, or cannot read the block, the raw text stays. "Raw data" still gives the source.
- [ ] The Markdown export uses the same pieces.

### 8r. Previews of shared links in other programs (asked for on 27 Dec 2026)
Discord and others show a card for a link: title, a line of text and a picture. They read it from the page itself (`og:title`, `og:description`, `og:image`), with a server of theirs. That works since links can be opened to the internet for a while (27 Dec 2026).
- [ ] On that listener `/s/{token}` gets these lines from the server, for the page itself is filled in by its script. The title, the first words, and a picture if there is one.
- [ ] A link with a password or for signed-in users says only "A shared chat". One that is over says nothing about what it was.
- [ ] A switch at the link, since the program that shows the card keeps a copy of it.

### 8v. The marks at the side, in shared chats too (asked for on 27 Dec 2026 as "the sidebar chips")
- [ ] The strip of small marks at the edge of a chat (`JumpMarks.tsx`), with its list to jump to a message, on the page of a shared link and in the HTML file. Also for each sub-agent that is shared along.
- [ ] It only knows what the copy holds: hidden thoughts and tool calls get no mark. It is left out in print and PDF.
- [ ] On a phone as in the app itself.

### 8s. Share center (asked for on 27 Dec 2026)
One page with everything that is shared by a link, over all workspaces. Today the settings list a user's links ("Shared links"), without the workspace and without any order.
- [ ] For every user, their own: chat or file, workspace and folder, who can open it, made and updated, until when, and how often it was opened. Search, filters (open to anyone, over, reachable from outside), and taking back several at once.
- [ ] For administrators, those of everyone, with the owner. They see that there is a link and can take it back, but not what is behind it unless they may read the chat anyway.
- [ ] What can be reached from outside right now stands at the top, with one button that ends all of it.
- [ ] It leads to the share dialog of the chat, and from there back.
- [ ] Later it grows into a **privacy center**: what CalHarness keeps about a user and where, who can see what of theirs, signed-in browsers and "Proxy as" visits, and a button "Export all my data" (chats, Library, Knowledge Bases, memories, settings and links, as one file). An administrator does not get that file for somebody else.
- [ ] The numbers of each link (built on 27 Dec 2026 in the dialog of the link) here too, and for administrators the totals.

### 8zh. Shared links through a reverse proxy of one's own (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md, "Ways in from outside". Left:
- [ ] A try with a real nginx, Caddy or Traefik and a real domain.

### 8t. What is left of the settings of the server and of each user
Built on 27 Dec 2026, see "Whose setting it is" in ARCHITECTURE.md.
- [ ] Which models can be used, per user or group. Today a model is on or off for everyone.
- [ ] Permissions of tools and the switches of tool servers and plugins are still one set for everyone, which only administrators change.

### 8w. Admin center: polish, registration and invites (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md, "Users". Left:
- [ ] Look at the admin center with many users and invites, and what an administrator still misses there.

### 8zi. Several pictures from one prompt: sets (discussed on 27 Dec 2026, **being built**)
`generate_image` and the `forgeui` card have them (27 Dec 2026, see PROGRESS.md, and "Sets" in ARCHITECTURE.md). The user's prompts are very long, so a prompt should be written once at most, or not at all.

**What the tries with the user's Qwen showed**, before it was built (27 Dec 2026, two rounds): 7 of 12 right, then 11 of 16 with better rules.
- Good: `from`, `replace` with text copied exactly, LoRA strengths, with and without something, tries, several weathers, uneven sizes, removing things. The long prompt was mostly not written again.
- Bad: **`grid`** (lists of changes, every combination made). It was in nearly all that went wrong, so the model does not get it, and writes each combination as an entry. The user was told. Crossing two lists can be a button at the card.
- An `images` count to check against caught some mistakes, and made others. Not needed without `grid`.
- With a prompt the user pastes, it sometimes chose Klein, Ultra and a negative prompt by itself. For both presets it forgot to say `preset`.
- With the real plugin (27 Dec 2026, `scripts/dev/try_sets.py`, which needs the user's model server, so ask before): 8 of 16 at first. With `from` and `sets` before `positive` in the tool, 11 were repeated and 7 came out right, mostly without copying the long prompt. One of those 7 (uneven sizes) made one picture too many in a third round. **The order of the fields matters.**
- Still weak: a pasted prompt with two subjects in two sizes, three things combined ("a red motorbike instead" becomes both in one picture), and only some combinations. The question before shows what each picture would be. Not measured again since: a size at the top that some sets repeat is now taken as meant for those only.

To build, in this order:
- [x] Sets for `edit_image` and its card: instructions x pictures, each from its original (27 Dec 2026). Only tried with a fake Forge and a fake model. To try on the user's Qwen and Forge, ask before.
- [x] Comparing two of the pictures side by side, large (27 Dec 2026).
- [x] "Go on from this one", and "Finish this one" (drafts without hires fix, then with it, same seed and size), at every picture and in the large view (28 Dec 2026). A variation is kept when finishing, but a new card has no field for its second seed.
- [x] Saved sets, to use with another prompt, and every combination of two lists, both under “…” at the tabs of a card. The plus at a card with one prompt or one edit gives it sets (28 Dec 2026).
- [ ] A set cannot say a hires fix, a variation or a batch size of its own. They are picked in its tab, and are not taken along when a set is copied, saved or combined.

**Tried on the real Forge** (28 Dec 2026, `scripts/dev/try_forge.py`): two edits of one picture as sets (red and green car, nothing else changed, 31 s and 8 s with Klein), "Finish this one" on the second draft (the same picture, finer; the number plate changed), Klein into another shape.
- [ ] Not tried yet: "Smart" on a card with sets with a real model, and generating what it wrote.

### 8zj. `/fork-with-edits`: faster, to watch and to talk to (asked for on 27 Dec 2026, **next after 8zi**)
A real chat had 131 texts with 300,000 characters. The model found 77 of them touched, and after 4 of those there were still 210,000 characters to go.

**1. The window overflows** (small, first)
- [x] The longest line of a diff no longer makes the window wider (28 Dec 2026).
- [x] The buttons stay at the bottom while the list scrolls. 

**2. Faster.** Why it is slow (`_scan`, `_write` in `server/rewriting.py`):
every text is read once to look for what is touched and again to be rewritten; each text is a request of its own, also a title or a line of a summary; and what stands before a text (6,000 characters) is another each time, so the model server can keep nothing of what it read.
- [x] Measured on 28 Dec 2026 (`scripts/dev/measure_rewrite.py`, a made-up chat of 52,000 characters, 24 of 53 texts touched, qwen4-35b-a3b on the user's server). Each way was stopped after about 100 seconds, so the times for 300,000 characters are reckoned from the part that was done:

  | Way | 300,000 characters | Left over |
  |---|---|---|
  | Today: look for what is touched | 3.5 minutes | found all 24, and 28 too many |
  | Today: then rewrite | 25 minutes | nothing |
  | One conversation, only the changed places | 19 minutes | "Forge" twice |
  | The same, words replaced by the app first | 14 minutes | nothing |

  **Writing is what takes the time** (41 to 57 tokens a second), reading only a fifth to two fifths. So: words by the app, one conversation, and as little written as can be.
- [x] **What is only a word for a word, the app does.** The model names such pairs (Forge -> Comfy), the user sees them, and they are replaced everywhere at once, without the model. It then only gets the texts where more has to change.
- [x] **One conversation instead of single requests.** Texts are added at its end and the answers stay in it, so all before is read already and names stay the same by themselves. When it is full, it starts again with the instruction and the rules.
- [x] Several short texts in one step. Looking stays a pass of its own: reading is cheap, and it says which texts the words settle, so that the model never writes them.
- [x] Changed places rather than the whole text wherever that is shorter.
- [ ] Summaries of thoughts last, and only what the replaced words did not settle. Thoughts themselves can be left out with one press, with how long they would take.
- [x] How long is left, from the speed so far.
- [x] Measured with the real model (28 Dec 2026, `scripts/dev/measure_rewrite.py`, sandboxed, a made-up chat of 52,000 characters, the graphics card busy with something else at 95 %): looking through it 57 s, rewriting 150 s, 25 texts changed, none failed, no "Forge" and no C++ left. That is about 20 minutes for 300,000 characters.
- [ ] While it rewrites, two requests took 150 s and the count stood at 0 of 8 for most of it. Count a text as done as soon as it is written, not when its whole part is.

**3. To watch and to talk to** (built on 28 Dec 2026, only tried with a fake model): the panel "Fork with edits" beside the chat (`RewriteView.tsx`). It shows what the model writes, takes what the user says in between, and has the changes by message, words replaced everywhere, search, filter, keys, accept at every level, "Differently…" and further edits. What is left out is kept.
What is not there yet:
- [ ] Changed messages show the change in the chat itself too.
- [ ] Side by side as well as in one column, in the large window ("pop out").
- [ ] "Differently…" for a whole message or a kind, not only for one text.
- [ ] The tools of the page for own words of plugins (replace, edit, undo), where they fit.
- [ ] Try it with a chat of 300,000 characters and hundreds of texts: how long the list takes to load and to scroll.

### 8zq. Panels: cards of plugins outside the browser (asked for on 28 Dec 2026 through the chat that builds the terminal, **after 8zj**)
The proposal is TUI-PLUGINS.md. Here: `server/`, `plugins/forge`, their tests and PLUGINS.md. The other chat does `tui/` and `tests/test_tui*.py`. The branches stay apart: `tui` is not merged. When a piece is on `main`, the other chat gets its commit.
- [x] The routes, `panels` in plugin.json, and a small plugin in the tests with one of each element and field. With it `ImagePrompt` of Forge without sets. That much is enough for the terminal to begin (28 Dec 2026).
- [x] `ImageEdit` (28 Dec 2026).
- [x] Sets, with leaving out, taking out, adding, "Smart", combining and saved sets (28 Dec 2026).
- [x] (28 Dec 2026) After panels: **pages of plugins** ("Chat name > Forge > Saved sets", asked for through the same chat on 28 Dec 2026). `pages` in plugin.json, `page` and `press_page`, the element `rows`, `go` in `Pressed`, routes for a chat and a workspace with their `RULES`, and a place for the state of a page, which is a migration. "Saved sets" of Forge is the first one.

### 8zn. Press and hold on a phone (asked for on 28 Dec 2026, **after 8zj**, before 8zk)
What a right click opens cannot be reached on a phone yet.
- [x] (28 Dec 2026, `web/src/hold.ts`) Press and hold opens the same menu, everywhere there is one: chats and folders in the sidebar, messages, code, tables, pictures, suggestions, the tabs of sets in a Forge card. In one place, `ContextMenu.tsx`, not in each component. iPhones send no `contextmenu` event at all, Android does.
- [x] Scrolling, marking text ("Mark this text" in the menu, as holding opens that now) and dragging still work. The press does not also count as a click, and the menu stays open when the finger is lifted.
- [x] The menu fits a finger: larger lines, and never under the finger or outside the screen.
- [x] What says "Right-click for more" says "Hold for more" there.
- [ ] Tried on a real iPhone and a real Android phone. The tests only have a Chromium with touch. Links, pictures and text fields keep the menu of the phone.

### 8zo. What is left over and what uses what, for administrators (asked for on 28 Dec 2026, later)
The Library has it since 28 Dec 2026: "Clean up unused files", "Clean up removed files", "Used in" at each file, and the files of a chat when it is deleted (`server/usage.py`, `web/src/Files.tsx`). The admin part should have it too.
- [ ] For the whole installation, by user: how much is unused, and how much is on the disk without anyone knowing it. The numbers can be next to the sizes that are there.
- [ ] The same windows and the same code. What is in the files of others stays hidden from an administrator, as everywhere: names, numbers and sizes at most. To decide with the user: whether an administrator can delete unused files of others, or only ask them to.
- [ ] Removing a folder of chats with the chats in it could ask about their files as deleting one chat does.

### 8zp. Pictures as JPG instead of PNG, on the server (asked for on 28 Dec 2026)
"So that our images are not massive": a picture from Forge is 2 to 3.5 MB as PNG.
- [x] (28 Dec 2026) **Off unless it is switched on in the settings** (the user, later on 28 Dec 2026: "have it disabled in settings and allow me to click it per image"). While it is off, nothing is compressed by itself.
- [x] (28 Dec 2026) **"Compress" at each picture**, in its menu and in the viewer, also while the setting is off. It is done at once, without the wait of a day, and says how much smaller the picture became. One that is compressed says so.
- [x] (28 Dec 2026) When it is switched on: a new picture stays as it was made for about a day, so that the user sees it uncompressed. After that it is compressed in the background, while no reply runs and nobody did anything for two minutes. Whether a page shows it is not checked: its address stays, and the PNG goes 10 seconds later. How long it waits is a setting.
- [ ] A good trade between quality and size. 92 is the default, from measuring five qualities on **drawn** pictures (NOTES.md). Still to be compared on real ones, side by side, by the user.
- [x] (28 Dec 2026) **The PNG info stays**: what Forge and others write in the file (prompt, seed, model) goes into the JPG, as Forge does it itself (EXIF `UserComment`), so that `picture_info.py` and other programs can read it from a downloaded file. Test: read it before and after, and it is the same. Text hidden in the pixels (`stealth_pnginfo`) does not survive JPG, so it has to be read first and written into the EXIF too.
- [x] (28 Dec 2026) Not where it would do harm: a picture with transparency, small ones and drawings that are smaller as PNG.
- [ ] Whether an edit or a hires pass from a compressed picture looks different on the real Forge. Until that is known, they get the JPG.
- [x] (28 Dec 2026) Those that are there already: a button that does them all, with the space it saves.
- [x] (28 Dec 2026) **What points to the PNG must still work** (the user: "we need to figure out how to handle mapping"). To find out by testing, before anything is compressed. The name of a file is the hash of its content with its ending, `/api/media/<hash>.png`, and it stands in messages, their undo and extras, the queue, versions in the Library, `picture_info`, shared links, open pages, and texts that the model or the user wrote.
  - To try first: the address stays as it is for good, and only the server knows that a JPG is behind it now, with the type of the real file in the answer. Then no message is rewritten. Against it: rewriting every place, which misses copies, exports and open pages.
  - One place has to answer "which file is behind this name" (`media.find`), and everything goes through it: showing, what the model is sent, Forge (edit, hires, "Finish this one"), export, copies, PDF, encrypted links, downloads. A downloaded file is called `.jpg`.
  - What tidies up has to know both names, or it deletes the JPG as unused: `media.names_in_use`, `media.remove`, `usage.strays`, `usage.missing`, the sizes for administrators.
  - The same PNG brought again finds the one that is there. The browser keeps pictures for a year (`immutable`), which is fine while the address stays.
  - Stopping halfway loses nothing: write the JPG, note it, and only then delete the PNG.
  - Tests: one picture used in a message, an edit, the Library, a shared link and an export, each opened before and after. Then the same on a copy of a database with many pictures.

### 8zk. Attachments and compaction: large files part by part (asked for on 27 Dec 2026, **the next investigation after 8zj**)
What happened: the user pasted a JSONL file of 390,495 characters and asked to read all of it and work out the running total. The message said: attached as "Pasted text.txt" with id d90c4242ee16, "Read the necessary parts using search_items and view_item with that id, or with read_attachment."
The model answered that it has no `read_attachment`, only `library__view_item`, and had to guess whether the id works there.

**Found in the code** (28 Dec 2026):
- `prompt._user_part` names all three tools by their short names, always. `Agent.prepare` already knows which one the chat has (`offered`), but does not say it there. The model has `library__view_item`, or `chat_files__read_attachment`, never both.
- The list after a compaction (`compaction._listed`) is written by the app, but ends after 40 files, and names the tools without their front part too. Texts and pictures count together, so many pictures push out the texts.
- Notes only ever stand for whole turns (`context.turn_starts`). **Nothing makes room inside one reply**: when the results of its own tool calls fill the context, only older messages go, and then the request is too large. So a file larger than the context cannot be read to its end in one reply.

**Plan**: first the names and the list. Then notes inside a reply: when what this reply has read no longer fits, the model writes down how far it is, what comes next and what is carried along, and goes on from there. The app adds the last calls itself, so that the place in the file does not depend on the model. The user sees all steps as before, with a line where it was shortened.
- [x] (28 Dec 2026) The likely cause: `prompt.py` always names `search_items`, `view_item` and `read_attachment`, whichever of them the model has in that chat, and without the front part of their names. It may only name tools that are there, by their full names. Confirm with that chat.
- [x] (28 Dec 2026) The model is told which attachments it can use: name, id, kind, size, and the tool that reads each.
- [x] (28 Dec 2026) That list goes through a compaction unchanged. The app writes it, not the model, so no file is lost or renamed.
- [x] (28 Dec 2026) Reading in pieces: each says which part it is, of how many, and how to get the next.
- [x] (28 Dec 2026) A file larger than the context: read some, write out that part of the answer, compact, and go on. What was read last, what was written already and what is carried along (such as a running total) has to survive the compaction.
- [ ] With the fake model a JSONL of 120,000 characters gets the right sum in a context of 8,192 (`tests/test_long_files.py`). **Not tried with a real model yet.** Try it with that kind of file: a JSONL of 400,000 characters with a sum that is known, on a small context. For sums, a tool that calculates is safer than the model.

### 8u. Tools in the command center, tidied up (asked for on 27 Dec 2026, can be done at any time)
The list behind `/tools` (`!` in the command palette, `web/src/Palette.tsx`) is all over the place. Each server stands there twice ("… in this chat" and "…, all chats"), then every one of its tools, all in one flat group called "Tools".
- [ ] One group for each server, with its name as the heading and how many of its tools are on. Servers that are used in this chat come first, the ones that are switched off last.
- [ ] One line for a server, with "this chat" and "all chats" as two states of it and not as two commands. The same for a tool, so it is clear what a press changes.
- [ ] Tools stay folded under their server until it is opened or the search finds one. Readable names, with the technical one small beside it.
- [ ] The right state at each: on, asks first, never, or off because its server is. A server that failed says so.

### 8o. More opening cards on the home page (asked for on 26 Dec 2026, low priority)

Today there are always the same few, such as "Look through my pictures" and "Draw a chart".

- [ ] 30 to 40 of them, written by Claude and kept in a file of their own: a title, one line, an icon, the message they send, and what they need.
- [ ] Each time the home page opens it shows a different few, of different kinds, and not those of the last time. They stay as they are until the page is left. "Others" shows the next ones.
- [ ] Some that fit the time of day, the weekday or the season, such as planning the day in the morning. Mixed in with the rest, one at most.
- [ ] A card only shows when what it needs is there: a tool, a mount, a plugin such as Forge, a model that sees, a Knowledge Base.
- [ ] Some for things that are planned, each marked with what it waits for, so it shows up by itself once that is built: memories (8c), web tools (8f), tasks (8m), the JavaScript tool (9).
- [ ] A press puts the message into the box or sends it, as today.

### 8zl. "Based on your recent work" on the home page (asked for on 27 Dec 2026, goes well with 8o)
Four suggestions of what to do next, made from the user's recent chats while nothing else is going on. The four cards at the top stay as they are.

- [ ] Shown as a list that looks like "Pick up where you left off" (`Welcome.tsx`, `.recent`): an icon and one line each, under the heading "Based on your recent work". A press does what a press on a card does: it starts a chat with that message.
- [ ] Written when nothing has happened for 5 minutes, together with the summaries of the Library: the same waiting time (`library_idle`), the same rules (only a model that is loaded, never while another program uses it), and it stops at once when the user starts something, and goes on later.
- [ ] Made from the titles, the summaries and the last messages of the newest chats, so it stays short to read. Only written again when there is something new in them.
- [ ] Each says a concrete next step ("Add the prices to the laptop table"), not only the title of a chat again. The message behind it holds enough to start without the old chat, or the suggestion goes on in that chat: decide when building.
- [ ] For each user and workspace by itself. Nothing from temporary chats, nor from a locked workspace.
- [ ] One can be put away, and "Others" asks for new ones now. A switch in the settings, and a line in Tasks like the other work in the background.
- [ ] Until there are some, the part is not there: no empty box and no placeholder.

### 8zm. CalHarness in the terminal (asked for on 27 Dec 2026)
"An intuitive CLI version of this harness that does its best to retain all the features possible. As much 1:1 feature parity as possible."

Worked on in `.claude/worktrees/tui`, branch `tui`. What is there, the choices and every feature of the page with its place in the terminal: TUI.md. Steps 1 to 3, "Talk", "Work" and "Around it", are built, and pictures, the Library, generated images, cards of plugins and visual replies. Everything there works by keyboard alone and also by mouse.
- [ ] Left of step 3: own texts of plugins and servers.
- [ ] Compressing a picture from the terminal (`POST /api/media/{name}/compress`): in the menu of a picture and of the Library, and its size there. Saving one gives it the right ending already.
- [ ] Step 4, "To see": monitor, admin center.
- [ ] A waiting message that goes with a picture still being made shows how far that is, as on the page (`MadePreview`). In the chat, on its card and in "Generated images" it does already.
- [ ] **Live HTML and SVG (`html-live`) in the terminal, beside the visual replies** (asked for on 28 Dec 2026). To be looked into first, by trying each with the same few blocks:
  1. `ultralight-py` (the user's idea): draws the page into a buffer of dots, which is shown as our pictures are. Keys and the mouse are passed on to it.
  2. `chawan` (the user's wish to test): a browser for the terminal.
  3. The browser that is on the computer already (Edge, Chrome), without a window, over its own protocol: it sends pictures of the page and takes keys and clicks. Nothing to install and it draws what the page draws, but it takes more memory while it runs.
  - For each: Windows and Linux, Python 3.11 and later, its licence, its size, memory and time to start, how many pictures a second reach the terminal by Sixel, kitty's way and blocks, scripts, sound, writing in fields.
  - **It can be turned off in the options, and is on from the start**, as it costs something.
  - **When no HTML runs, the engine is closed** and its memory is given back, not only paused. It starts with the first block that is looked at, and ends when none is on the screen any more.
  - As safe as on the page: the block gets no network, no files, no cookies and nothing of the session, and runs in a process of its own.
  - By keyboard: going in as into a visual reply (`Ctrl+X Tab`), and a key that always comes back out. Without an engine, or where pictures cannot be shown, it stays the code with a way to the browser.
- [ ] Drafts of the page in every workspace, not only in those with a password (`guard` in `Composer.tsx`), so that they are the same in both.
- [ ] Visual replies: `ImagePrompt` and `ImageEdit` of Forge inside a block, which are only named so far (TUI-OPENUI.md, "Not there").
- [ ] A test that compares the commands of the page with those of the terminal, so that a new one is not forgotten here.
- [ ] Tries by hand: pictures in kitty or Ghostty, SSH, a real model.
- [ ] Much later: the same terminal app in a tab of the browser, see the end of TUI.md.

### 8zt. A restart reloads the .env file (asked for on 28 Dec 2026)
- [ ] Ctrl+R in the window and "Restart CalHarness" in the settings go by the `.env` file as it is then. The server is a new program each time and reads the file itself, so this should work already: make sure with a test that changes the file in between.
- [ ] What the `.bat` sets stays as it was when the window was opened, and counts more than the file. The start says so for each setting; say it at a restart too when the file has another value.
- [ ] With another port the open page has to find the new address, or say where it is.

### 8zs. Live status in the window of the server (asked for on 28 Dec 2026)
Three or four lines at the bottom of the window that CalHarness runs in, which change in place:
```
Users logged in: 2
Active chats:       2 (5 queued)
Active image gens:  1 (4 queued)
Running tasks:      0 (91 queued)
```
- [ ] Users count when they were active in the past minute, so that it is accurate, each once however many browsers they have. The time a session was last used is written down too seldom for that, so it needs one in memory.
- [ ] The numbers come from what the monitor and Tasks know already. No names and no titles, as the window can be in a screenshot.
- [ ] What the server prints and logs goes on scrolling above them. Ctrl+R, Ctrl+C and the text of the start stay as they are, and also a narrow window works.
- [ ] **Never in a log** (the user, 28 Dec 2026): the live lines are only drawn in a real terminal. Output into a file, a pipe or a service gets only what is important: the text of the start, warnings and errors. No numbers from time to time either, and no signs that move the cursor. A setting in `.env` turns the lines off in a terminal too.
- [ ] Drawn at most once a second and only when something changed. `starter.py` owns the window and must stay without the rest of CalHarness, so the server draws.

### 8x. A plan the user can change, and goals (asked for on 27 Dec 2026, the next thing after Strata)
Today the model alone writes the plan (`server/plan.py`), the user only sees it (`PlanBar.tsx`), and work ends with the turn.

**How others do it** (looked up on 27 Dec 2026):

| Program | Plan | Goal | Who says it is reached |
|---|---|---|---|
| OpenCode | A list of its own for the model | None built in; plugins add `/goal` | `opencode-goal`: the model itself, with a tool. `@beremaran/opencode-goal`: a second model in a session of its own |
| Codex | | `/goal`, with `pause`, `edit`, `resume`, `clear`. One for each chat | The model, which has to show the evidence |
| Claude Code | | `/goal`. One for each session, up to 4,000 characters | A small second model after every turn: not yet, reached, or impossible, with a reason that the next turn gets |
| Qwen Code | | `/goal`, with the same commands and limits for turns and time | **Both**: the model proposes "done" or "blocked", and only then a separate check reads the last part of the work and accepts it or not |
| Cline | A Markdown file that the user could edit. Given up since, as not worth its upkeep | | |

**The plan**
- [x] In the plan above the message box: change the text of a step, add, remove, tick off or back, move, and throw the whole plan away. `/plan` starts one by hand.
- [x] The model hears of it with the next message or tool result, and its own next change starts from the user's plan.
- [x] Each branch keeps its own. Whoever may write in the chat may change it.
- [ ] Drag a step into another order. Today there are arrows and Alt+↑ and Alt+↓.
- [ ] Two changes that cross: the page only says that the model has changed the plan since. It could put both together.

**Goals**
- [x] `/goal`, "Make this the goal" at a message, one for each chat; pause, go on, change, clear. A bar above the message box with turns, time and what the check said.
- [x] The next turn starts by itself. The queue of the user goes first, stopping a reply pauses it, and after a restart it is paused.
- [x] The model reports "done" or "blocked", and a question of its own checks that. In the settings: the model alone, checked (default), or after every turn, and which model checks.
- [x] Limits: 25 turns and 120 minutes, without the time it waits for the user, then one last turn that sums up. It also stops after three turns that did nothing or ended in the same error.
- [x] The bell says when a goal is reached, blocked or at its limit. Tried with Qwen on Strata: six cases of the check, among them a claim that is not true and an instruction to the check in a result.
- [ ] A limit for power, and power in the bar. Today it is turns and time.
- [ ] A goal in "Tasks" (8m), with pause there. Today its replies are listed, but not the goal.
- [ ] A notification of the browser and a sound when a goal is over, as when a tool asks.
- [ ] A plan that is all ticked off could propose "done".
- [ ] Goals for agents, and one that starts at a time (8j).
- [ ] A long try with real work: tools that ask, a full context with compaction, and pictures that are waited for.

Sources: [Claude Code](https://code.claude.com/docs/en/goal), [Codex](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex), [Qwen Code](https://qwenlm.github.io/qwen-code-docs/en/users/features/goals/),
[opencode-goal](https://github.com/mirsella/opencode-goal), [@beremaran/opencode-goal](https://socket.dev/npm/package/@beremaran/opencode-goal), [Cline](https://docs.cline.bot/resources/deprecations).

### 8zb. HTTPS in the LAN with a certificate of its own (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md. Left:
- [ ] Trusting the certificate on a real phone and in Windows, and a start with certificate files of one's own (`CALHARNESS_HTTPS_CERT`).
- Cloudflare: with a tunnel, Cloudflare always reads the traffic at its edge, whatever certificate CalHarness has. Passing TLS through needs Spectrum on an Enterprise plan, or a program at the visitor's (`cloudflared access tcp`, a VPN). An encrypted shared chat is not readable there.

### 8zc. The model can choose the size and quality of a picture (built on 27 Dec 2026)
- [x] Tried on the real Forge (28 Dec 2026): Klein made a tall picture (960 × 1680) into 1344 × 768 in 6 s. It filled the sides and kept the car.
How it works is in ARCHITECTURE.md. Left:
- [ ] For edits the picture decides the shape. The same word there makes the result another shape only where the kind of model can do that.

### 8zd. `/fork-with-edits`: something changed all through a chat (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md. Left:
- [ ] A range of messages, and patterns in find and replace.
- [ ] In the list of the tasks (8m), and a notification when there is something to look at.
- [ ] Notes of a compaction are rewritten like any text. When most of what they stand for was changed, writing them anew would be better.
- [ ] A try with a real chat that is longer than the context.

### 8ze. Own texts for plugins and MCP servers (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md. Left:
- [ ] Another text for one workspace or chat.
- [ ] The own texts in the file of "Export these settings" of a plugin.

### 8zf. The prompt of a picture (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md. Left:
- [ ] "Use as prompt" below what was found, which puts a `forgeui` block with it into the chat.
- [ ] "Read" in the Forge presets still has a reader of its own (`read` in `plugins/forge/plugin.py`), which only knows Forge.
- [ ] Sharing a picture as a file gives its prompt away with it: say so when there is one, and offer to leave it out.
- [ ] A small mark in the list of the Library, and a graph of ComfyUI without its `prompt` part (only `workflow`), which `sd-parse` does not read.
- [ ] Tries with real files of many programs. So far they were made for the tests, in the form the programs write.

### 8zg. Encrypted shared chats: pictures too, and opened in the browser (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md. Left:
- [ ] How long the password takes on a real phone. In a browser on this computer it is under a second or two.
- [ ] Pictures far from the window are not let go again, which a chat with hundreds of them could feel on a phone.

### 9. A tool that runs JavaScript in a sandbox (asked for on 26 Dec 2026, the next large tool feature)
The whole request is in [JAVASCRIPT-TOOL.md](JAVASCRIPT-TOOL.md). In short: `run_javascript` for sums, statistics, JSON, text and algorithms. QuickJS-NG in
WebAssembly, run by Wasmtime from Python in a worker process that CalHarness starts and stops itself. No browser, Node or Docker, and it works
while no page is open.
- [ ] Look at what QuickJS-RS and wasmtime-py offer today on Windows, and at the prototype (`quickjs-wasmtime-feasibility.zip`, not in this repo yet: ask the user for it).
- [ ] The engine: fuel, epoch deadline with a real ticker, memory limits of its own, a fresh store for each call, the module compiled once. Pinned versions; a patch, if one is needed, kept in the repo and checked before it is applied.
- [ ] The worker: started when first needed, almost no environment, a bounded protocol of plain data, deadlines, cancelling, restarted after a crash. What the system really enforces on Windows and on Linux is found out and said openly.
- [ ] The tool: allowed without asking (like other tools that change nothing), except where the user chose otherwise, and off when the sandbox cannot start. Never another way to run the code.
- [ ] Output with one budget for prints, result and errors; BigInt, NaN and circular values without silent loss; errors the model can use.
- [ ] Runs and calls per turn limited, so that trying again is no way around the limits.
- [ ] The page: code, output, result, time and fuel in the tool card; the settings with fixed upper bounds.
- [ ] Code blocks (asked for on 26 Dec 2026): a small run button on `js` and `javascript` blocks and on `CodeBlock("javascript", …)`. It runs the code in the same sandbox and shows prints, result and errors below the block, with the time and a stop button. The user starts it, so nothing is asked.
- [ ] A button at that output that puts it into the message box as text, so the user can send it to the model, next to a plain copy button.
- [ ] Tests of section 16 of the request (function, isolation, limits, queue without a page), benchmarks, and a document on how it works, its limits and what risk is left.

### 10. Other programs than LM Studio
- [x] One class per program, which says what it can do. LM Studio, Strata, and any other server with the OpenAI API are recognised by themselves (27 Dec 2026). See ARCHITECTURE.md.
- [x] Strata: context length, pictures, loading and unloading, speeds and reuse in the monitor, and its name in the texts.
- [ ] Strata: how far the prompt was read when it runs several requests at once, and whether a model can answer without thinking. Both are read here and are patched in the user's Strata (branch `codex/crc-v0.2.44`, 27 Dec 2026), but not installed yet. Then try both on the real model with a long prompt.
- [ ] Loading and unloading in the real app of Strata was not tried, only with a stand-in, as its model was in use.
- [ ] A context length to type in where a server does not tell one, because compaction and the meter depend on it.

## Features of an agent harness

What programs of this kind usually have, and how far this one is. **Bold** is what I would build first, because the parts it needs are there. My order, not asked for.

| Feature | Here |
|---|---|
| Tools for files, search and commands, with a difference shown first | There |
| MCP servers, approvals per tool, per chat and per mount, auto-approve | There |
| Chats sorted in folders, with access and a system prompt that folders hand down | There |
| Plan of steps, questions to the user, sub-agents, chats that reach each other | There |
| Compaction, pins, message queue, branches, "What the model sees" | There |
| Skills | Partly: a Knowledge Base takes SKILL.md files. No scripts, and none that come with a project |
| **Patch tool and a guard against stale writes** | Built, see ARCHITECTURE.md "Changing files" |
| **Undo of file changes** | Built, off by default. Only for the app's own file tools: what a command changes is not covered |
| **Project instructions** (`AGENTS.md` or `CLAUDE.md` of the mount) | Built. Only at the top of a mount |
| **Plan first**: a mode in which nothing can be changed until the user accepts a plan | Missing. The flags of a chat can already be set to read only by hand |
| **Commands in the background**: start, look at the output, stop | Missing. A command holds the turn until it ends or its time is up |
| Sandbox for commands | Missing. A command can do what the user can. On Windows: a restricted account, a container or WSL. This also decides how far auto-approve can go |
| JavaScript in a sandbox | Section 9 |
| Web search and fetching pages | Planned (8f). Now only through an MCP server. Of its own it needs a guard against addresses in the home network |
| Memory across chats | Planned (8c). Partly: the Library and the Knowledge Base, when the user or model writes there. Nothing is kept by itself |
| Git: changes of a chat, commit, worktree for each agent | Only through commands |
| Agents side by side, each with a model of its own | One after another. One graphics card answers one at a time |
| Hooks: a program of the user before or after a tool call | Missing. The plugin interface is the place for it |
| Scheduled tasks and goals that go on by themselves | Missing. Goals: 8x. Both need limits first: turns, time and electricity |
| Limits for a task: steps, time, cost | Partly: steps and time per tool, the cost of electricity is shown |
| Errors of linters and language servers after an edit | Missing |
| Trying again and measuring: a set of recorded tasks and tool calls, to compare models, prompts and the judge of auto-approve | Missing. A few hundred judged calls would show how good auto-approve is |
| A log of what tools did, across chats | Partly: in each chat and the monitor |
| Use from other devices | With `CALHARNESS_HOST` in the network, or a tunnel of one's own. Everyone signs in. HTTPS in the network is still open (7D) |

## Not tried yet
- [ ] `test_a_link_for_the_whole_internet` failed at its end in the terminal chat's worktree (28 Dec 2026): the browser reported a 404 for the made-up trycloudflare address, as if a request got past `page.route`. Not seen in the runs here. No test may reach the internet, so close every way out in the `page` fixture, for example with a proxy for all other hosts that refuses.

Work that is finished but was only tested against stand-ins:
- **The user tests the Forge plugin by hand and asked that its automatic tests are not run (26 Dec 2026).** They were last run before the Forge folder
  setting and the plugin monitor were added.
- A real Forge: `forgeui.*` blocks, "Generate and review", the sliders for steps and CFG.
- Commands of the Forge plugin in the command palette, and the cost of electricity against a real meter.
- Automatic compaction at 80% on the real model. Only the "Compact" button was tried there.
- The message queue, long pastes and the minimum length for summaries on the real model.
- A real phone (only a small window), more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.
- The Library and the plan were tried on the real model once each (26 Dec 2026), without images and without a long text.
- Summaries of the Library's files on the real model: how good they are, whether it goes on well after a stop, and how soon LM Studio stops. The text for a Knowledge Base too.
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.

## Stretch goals (not soon)

### 8zr. Encrypted workspaces (asked for on 28 Dec 2026, a stretch goal)
"Enable encryption" for a workspace, as encrypted shared chats have it (8zg, `server/seal.py`): its data lies encrypted in the database and on the disk, and the browser decrypts it with the password. It costs a lot of speed and work, so first find out whether it is worth it. A very complex refactor, so only later.
- [ ] **All of it is encrypted, not only the messages:** every chat of the workspace in the database, its pictures and other media, and its Library with the files, versions and index. Also what is made from them: thumbnails, summaries, memories, drafts, picture info and undo.
- [ ] **What it can protect from, to decide first.** The server puts together what the model reads, runs the tools and writes the reply, so it has to see the plain text while a chat is worked in. Two ways:
  - Encrypted where it lies, and the server has the key in memory only while the workspace is open. Protects a copied database, backups and a stolen disk. Nearly everything keeps working.
  - Only the browser has the key. The server sees a text only for the one request that needs it, or never. Much would have to move into the page.
- [ ] What needs the plain text without a browser: search, titles, summaries, recaps, compaction, memories, the Library and its index, tasks, sub-agents, the queue, plugins and pictures from Forge. For each: works while it is open, moves into the page, or is off there.
- [ ] What stays readable: sizes, times, how many chats there are, file names. And what the model server, Forge, logs and backups keep outside of it.
- [ ] A lost password means lost data. A recovery key to write down, and changing the password without encrypting everything again (the password only locks the key).
- [ ] Switching it on and off for a workspace that is already full, also when that is cut off half way, and what old backups still have.
- [ ] Sharing such a workspace with other users, each with a key of their own.
- [ ] Measure it on a large made-up workspace: opening, search, and pictures.

## An audit of the settings and the code, and cleaning up (asked for on 28 Dec 2026)
So that people can read and maintain it, not only an LLM. After the features above and **before** the audit of who can see what, which then reads the tidy code. Section 8zy (settings as JSON) needs the list of settings from the first part, so that part can come earlier.
**The settings**
- [ ] One list of all settings with name, type, default, section, who may change it and whether a chat, a workspace or a user can have its own. Today that is spread over `config.py`, `app.py`, `users.py`, `sections.ts` and `SettingsViews.tsx`.
- [ ] For each: is it used, is its name and its text clear, is the default right, does it stand where one looks for it, are two of them the same? Taking one out or renaming it is put to the user first, and what is saved must keep working.
**The code**
- [ ] A look at all of it first, with a list of what is found, by weight. The user sees that before anything large is changed.
- [x] Formatters, linters and a finder for duplicates run with one command (28 Dec 2026, see "Code style" in WORKING.md).
- [ ] **What is there twice**: about 33 places, 0.36 % (`run.py --copies`). The largest: `ModelPicker.tsx` and `NamePicker.tsx`, `forge/ui.js` 1918 and 2383, `forge/plugin.py` 2386 and 2793, `Sharing.tsx` 673 and 700, `Notes.tsx`. Bring them together where they mean the same thing.
- [ ] `react/exhaustive-deps` is off: 65 effects of the page leave something out of their list. Some mean it, some could show old values. Look at each, then turn it on.
- [ ] Types for Python (a type checker), and `any` in the four files that deal with OpenUI and plugins.
- [ ] Long conditions, nested `? :` and whole components in one expression are laid out over many lines now, but still have to be taken apart by hand.
- [ ] `styles.css` and `ui.css` are not formatted yet: one rule is one line there. One rule over several lines would make about 9,000 lines of it.
- [ ] Large files by topic: `App.tsx` (4,400 lines, nearly all state of the page), `plugins/forge/plugin.py` (4,900), `plugins/forge/ui.js` (4,000), `server/app.py` (3,100, all routes), `styles.css` (2,600), `server/agent.py` (1,300).
- [ ] Names that say what a thing is. No single letters beyond a line or two, and the same word for the same thing in server, page and docs.
- [ ] What is there twice, what nothing uses, packages that are old or have known holes.
- [ ] A short way in for developers: how it is built, where things are, how to run and test it. `docs/WORKING.md` is written for whoever builds with an LLM.
**How**
- [ ] In small steps that change nothing one can see, each with the whole suite, never mixed with a feature. Released migrations stay as they are. The worktree `tui` is merged or told first, or it has to take in every moved file.

## Last of all: an audit of who can see what (asked for on 27 Dec 2026)
Important, but only after everything else, when the routes no longer change. Every route has a rule in `users.py` today. The audit checks that the rules are right and that nothing leaks around them.
**What it is measured by** (the user, 27 Dec 2026): no request is trusted for where it comes from or what it says about itself, also not one from this computer. Every one needs the cookie of a session that belongs to a user who can sign in. CalHarness must be as safe
at `127.0.0.1` as behind a public reverse proxy.
- [ ] **What is open without a session** is as short as it can be, and nothing in it tells more than it has to: the files of the page, `GET /api/me`, signing in, the first account, the ticket, coming back to a session that waits, and shared links. `test_what_is_open_without_signing_in` holds the list.
- [ ] **Nothing looks at the address or at headers to let somebody in**: `client`, `Host`, `X-Forwarded-For`, `Forwarded`, `Cf-…`. Search the server, the plugins and the MCP servers of our own for it.
- [ ] **The first account**: only with the code of the window, only while there is none, slow to guess, and not in the log, a page or an answer.
- [ ] **The ticket of the start** (`CALHARNESS_AUTO_LOGIN`): once, 30 seconds, only its hash is kept, gone from the address and the history of the browser, not in a log. Who else on this computer could read the address while the browser starts.
- [ ] **Sessions**: `HttpOnly`, `SameSite=Strict`, `Secure` over HTTPS. They end when signed out, switched off, removed or given a new password, also in open pages and running events. Whether 90 days is too long.
- [ ] **Behind a reverse proxy or tunnel, and in the network** (`CALHARNESS_HOST`): Origin and Host, other names that lead here (DNS rebinding), a page in a foreign frame, caches in between that keep what belongs to a user, and guessing passwords from many addresses at once. Slowing down by user also lets a stranger lock one out: is that right on the internet?
- [ ] **The public listener** (the Cloudflare address, on a random free port): it answers only for links that are open to the internet, and for each only with what that link names. A picture that is in a link with a password is not to be had without it, also not through another link, the ordinary port, a cache
      or a name that was guessed. Access by password ends after a day, and at once when the link goes. No list of who got in stays behind.
- [ ] **Passwords are bcrypt wherever one is kept** (asked for on 27 Dec 2026), checked on the server: accounts, workspaces and shared links. Go through every place that takes a password and every column that keeps one, and add a test that sets each kind and then looks in the
      database file, its journal, the logs and the exports: a bcrypt hash is there, the password itself nowhere. Old scrypt hashes still count until that password is given again: count them, and decide when they stop counting. Passwords beyond the 72 bytes that bcrypt reads have to stay refused, not cut off.
      Keys that have to be read again (the token of LM Studio, those in `mcp.json`) cannot be hashed: list them, and how each is kept.
- [ ] HTTPS in the network, or a clear refusal without it (7D).
- [ ] A list of every address there is: the API, events, media, pages of plugins, shared links, and the listener of `public.py`. For each: who may, what it gives back, and a test as a visitor, a user, a user with less than that, and an administrator.
- [ ] What only administrators may know is **left out of the answer**, not only hidden on the page: LM Studio's address and token, the address of Forge and of other plugins (unless it is set per user), tool servers and their variables, paths of this computer, the monitor.
      A user sees that something works or not, without its address. Together with 8t, which says what belongs to whom.
- [ ] The ways around: messages of errors, the log, exports and copies, "What the model sees", tool results, search, tags (`#lib:`, `#kb:`, `#chat:`), what the model can be talked into telling, counting ids, and how long an answer takes.
- [ ] Chats, Libraries, folders, sub-agents, tasks and alerts of others: nothing that was not shared, also not a title or that it exists. The same after a share was taken back, in open pages and running events, and while looking as somebody else.
- [ ] A test that fails when a new route has no rule and no entry in that list.
