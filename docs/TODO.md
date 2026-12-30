# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next
Looked through against the code on 28 Dec 2026.

**Handed over on 28 Dec 2026.** Web search, the title of the server, submenus in the command palette, the prompt of an imported picture, recommended sizes for Forge presets, ticking a picture for the model while it is made, and deleting one during a reply are finished and in `main`. Nothing is half built. Go on with number 2. The rules are in [AGENTS.md](../AGENTS.md) and [WORKING.md](WORKING.md).

The user chose this order on 28 Dec 2026, by what makes chatting better:

1. **8f** web search and opening pages: **built**. What is left is there, first of all a try with the real model.
2. **Two small wishes of 28 Dec 2026, next after the web**: a custom option in the mixer of prompts (8zi), and deleting a compaction (8i).
3. **8c** memories: built for all levels on 30 Dec 2026. What is left is there.
4. **8i** longer chats: better compaction, measured on made-up chats with the real model.
5. **Commands in the background**, and **plan first** (both in "Features of an agent harness"). The first belongs to **8zzd**, agents in the background.

After that, in this order:

6. **8zo** the Library tools for administrators.
7. **The audit of settings and code** (below): first a list by weight for the user. Its first part, one list of all settings, is also what 8zy needs.
8. **8zy** settings as JSON, **8zw** the workspace window with a sidebar.
9. **8zu** "Redescribe" for several files (its menu for several chosen comes first, 8zx uses it), **8zv** key bindings, **8zt** `.env` at a restart, **8zs** live status in the window of the server.
10. **8zl** and **8o** for the home page, **8u** tools in the command center.
11. The small rest of 8zi and 8zj, then what is most useful of the others.
12. Last of all, the audit of who can see what. **8zr** (encrypted workspaces) is a stretch goal.
13. Low priority, before other people get accounts: **8zza**. Late in development: **8zzb** roles and permissions.

**8zm**, the terminal, is worked on by itself: see TUI.md.

Kept for later by the user: a small `#` on everything attached, with `#attachment:` (8k), read-only looks for the blocks of plugins (8q), notifications from administrators (7).

**Built, and waiting for a try by the user or with a real program:**
- Press and hold (8zn) and the gallery (8zx) on a real iPhone and Android phone.
- Compressed pictures (8zp) on real pictures, and an edit or hires pass that starts from one.
- A JSONL of 400,000 characters on a real model (8zk).
- Recommendations of auto-approve, and its judging after reading the web and for pictures, on the real model.
- "Smart" and the mixer on the real model and Forge (8zi), a real chat longer than the context in `/fork-with-edits` (8zd, 8zj).

### Temporary chats (asked for on 29 Dec 2026)
- [ ] **Easier to find.** The user found no way to begin one and typed `/temporary`. There is a ghost at the top of a new chat, beside its title, which is easy to miss. A clear switch in or at the message box of a new chat, with an icon like the one of a private window (ChatGPT has it at the top right of the box), and it is plain to see while it is on.
- [ ] **They end by themselves after 12 hours at most.** A setting changes that. Today they stay until they are deleted or CalHarness closes. Decide whether it counts from the start or from the last message, and say in the chat how long it has left. Not in the middle of a reply.
- [ ] **At the top of the list of chats, above the mounts.** Today they are below them. The same in the terminal.
- [ ] **"All" in the gallery**: the pictures of the temporary chat together with those of the workspace and the Library. Today "Chat" shows the former and "Workspace" and "Library" the latter, never both.
- [ ] **After a crash** the pictures of a temporary chat can stay in `data/media` without a chat. Check that the next start or the clean-up takes them, and add a test with a picture that a plugin made. Deleting one was looked up on 29 Dec 2026 and works: the chat is only in memory, and its attachments and pictures go from the disk too, unless another chat uses them (`test_a_temporary_chat_leaves_nothing`).
- [ ] **Forge does not keep the pictures of a temporary chat**: a checkbox "Temporary" on the card of a prompt, shown in temporary chats and off at first. With it, Forge is not asked to save them (today `save_images` is always on). A switch in the settings of Forge makes it ticked from the start. What is ticked is kept with the card (`useSaved`), like the size and the preset.
      A card nobody touched follows the setting, also when that changes later. Ticking or unticking decides for that card, and so does pressing Generate: an old card must not begin to save in Forge unseen.
      When the card differs from the setting, it says so in a small quiet line beside the box, such as "Differs from your setting (off)", with "Use the setting" to go back to it. Nothing is there while they are the same. The box looks like the others of the app (`Switch` and the checkboxes in DESIGN.md), wide and on a phone, light and dark, and works in the terminal too.
      A card nobody touched follows the setting, also when that changes later. Ticking or unticking decides for that card, and so does pressing Generate: an old card must not begin to save in Forge unseen.
      When the card differs from the setting, it says so in a small quiet line beside the box, such as "Differs from your setting (off)", with "Use the setting" to go back to it. Nothing is there while they are the same. The box looks like the others of the app (`Switch` and the checkboxes in DESIGN.md), wide and on a phone, light and dark, and works in the terminal too. Check that the picture still arrives, for hires and edits too. What Forge has in its output folder is otherwise its own business: CalHarness does not look or delete there.

### The Library over the whole page, like a file explorer (asked for on 29 Dec 2026)
What it is for: clearing it out should feel natural. Sorting by date is built, in the panel only.
- [ ] A button in the panel opens it over the whole page, at the same folder, and back. It has an address of its own, like the gallery (`#/pictures`).
- [ ] As in a file explorer: the tree of folders at the left, the files at the right as a list with columns (name, type, size, date, used in) or as tiles with previews, and the path at the top. A click on a column sorts by it. A preview at the side for the one that is chosen.
- [ ] Choosing many: a click, Ctrl and Shift, a frame drawn with the mouse, Ctrl+A. Then delete, move, download or attach them together, by the right button or keys (Delete, F2, Enter, Backspace for the folder above). Dragging onto a folder in the tree. On a phone by press and hold.
- [ ] **Filters, also in the panel**: kind (picture, text, other), who made it (user, model, Forge), when, size, and used in a chat or not. They work together with the search and the order.
- [ ] For clearing out: how much space the folder and what is chosen take, the largest first, and "not used in any chat" as one click. Before deleting it says how many files, how large, and which chats use them. It is for good, as everywhere.
- [ ] Look at what the gallery (8zx) and "Clean up" already have, so that the same thing is not built twice.
- [ ] The filters in the Library of the terminal too.

### The dialog that deletes a chat (asked for on 29 Dec 2026)
- [ ] It says how many pictures go and how many of those were made in Forge: "12 images will be deleted, 8 of them made in Forge".
- [ ] A button "Advanced" opens the list of its media, to choose what is kept. What is kept stays in the Library. Today it is all or nothing ("Delete related media if not used elsewhere").
- [ ] **To look at later, not decided:** a checkbox "Delete images in Forge too", only here. It would be the one place where CalHarness deletes in Forge's output folder, so talk about it first: how it knows for certain which file is the one, what happens to files the user moved or changed, and it is off unless ticked.

### 7. Mounts, permissions, auto-approve, users (asked for on 26 Dec 2026)
Mounts, permissions, auto-approve, users, sharing, the admin center and the ways in from outside are built, see ARCHITECTURE.md and AUTO-APPROVE.md.

**Words.** *Folders* sort chats in the list. *Mounts* are real folders of the computer. A mount belongs to a workspace, a workspace to a user.

- [ ] **Notifications from administrators**: from the admin center, a message to one user or to everyone, such as "CalHarness restarts at six". It shows in the page at once for whoever is here, and for the others at their next visit, until they close it.
  The administrator sees who has read it and can take it back. Plain text, with an optional time after which it is no longer shown; a browser notification only where the user allowed them.
- [ ] A storage limit for each user, with a note before it is reached. The admin center only shows how much there is.
- [ ] Left for later: the name of the writer beside a message in a shared chat.

### 7b. Forge: presets, a new block, and a good view of prompts (built on 26 Dec 2026)
How it works is in ARCHITECTURE.md, "Image prompts". Left:
- [ ] In "Generated": what else Forge is busy with, and choose by preset. (Using a prompt again is there: "Go on from this one" at every picture.)
- [ ] Tell the model by itself whether a preset wants tags (SDXL, Anima) or sentences (Flux, Qwen, Z-Image). Today it has the guide, and what the user writes in the description and knowledge base of a preset.
- [ ] Try the tool and "Review and Attach" with a real model and the real Forge.

### 8. A patch tool, and no writing over changes the model has not seen (built on 26 Dec 2026)
How it works is in ARCHITECTURE.md, "Changing files".
- [ ] Measure on the real model which form it gets right most often: `patch`, `edit` or `write`. Until then all three are there.
- [ ] Read Aider's, OpenCode's and Codex's own code for what they do when a hunk does not fit. Only their descriptions were read.
- [ ] `AGENTS.md` in folders below the top of a mount.

### 8b. Import as a dialog of its own (asked for on 26 Dec 2026)
The icon and a dialog (`ImportDialog.tsx`) are there: files are dropped, pasted or picked, also several, from CalHarness or LM Studio, and what comes along is chosen. Left:
- [ ] The dialog also opens without a file and asks where the chat comes from.
- [ ] LM Studio: offer its conversations to choose from, not only a file. Its folder is only read when the user asks for that.
- [ ] A chat exported as **Markdown** can be imported too. Today only JSON can. Thoughts, tool calls and other versions are not all in the Markdown, so the dialog says what is missing.

### 8c. Memories (asked for on 26 Dec 2026)
**Built on 30 Dec 2026** for all four levels, with the editor and the box "Tell me something to remember": see [MEMORIES.md](MEMORIES.md). What is left:
- [ ] Whether the model saves the right things by itself in long real chats, and reads a text when it only has the headline. Only the box was tried with the real model.
- [ ] An "Undo" at the tool call in the chat. Today it is undone in the editor.
- [ ] They are not in exported chats yet.
- [ ] **They expire**: a memory that was not used or changed for a month goes to an archive and is no longer given to the model. The user brings it back by hand. To decide: what counts as used.
- [ ] "Tidy up": the model proposes what to merge or shorten, and the user approves it.
- [ ] Tie it to the Library and to messages between chats: a memory can point to an item or a chat it came from, and the search across chats finds memories too.
- [ ] Temporary chats neither read nor write those above. A switch for it, if it is missed.

### 8c2. Preferred language (built on 30 Dec 2026, see "The language" in ARCHITECTURE.md)
- [ ] When the user writes in the second language and the model knows the first, it still answers in the first. If that is not liked, the words are in `server/language.py`.

### Smart titles: how much of the chat they see (asked for on 30 Dec 2026, to review)
Wished for: the first message, the first reply, and the last two messages, so the last of the user and the last reply. `titles.ask_about` gives exactly these four already, each up to 2,400 characters, when a title is regenerated or comes later. The automatic title right after a reply reads the chat as it is in the cache, and is only made in the first six messages.
- [ ] To review with the user: the balance between knowing what the chat is about and being quick. Whether the two messages before the last ones belong in it, whether 2,400 characters is right for each part, and whether a long chat that has moved on should get a new title by itself. Try it on made-up chats with the real model, and compare titles, tokens and seconds.

### 8d. A model for each system (asked for on 26 Dec 2026)
- [ ] **A better judge for auto-approve** (asked for on 28 Dec 2026, after `[Destructive or Unwanted Actions]` of Claude Code stopped a dangerous test). First read online how other harnesses do it now: their categories, prompts and what they look at, on top of the comparison in AUTO-APPROVE.md. Then:
  - A category in front of each reason, such as "Destructive", "Beyond the request", "Private data", "Changes the system", "Runs unknown code", in the question, the log and the case.
  - A longer prompt, for the judge and for the recommendation: worked examples of calls to allow and to refuse, and what to look out for, such as slips in paths, variables that may be empty, wildcards that are too wide, tests or scripts that trust something else to stop them, and data that leaves the computer.
  - More to go on: what is in the folder, whether git could bring it back, what a script it runs contains, what was approved or denied before in this chat. All of it marked as data.
  - What to do in its place: a safer form of the call that the user can take over, and a reason the model gets when a call is denied.
  - Measured on a set of recorded calls, before and after, with the time it takes on the local model.
- [ ] One place in the settings that lists what uses a model by itself, each with "Same as the chat" or one of its own. Summaries of thoughts (`summary_model`) and the check of goals (`goal_model`) have one, each in its own section, and the judge of auto-approve has the model of its server. Missing: titles, recaps and suggestions,
      compaction, summaries of the Library, the text of a Knowledge Base, memories.
- [ ] Say what it costs: a second model needs its own VRAM, and LM Studio may load it when it is asked for. Summaries of the Library never load one.

### 8f. Web search, and other useful tools out of the box (asked for on 26 Dec 2026)
**Searching the web and opening pages is built** (28 Dec 2026). How it works, which engines were tried and why is in [WEB-TOOLS.md](WEB-TOOLS.md).

**Where it stands** (for whoever goes on):
- [ ] Try it with the user's real model: whether it searches at the right time, opens pages, and names its sources as links. Only the fake model was used. Real were one search with Exa and three pages (`scripts/dev/try_web.py`).
- [ ] A SearXNG of the user's own was only tried with a stand-in.
- [ ] **Better search, and better options and settings for it** (asked for on 29 Dec 2026). The user tried it and got: "Error: The search gave no results. DuckDuckGo wants to know whether a person is searching. The user can choose others in the settings under Web search."
  - The next engine takes over when one refuses, but only among those that are switched on, and that is DuckDuckGo alone by default. So the first search of a new user can fail like this. Suggest to the user which others to switch on, as each one gets to read what is searched for.
  - When all refuse, the card of the call offers the choice right there: switch another engine on and search again, or set up SearXNG. Today it is only a text for the model.
  - In the settings, for each engine: what it is good for, who gets the words, the order, a button "Try it", and whether it refused lately and until when it is left alone.
  - Look at engines with a key of the user's own (such as Brave, Tavily, Kagi), which refuse less, and at a simple way to get SearXNG running.
- [ ] A log across chats of what was asked where, easy to clear. Today each call stands in its chat.
- [ ] A proxy of its own (also SOCKS, for Tor), and "only when the VPN is on", tied to the network adapter.
- [ ] Saving a page to the Library, when the user wants it. Sources with numbers in the reply.
- [ ] Pages that only work with scripts are refused with a clear word. A browser without a window would be heavy, and is a question of its own.
- [ ] Results of the web in the notes of a compaction: the notes should say that it came from the web.

**Other tools, first research**, written down before anything is built:
- [ ] What other harnesses and chat apps bring along (such as Open WebUI, LibreChat, Jan, AnythingLLM, Msty, Cherry Studio, Goose, OpenCode, Claude, ChatGPT), which need a key, and what people miss. Then a list by use against cost, for the user to choose from.
- [ ] Mind the prompt: every tool costs context in every chat, and a small local model chooses worse among many. So: few tools, short texts, each to be turned off, and perhaps one that finds the others.
- [ ] **Weather**: now and the next days for a place, from a service without a key (Open-Meteo is the first to look at). The place is typed in or kept in the settings, never found out from the address of the network.
- [ ] Time and dates in other time zones, units, currencies (rates without a key, with their date), sums (9 covers those), a timer or reminder, RSS feeds, the transcript of a video.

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

**First find out: what a compaction depends on** (asked for on 28 Dec 2026, before anything else here)
- [ ] What happens to later compactions when an older message is edited or deleted. **Known from the code:** later notes are made from the last notes and the messages after them ("Rolling" in ARCHITECTURE.md), and only the newest on the path counts (`compaction.latest`).
  So by design an edit before the newest notes makes them, and every one after the edit, out of date. Editing the text of a message in place does not seem to touch the notes at all: check that with a test, and also the ids and facts that the app adds itself.
- [ ] Editing a question makes a new branch, and that branch has only the notes that are above it. Check that it falls back to the right ones.
- [ ] Decide with the user what to do with notes that are out of date: mark them, offer to make them anew, or do it at the next message. Making all of them anew costs one long request for each on a local model. Ways to compare: notes that stand for themselves (each covers only its own stretch, so one edit costs one), against rolling ones as today.
- [ ] Write the result into ARCHITECTURE.md, "Compaction". Deleting a compaction (next) needs the same answer.

**Deleting a compaction** (asked for on 28 Dec 2026)
- [ ] The user can delete a compaction. Everything it stood for, back to the compaction before it, is in the context again. Useful after messages were deleted, which frees room.
- [ ] If it is too full then, the next message compacts it by itself before it is answered. Today taking **automatic** notes away turns compaction off for that chat (see "Compaction" in ARCHITECTURE.md), which is the opposite, so that has to go.
  There already: `DELETE /api/messages/{id}/compact` (`edit_compact` in `app.py`) takes the notes away. Look at what the page offers for it and what it says, and whether the older notes count again then.
- [ ] The same for notes inside a reply (`so_far` at a call).

**Compacting in the middle of a reply** (asked for on 28 Dec 2026: more tests, and what is missing)
- [ ] The wish: the agent is paused, the chat is compacted, and it goes on with the same message in the middle of its thought. It is built in a form (`Compactor.inside`), between two steps. Test it: many tool calls, sub-agents, a goal, a call that waits for the user, stopping during it, an error of the model server.
- [ ] What happens when the context gets full while a thought or an answer is being written, not between two steps. Then the text so far has to be kept and continued after the notes (`continue_mode`, `continuation.py`). Probably missing.
- [ ] Try both on the real model, and look at whether it goes on with the same thought or begins again.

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

**Pictures the model was shown** (asked for on 26 Dec 2026). Once the message with a picture is covered by the notes, the model no longer gets the picture, only its id in the list of the notes. The user can bring it back with its `#` tag.
"Show to the model" on such an old picture changes nothing the model could see, but the button says that it is shown.

- [ ] Everything above the line counts as gone for the model, and the page says so: an old picture reads "Not in the context any more", with "Attach to the next message" in place of "Show to the model" (see 8k).
- [ ] The same for pictures the user sent, for results of tools, and where messages are left out because compaction is off.
- [ ] A tool for that when neither of the two is on in the chat.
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
Ids, attaching a picture as itself or as a reference, and the tags `#forge:`, `#img:`, `#lib:` and `#kb:` are built, see "Plugins" and "Library" in ARCHITECTURE.md. The box stays a text field with a layer below it that colours the tags, so undo, spell checking and phones work as before.

- [ ] Pictures from the result of a tool have no id yet.

| Prefix | Also | What it finds | What the model gets |
|---|---|---|---|
| `#forge:` (built) | | Pictures made with the Forge plugin, by id, title and prompt | The id, and the picture if it is not in the context any more |
| `#img:` (built) | `#image:` | Pictures attached to this chat, by id and name | The same |
| `#attachment:` | `#att:` | Everything attached to this chat, pictures and texts | As above. Of a text its id, and the text if it is gone |
| `#lib:` (built) | `#library:` | Files of the Library of this workspace, with search, folders to step into and "Browse…" for a window with previews | As with the paperclip |
| `#kb:` (built) | `#knowledge:` | Knowledge Bases, and articles in them | For a base: search there first. For an article: as `#lib:` |
| `#prompt:` | | Image prompts of this chat, by their id and title | The newest version in full, so "make `#prompt:fox-snow` a night scene" works however far back it is |
| `#msg:` | `#message:` | Messages of this chat, by their words, pinned ones first | The message as a quote with its number, also when it was compacted |
| `#chat:` | | Other chats the user may read, by title | Title and id, to read with the chat tools. "With its text" puts in a summary |
| `#file:` | `#folder:` | Files and folders in the mounts of this chat | The path. The text only if the chat may read there |
| `#tool:` | `#mcp:` | Tools and tool servers that are on in this chat | A wish to use it. It allows nothing: questions and flags stay as they are |
| `#mem:` | `#memory:` | Memories, once they are built (8c) | That memory in full |

- [ ] In this order: `#attachment:`, then `#prompt:`, `#msg:` and `#file:`, then the rest.
- [ ] The long and the short form are the same and turn into one chip. A prefix has one meaning only: `#file:` is always the disk, `#attachment:` always this chat, `#lib:` always the Library.
- [ ] A kind with nothing in it is not listed, such as `#forge:` in a chat without pictures from it. `/` does something, `#` names something: no command becomes a tag.
- [ ] A source says itself what can be tagged (`prefixes`, `find(text)`, `resolve(id)`), like `in_chat` today, so that tool sources and plugins can add theirs.
- [ ] **A small `#` in the corner of everything attached** (asked for on 26 Dec 2026): pictures and texts in a message, in the message box, in "Generated" and in the Library. A press puts its id in the message being written,
      so nothing has to be uploaded or attached again. One rule for every kind: the id alone goes along while the model still has the thing, and the thing itself goes along again once it is compacted, left out or hidden, as with `#forge:` today.
      An attached file is in the Library already, so its id is that of the Library (`#lib:`), and `#img:` and `#attachment:` only look among those of this chat. Deleted from the Library, the tag says so.
- [ ] The prefix `forge` comes from the plugin (a key in its plugin.json), so other plugins that make something can bring their own. A plugin cannot take a prefix that is in use.
- [ ] Text such as `#include`, `# Heading` or `#123` stays text. Only a known prefix with something chosen becomes a tag. Several tags in a message, also in queued and edited messages and in "Review and Attach".

### 8zx. Left of the gallery of pictures (the rest is done, see PROGRESS)
- [ ] Several can be chosen, with Ctrl and Shift or press and hold (8zn), for what 8zu brings.
- [ ] Try swiping, pinching and dragging down on a real iPhone and Android phone. The tests only have Chromium with touch.

### A quicker test suite (asked for on 29 Dec 2026)
- [ ] The 11 groups run at once but are split by the size of the files: on 29 Dec 2026 the quickest took 2 minutes and the slowest 9 and a half. Split them by how long each file took the last time, and cut the longest files in two. Memory was at 87 %, so more groups at once is not the way.

### The order of the queue of pictures (asked for on 30 Dec 2026, built on the page)
CalHarness keeps the queue itself and sends Forge one picture at a time, see ARCHITECTURE. What is left:
- [ ] Try it with the real Forge, also with a picture started in Forge itself in between.
- [ ] **An optional extension of our own for Forge** (decided by the user on 30 Dec 2026), now only for pictures that are started in Forge itself: its queue is a plain first-in, first-out lock (`modules/fifo_lock.py`), and its API only lists the ids that wait
  (`GET /internal/pending-tasks`) and stops the current one. The extension adds addresses that move, hold and take out what waits. CalHarness notices by itself whether it is there. Without it everything works as today. Keeping it working with new versions of Forge is no reason against it.

### Tries with the real Forge
- [ ] `scripts/dev/try_forge.py` uses the helpers of the tests, whose guard now keeps it from the real Forge. Start the app without them, as `readme_live.py` does. The guard stays as it is.

### Videos for models that can watch them (asked for on 29 Dec 2026)
- [ ] MP4 files can be attached when the model takes videos, as Qwen4 does. The model server says so: `/v1/models` has `"video"` in `architecture.input_modalities` of the model. `server/providers/base.py` already reads `"image"` from there for `vision`.
- [ ] With a model that does not take them, or a server that does not tell, say so plainly when one is attached, as with pictures.
What Strata wants, as its developer chat told the user (29 Dec 2026). Tried there on a test build only. The installed Strata is older and has no video yet, so look for `"video"` in the list and never assume it.
- A clip is a part of `messages[].content` in `POST /v1/chat/completions`, beside the text: `{"type": "video_url", "video_url": {"url": "data:video/mp4;base64,<bytes>"}}`.
- **Limits:** 16 seconds and 16 MiB for each clip, frames up to 4096 × 4096, and two clips in one request. **Clips in the history that is sent again count too.**
- It takes 2 frames a second and scales them to fit into 768 × 768 by itself. So there is no need to scale a clip that is within the limits.
- It does not read sound. Taking the sound out here makes the upload smaller and keeps the sound with the user.
- It counts the time of each clip from zero.

To build:
- [ ] A clip within the limits goes as it is, only without its sound.
- [ ] Short enough but too large: make it smaller and send it as one part. `ffmpeg -i input.mp4 -map 0:v:0 -an -vf "scale=854:480:force_original_aspect_ratio=decrease:force_divisible_by=2" -c:v libx264 -crf 23 -pix_fmt yuv420p output.mp4`
- [ ] Too long: let the user trim it, or split it into clips of 16 seconds or less. Two go in one request, a third needs the next one. What the model saw in the earlier clips is carried on as text.
- [ ] Beside each clip of a split video, a text says where in the whole video it starts.
- [ ] Clips further back in the chat become text, so that no request has more than two. This belongs with "Attachments and compaction" (8zk).
- [ ] To decide: where ffmpeg comes from. The app does not bring it, so without it only clips within the limits would work, and with their sound.
- [ ] To look into: how other servers than Strata want a video, and how much of the context one takes.

### Left of starting, stopping and the icon in the tray (built on 29 Dec 2026, see "Starting and stopping" in ARCHITECTURE.md)
- [ ] "Connected: X" and "Chats: X" in grey in the menu of the icon, and "Open status": a window that only looks, so closing it ends nothing. Goes with 8zs, the numbers counted in one place, without names or titles.
- [ ] Try the icon on a real KDE, and on GNOME with its extension.
- [ ] macOS has no icon.
- [ ] The icon does not start with Windows by itself. To ask the user.
- [ ] Exit on Linux needs kdialog or zenity to ask while something is worked on. Without them only `calharness stop` can.

### More commands for the terminal (asked for on 29 Dec 2026)
- [ ] `calharness status`: whether the server runs and where, which model is loaded, who is connected and what is worked on.
- [ ] `calharness stats`: what the monitor writes down anyway, for a day or a time span: tokens, speed, electricity and cost. Both with `--json`.
- [ ] Look at which commands other harnesses have (Claude Code, Codex, OpenCode, Gemini CLI, Aider), and suggest to the user which of them are worth having here.

### Forge: the picture in the making, in the colours of the theme (asked for on 29 Dec 2026)
- [ ] "The model can see this image" is a plain checkbox while the picture is made. It should look like the rest: the accent of the theme, and in line with the buttons above it.
- [ ] The empty part of the progress bar below it is white in a dark theme.
- [ ] Look at it light and dark, wide and on a phone.

### "User instruction" for a workspace, a mount and a chat (asked for on 29 Dec 2026)
A short text of the user's own that goes into the context before the chat, such as "Answer in British English" or "The tests here run with pnpm test". How is left to us.
It is not the system prompt, which mounts, folders, workspaces and chats have already: of those only the nearest one counts, so one in a chat replaces that of its workspace. Instructions add up.
- [ ] A field "User instruction" in the settings of a workspace, of a mount and of a chat. Empty by default.
- [ ] All that apply are sent together: workspace first, then mount, then chat. The text says that the later one counts when two disagree.
- [ ] Where: a section of its own in `SECTIONS` of `server/context.py`, just before "Your system prompt". The start of the prompt then stays the same from message to message, and the prompt cache with it.
- [ ] A change counts from the next message on. Say in the field that the model then reads the chat again once.
- [ ] "What the model is told" shows them with where each comes from, and the context counts their tokens.
- [ ] An agent gets those of its workspace and mount. Whether that of the chat too is to decide.
- [ ] Sharing, exporting and copying a chat treat them like the system prompt, which is never in a shared copy.
- [ ] Who may change it: the same rights as for the system prompt there. A new column each, so a migration.

### Licences in the app (asked for on 29 Dec 2026)
- [ ] A button "Licences" in Settings, About, that shows LICENSE and THIRD-PARTY-NOTICES.md. Both are in the release zip already.

### Updating from GitHub releases (asked for on 29 Dec 2026, built on 30 Dec 2026)
Built, see "Updating" in ARCHITECTURE.md. Only tried with a stand-in for GitHub.
- [ ] The first real one: a release that is published on GitHub, and then a second one with a higher `version` in `web/package.json`. Releases without the updater have to be unpacked by hand once.
- [x] "Restart" is only for administrators: not shown to others in the settings, the command palette or the terminal, and refused by the server.

### The mark of sub-agents in the list of chats (30 Dec 2026)
In folders and mounts it did not have the indent of the titles. That is fixed, and the user likes it on the left.
- [ ] Only if it still looks wrong to the user: move it to the right side of the row.

### "Go into" in the terminal (the page has it since 30 Dec 2026)
- [ ] "Go into" a folder or a mount in the list of chats of the terminal, by key and by mouse.

### "Lock": what is left of it (built on 30 Dec 2026)
- [ ] The locked screen says that something is waiting, without saying what.
- [ ] Perhaps: it locks by itself after some minutes without anyone there.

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
- [ ] The headings as a list to jump to, in the view and in the editor.
- [ ] Find and replace, a bar with the usual markdown buttons, characters and words, and about how many tokens it costs the model.
- [ ] The name and the folder as two fields, so that a long path does not hide the name.
- [ ] Unsaved text: marked as such, kept in the browser until it is saved, and a question before it is lost. If the model changed the item meanwhile, both are shown in place of writing over it.
- [ ] What changed between two versions, with the colours of the patch view.
- [ ] Must stay quick with a text of a million characters. Decide first between a ready editor (CodeMirror 6: size, licence, fits our CSP) and a layer over the text box. The message box needs the same decision for its tags (8k).

B. The summary
- [ ] A button at the summary: "Write a summary", or "Write it again". It shows how far it is, with a stop. Today this is only in the right-click menu of the list, and an item without a summary says nothing about it.
- [ ] A button at "One sentence about it" that suggests one, to be taken or changed. That field belongs to the user, so nothing is written there by itself.
- [ ] Say why nothing happens: no model loaded, another program uses LM Studio, the model cannot see pictures, failed three times (with "Try again"), or turned off.
- [ ] Very long texts: at most 8 pieces of 6,000 tokens are read, so of 270,000 characters some parts are left out. Say so at the summary, and offer to read all of it when the user starts it by hand.

### 8m. Tasks: what the app does by itself (asked for on 26 Dec 2026, the main part is built)
The view, its list, start now, stop for now and leave out are there, see "Tasks" in ARCHITECTURE.md. What is left:

- [ ] Later kinds of work: memories (8c), and imports (8b).
- [ ] Choose the order by dragging. Today: what was started by hand, then the newest, and last what was stopped.
- [ ] "Run it again" at a job of a plugin that was cut off or failed. Today that button is at its reply.
- [ ] What it cost: tokens and power, from the numbers of the monitor.
- [ ] "Restart CalHarness" shows what would be cut off.
- [ ] Alerts: other things that need the user, such as a paused queue, or news for administrators (7). Today: questions, tools that wait to be allowed, goals that are over, changed texts, and visits of shared links.

### 8p0. Presets of Forge that are off in a chat (asked for on 30 Dec 2026)
Many presets, and none says which is for Anima and which for SDXL, or which is for anime and which for realistic pictures. Rather than telling the model each time, the user turns off those they do not want in this chat.
**Built on 30 Dec 2026**, on the page and in the terminal. When the model names one that is off, its tool says so, and a card takes the usual one and says so. What is left:
- [ ] The same choice for a workspace, as with the other defaults.
- [ ] Settings of a plugin in one chat can only be changed by the person who runs CalHarness. For this one the owner of the chat would be enough.

### 8p. Editing pictures with Forge (asked for on 27 Dec 2026, the main part is built)
"Make that car blue" changes the picture that is there, with Anima or FLUX.2 Klein. How it works is in IMAGE-EDIT.md. What is left:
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
- [ ] `/s/{token}` gets these lines from the server, for the page itself is filled in by its script: the title, a **preview text** (the first words of what is shared), and a picture if there is one. Only from what the link shows: hidden thoughts, tool calls and messages stay out.
- [ ] **Only for a link that anyone can open** (the user, 28 Dec 2026). With a password, for signed-in users only, or encrypted, the preview would get around that. Then there is no title, text or picture of it, only "A shared chat" or "A shared file", the same for all of them. The server decides this each time it is asked, so a password that is set later counts at once.
- [ ] A link that is over, taken back or made up gives the same answer as any other that is not there, and says nothing about what it was.
- [ ] **A switch for each link** in the share dialog, "Show a preview in other programs" (the user, 28 Dec 2026): not everyone wants other sites to read the details and keep a copy in an embed. When it is off, the page says only "A shared chat", as with a password. It is greyed out, with the reason, where the link has a password or needs signing in.
- [ ] The dialog shows what the preview will look like, and says that other programs keep a copy: switching it off, or taking the link back, does not remove what they have already.
- [ ] The switch is **off** for a new link and for those that are there already (the user, 28 Dec 2026), since a copy that another site keeps cannot be taken back.
- [ ] Fetching a preview is no visit: it does not count in the numbers of the link and rings no bell, where the program says what it is.
- [ ] Tests, each as a stranger without a cookie: a public link, one with a password, one for signed-in users, an encrypted one, one that is over, and one with the switch off. In all but the first, nothing of the chat is anywhere in the answer, also not in the address of a picture.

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

### 8zi. Several pictures from one prompt: sets (built on 27 and 28 Dec 2026)
`generate_image` and the `forgeui` card have them (27 Dec 2026, see PROGRESS.md, and "Sets" in ARCHITECTURE.md). The user's prompts are very long, so a prompt should be written once at most, or not at all.

The tries with the real model and Forge are in NOTES.md. Left:
- [ ] **An option of one's own in the mixer** (asked for on 28 Dec 2026, next): in the block with several choices (`PromptMixer`, `PromptOption` in `plugins/forge/ui.js`) the user adds an option to a group and types it in, beside those of the model. It is chosen like the others, can be changed and taken out, and is kept with the block (`form_state`).
- [ ] A set cannot say a hires fix, a variation or a batch size of its own. They are picked in its tab, and are not taken along when a set is copied, saved or combined.
- [ ] "Go on from this one" cannot take a variation along: a new card has no field for its second seed.

- [ ] Not tried yet: "Smart" on a card with sets with a real model, and generating what it wrote.

### 8zj. `/fork-with-edits`: faster, to watch and to talk to (built on 28 Dec 2026)
A real chat had 131 texts with 300,000 characters. The model found 77 of them touched, and after 4 of those there were still 210,000 characters to go.

**2. Faster.** How it works is in ARCHITECTURE.md, what was measured in NOTES.md: about 20 minutes for 300,000 characters. Writing is what takes the time, not reading.
- [ ] Summaries of thoughts last, and only what the replaced words did not settle. Thoughts themselves can be left out with one press, with how long they would take.
- [ ] While it rewrites, two requests took 150 s and the count stood at 0 of 8 for most of it. Count a text as done as soon as it is written, not when its whole part is.

**3. To watch and to talk to** (built on 28 Dec 2026, only tried with a fake model): the panel "Fork with edits" beside the chat (`RewriteView.tsx`). It shows what the model writes, takes what the user says in between, and has the changes by message, words replaced everywhere, search, filter, keys, accept at every level, "Differently…" and further edits. What is left out is kept.
What is not there yet:
- [ ] Changed messages show the change in the chat itself too.
- [ ] Side by side as well as in one column, in the large window ("pop out").
- [ ] "Differently…" for a whole message or a kind, not only for one text.
- [ ] The tools of the page for own words of plugins (replace, edit, undo), where they fit.
- [ ] Try it with a chat of 300,000 characters and hundreds of texts: how long the list takes to load and to scroll.

### 8zq. Panels: cards of plugins outside the browser (built on 28 Dec 2026)
Cards and pages of plugins as data are there, see "Panels" and "Pages" in PLUGINS.md. `tui` was merged on 29 Dec 2026 and goes on in its own branch. When a piece is on `main`, the chat that builds the terminal gets its commit.
- [ ] **Panels for components inside openui-lang** (`ImagePrompt`, `ImageEdit`, `PromptMixer`), asked for on 28 Dec 2026 by the session that builds the terminal (branch `tui`), as the user wants the mixer and "Generate all" there. Its place in the order is not decided by the user. The terminal reads the block, the server describes the card ("Later" in TUI-PLUGINS.md):
  - `POST /api/messages/{id}/panels` with `{"cards": [{"block": "0.2", "component": "PromptMixer", "props": {…}}]}` gives `{"panels": […]}` as the GET does, at most `MOST` cards. It only reads, but props are too long for an address. `block` is the id under which the page keeps `form_state` (`<part>.<place>`, `OpenUIBlock.tsx`), so page and terminal share what was picked. `scope` is "", `source` the title, `View.component` and `View.props` are filled. Only names in `panels.components` of a plugin that is on.
  - `PATCH …/panels/{panel}` and `POST …/panels/{panel}/press` take the same `block`, `component` and `props` beside `state` or `action`. Role, status and access as now. Props come from the client: the limits of `component` in `run_plugin`.
  - `panels.components` in plugin.json with the order of the arguments, such as `"ImagePrompt": "title: string, positive: string, negative?: string, …"`, also for `ImageEdit`, `PromptSet` and `PromptOption`.
  - Forge: the card from props, sets too. For `PromptMixer` a choice for each option (names in `<title>: picks`), "Surprise me", the filled prompt with marks at every filled place, "Kept out", then preset, size, quality, seed, batches and buttons as `Start` has. `PromptSet` needs none.
  - "Generate all": `press` may take `"together": {"id", "of"}`, which ends in `data.press`. The terminal sorts by preset.
  - `shape` has to let through 18 choices of up to 8 options beside the usual ones. Names in a template can differ from those of the options (`{hero}` is "Subject"). Draw up a mixer of that size for the test.
  - Proof: a test that page and panel start the same job, for a mixer and for a prompt of a set, as `tests/test_forge_panel.py` has for the others. Then tell that session the commit. An option of one's own in the mixer (8zi) comes first, so that it is in the panel at once.
- [ ] Visual replies (`components`) of plugins as data, for later.

### 8zn. Press and hold on a phone (built on 28 Dec 2026)
How it works is in ARCHITECTURE.md, "Settings window and menus". Left:
- [ ] Tried on a real iPhone and a real Android phone. The tests only have a Chromium with touch. Links, pictures and text fields keep the menu of the phone.

### 8zo. What is left over and what uses what, for administrators (asked for on 28 Dec 2026, later)
The Library has it since 28 Dec 2026: "Clean up unused files", "Clean up removed files", "Used in" at each file, and the files of a chat when it is deleted (`server/usage.py`, `web/src/Files.tsx`). The admin part should have it too.
- [ ] For the whole installation, by user: how much is unused, and how much is on the disk without anyone knowing it. The numbers can be next to the sizes that are there.
- [ ] The same windows and the same code. What is in the files of others stays hidden from an administrator, as everywhere: names, numbers and sizes at most. To decide with the user: whether an administrator can delete unused files of others, or only ask them to.
- [ ] Removing a folder of chats with the chats in it could ask about their files as deleting one chat does.

### 8zp. Pictures as JPG instead of PNG, on the server (asked for on 28 Dec 2026)
Built, and off unless it is switched on, see "Compressed pictures" in ARCHITECTURE.md. Left:
- [ ] A good trade between quality and size. 92 is the default, from measuring five qualities on **drawn** pictures (NOTES.md). Still to be compared on real ones, side by side, by the user.
- [ ] Whether an edit or a hires pass from a compressed picture looks different on the real Forge. Until that is known, they get the JPG.

### 8zk. Attachments and compaction: large files part by part (built on 28 Dec 2026)
How it works is in ARCHITECTURE.md, "Compaction". The user had pasted a JSONL of 390,495 characters and asked for the running total. Left:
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

What is there, the choices and every feature of the page with its place in the terminal: TUI.md. Steps 1 to 3, "Talk", "Work" and "Around it", are built, and pictures, the Library, generated images, cards of plugins, visual replies and live HTML. Everything there works by keyboard alone and also by mouse.
- [ ] **Next: Settings › Model server says more** (asked for on 30 Dec 2026: "very barebones"). Today an address and a key. What is connected, its name and version if it tells them, how many models there are and which is loaded, how long it took to answer, and "Check again". Below it a list of features with a check mark for each that the API of this server has, and in a few words what is missing without it: loading and unloading models, options while loading, the log, timings, thinking, tools, pictures, saved slots. `features` and `load_options` of `/api/status` (`server/providers/base.py`) have a part of it. The same list on the page and in the terminal, so it begins in the server.
- [ ] The list of chats: dragging a chat or a folder into another with the mouse, as on the page. "Move to…" in its menu does it today.
- [ ] Left of step 3: own texts of plugins and servers.
- [ ] Compressing a picture from the terminal (`POST /api/media/{name}/compress`): in the menu of a picture and of the Library, and its size there. Saving one gives it the right ending already.
- [ ] Step 4, "To see": monitor, admin center with "Allow usage for sensitive queries" of a model, and what the original and the patched Strata can do.
- [ ] "Forge blocks: Change visibility" of the page: folding all cards or all pictures of a plugin in a chat at once. In the terminal each card is folded by itself.
- [ ] A waiting message that goes with a picture still being made shows how far that is, as on the page (`MadePreview`). In the chat, on its card and in "Generated images" it does already.
- [ ] Drafts of the page in every workspace, not only in those with a password (`guard` in `Composer.tsx`), so that they are the same in both.
- [ ] Forge's prompts in visual replies: sizes, qualities, the hires fix, sets and `ImageEdit`, which the terminal does not have there (TUI-OPENUI.md, "Not there"). Best when the server describes them as it does the cards of code blocks, asked of the chat on `main` on 28 Dec 2026. Then `mixing.py` can go.
- [ ] **A colour selector for the accent** (asked for on 30 Dec 2026). Today it is a line to type `#d98a4f` into, under `/look`. A window with the named colours of the page (`ACCENTS` in appearance.ts), a field of colours and lightness to go through with the arrows or the mouse, the hex code to type, and "That of the theme". It shows in the whole app while one is chosen.
- [ ] **How shortcuts are written is a choice** (asked for on 30 Dec 2026), under `/look`. As today without spaces (`Ctrl+B H`) by default, and beside it `Ctrl + B h`, `Ctrl + B, h`, `C-b, h` and `C-b h`, as is usual on Linux. It counts everywhere keys are shown: the hints, menus, the palette, the list of keys and the bottom line. The file of the options keeps its one way of writing them (`ctrl+x n`).
- [ ] **Notifications are not to be found** (the user, 30 Dec 2026). The settings call them "When it needs you", under Tools and files, and there the terminal only has the sound of the page and how long a tool waits. How the terminal itself calls is one line in `/look`, "When a chat waits for you". Make a section "Notifications" in the settings, on the page and in the terminal, with all of it in one place: the bell, a notification of the computer where the terminal can show one, the sound, and what they are for. "Notification", "sound", "bell" and "alert" find it in the search and in Ctrl+P.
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

### 8x. A plan the user can change, and goals (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md, "Tools that keep something, and the plan". How others do it is in NOTES.md.

**The plan**
- [ ] Drag a step into another order. Today there are arrows and Alt+↑ and Alt+↓.
- [ ] Two changes that cross: the page only says that the model has changed the plan since. It could put both together.

**Goals**
- [ ] A limit for power, and power in the bar. Today it is turns and time.
- [ ] A goal in "Tasks" (8m), with pause there. Today its replies are listed, but not the goal.
- [ ] A notification of the browser and a sound when a goal is over, as when a tool asks.
- [ ] A plan that is all ticked off could propose "done".
- [ ] Goals for agents, and one that starts at a time.
- [ ] A long try with real work: tools that ask, a full context with compaction, and pictures that are waited for.

### 8zb. HTTPS in the LAN with a certificate of its own (built on 27 Dec 2026)
How it works is in ARCHITECTURE.md. Left:
- [ ] Trusting the certificate on a real phone and in Windows, and a start with certificate files of one's own (`CALHARNESS_HTTPS_CERT`).
- Cloudflare: with a tunnel, Cloudflare always reads the traffic at its edge, whatever certificate CalHarness has. Passing TLS through needs Spectrum on an Enterprise plan, or a program at the visitor's (`cloudflared access tcp`, a VPN). An encrypted shared chat is not readable there.

### 8zc. The model can choose the size and quality of a picture (built on 27 Dec 2026)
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
- [ ] A graph of ComfyUI without its `prompt` part (only `workflow`), which `sd-parse` does not read.
- [ ] The switch on an attached picture (built on 30 Dec 2026) is missing on pictures that were sent before it.
- Decided against (30 Dec 2026): a way for the model to leave out the positive prompt of a preset. It only makes things harder for smaller models. The user clones the preset instead.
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
- [ ] Several providers at once (asked for on 28 Dec 2026, for later): one chat with ChatGPT, one with Claude and one with a local model, each with its own address and key. Then a model of another provider for a sub-agent, so that one can coordinate others. "Allow usage for sensitive queries" (`sensitive` in `model_rules`) is then what keeps passwords with the local ones, so it has to go by provider and model.
- [ ] Strata Patched: try the progress of several requests at once on the real model with a long prompt. The user's build has it installed (28 Dec 2026). It is known by what only it reports; a name of its own in its API would make that certain, also with nothing loaded.
- [ ] Loading and unloading in the real app of Strata was not tried, only with a stand-in, as its model was in use.
- [ ] A context length to type in where a server does not tell one, because compaction and the meter depend on it.

## Features of an agent harness

What programs of this kind usually have, and how far this one is. **Bold** is what I would build first, because the parts it needs are there. My order, not asked for.

Files, commands, MCP servers, approvals, folders, plans, questions, sub-agents, compaction, the queue, branches, the patch tool and goals are there, so they are not listed.

| Feature | Here |
|---|---|
| Skills | Partly: a Knowledge Base takes SKILL.md files. No scripts, and none that come with a project |
| **Undo of file changes** | Built, off by default. Only for the app's own file tools: what a command changes is not covered |
| **Project instructions** (`AGENTS.md` or `CLAUDE.md` of the mount) | Built. Only at the top of a mount |
| **Plan first**: a mode in which nothing can be changed until the user accepts a plan | Missing. The flags of a chat can already be set to read only by hand |
| **Commands in the background**: start, look at the output, stop | Missing, designed in 8zzd. A command holds the turn until it ends or its time is up |
| Sandbox for commands | Missing. A command can do what the user can. Planned with Docker (8zzc). This also decides how far auto-approve can go |
| JavaScript in a sandbox | Missing, planned (section 9) |
| Memory across chats | Built (8c): memories on four levels, the Library and the Knowledge Base |
| Git: changes of a chat, commit, worktree for each agent | Only through commands |
| Agents side by side, each with a model of its own | One after another. One graphics card answers one at a time |
| Hooks: a program of the user before or after a tool call | Missing. The plugin interface is the place for it |
| Scheduled tasks | Missing |
| Limits for a task: steps, time, cost | Partly: steps and time per tool, turns and time per goal. The cost of electricity is only shown |
| Errors of linters and language servers after an edit | Missing |
| Trying again and measuring: a set of recorded tasks and tool calls, to compare models, prompts and the judge of auto-approve | Missing. A few hundred judged calls would show how good auto-approve is |
| A log of what tools did, across chats | Partly: in each chat and the monitor |

### 8zzd. Sub-agents looked at again, and work in the background (asked for on 30 Dec 2026, looked into, not built)
Compared with Claude Code, OpenCode, Codex and Gemini CLI. The base is right and simple: an agent is a chat of its own, with the tools and settings of its chat, that the user can watch and go on with.
What makes it less useful than it could be, in the order to build it:

- [ ] **A. The limit loses the work.** An agent stops at `max_steps` (20) like any reply. That is always right after a tool, so `_answer` finds no text after it and the chat only gets "The agent ended without a result."
      A limit of its own for agents (100, a setting), and at the limit one last turn without tools: what was found, what is missing. The chat is told that it was cut off. OpenCode does the same with its `steps`.
- [ ] **B. Several at once.** Calls of one step run one after another (`_run_calls`), so two agents never overlap. Let `run_agent` calls that stand together in one step run together, two at a time (a setting), the rest wait. The others stay in order.
      The description of the tool says that several can be started in one step. This needs no background and no migration.
- [ ] **C. Going on with an agent.** Today every task starts from nothing. `run_agent` gets `agent`, the id of an earlier one of this chat, and the task becomes its next message. The result says its id.
- [ ] **D. In the background**, below. The largest part, and it uses A to C.

Left out on purpose: files that define kinds of agents, agents that start agents, and a model of its own for each. Agents inherit everything, which is what the user wants.
`ask` stays as it is: a question to another chat is a chat to look at, and stands below the agent that asked.

#### In the background
The wish: the model starts an agent and does not wait. The user can go on talking. The result reaches the model at its next step, or starts a new reply when the chat is idle.

What is there: an agent is a chat of its own that runs by itself, only the call waits for it (`ChatTools._finish`). A finished picture already goes into a running reply between two steps
(`Agent._give_pictures`, `store.give_wanted`), and lets the queue go on when nothing runs (`Outbox.go_on`). Strata answers two requests at once (tried). LM Studio was not tried.

1. **Agents**
- [ ] `run_agent` gets `background`. The call returns at once with the name of the agent, and says: you will be told, do not wait, do not guess the result.
- [ ] A table of jobs (migration 061): chat, message and call that started it, kind, state, result, and whether the model was told. After a restart a job that was running is told as interrupted.
- [ ] Given to the model between two steps, beside `_give_pictures`, as a `context` part. Never inside a thought: no template can take it there. At the end of a reply with something untold, one more turn.
- [ ] When the chat is idle a turn starts by itself. What ends within two seconds goes together. The user's own messages go first and take the result along. Nothing starts while the queue is paused.
- [ ] Stop ends the reply, not the agents. Each has its own stop, on its card and in Tasks, and "Stop all". Deleting the chat stops them.
- [ ] Limits: how many at once (2), and how many turns in a row without the user (`hops`, 3 today).
- [ ] What an agent asks the user shows in the chat above too, or it waits unseen.
- [ ] A result belongs to the branch that started it. On another branch it only shows on the card.
- [ ] Two small tools: look at an agent (how far it is), and stop it. Later: send it a message.
- [ ] Page and terminal: the card says running, done or failed, a line above the message box says what still runs, and the bell rings when a result came in a chat that is not open.
2. **Commands**: the same jobs with `background` for commands, their output so far, and stop.
3. **Speaking during a reply**: a queued message can go in at the next step in place of after the reply. Needs only the giving of number 1.

## Not tried yet
- [ ] `test_a_link_for_the_whole_internet` failed at its end in the terminal chat's worktree (28 Dec 2026): the browser reported a 404 for the made-up trycloudflare address, as if a request got past `page.route`. Not seen in the runs here. No test may reach the internet, so close every way out in the `page` fixture, for example with a proxy for all other hosts that refuses.

Work that is finished but was only tested against stand-ins:
- A real Forge: recommended sizes with HR, "Review and Attach", and an own hires fix in a card. New pictures, edits, sets of edits, sizes and "Finish this one" were tried (28 Dec 2026).
- Commands of the Forge plugin in the command palette, and the cost of electricity against a real meter.
- Automatic compaction at 80% on the real model. Only the "Compact" button was tried there.
- The message queue, long pastes and the minimum length for summaries on the real model.
- A real phone (only a small window), more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.
- The Library and the plan were tried on the real model once each (26 Dec 2026), without images and without a long text.
- Summaries of the Library's files on the real model: how good they are, whether it goes on well after a stop, and how soon LM Studio stops. The text for a Knowledge Base too.
- The user's own MCP servers, an SSE server, `npx`, `start.sh`.

## Stretch goals (not soon)

### 8zza. Mounts, remote images and image folders only for administrators (asked for on 28 Dec 2026, low priority)
The user does not plan to give others access soon, so this waits until then. Nothing of it is built.
- [ ] A setting that only administrators can add and change mounts, like "Who loads and unloads models" (`load_by`) in the admin center. Today everyone who may use this computer does it in their own workspaces.
  It has to count for adding, changing and taking out (`RULES` in `users.py`). Taking one out does not even ask for the right to use the computer today.
- [ ] "Load remote images" is changed by administrators only. Today it is each user's own (`USER_LEVEL`). What the administrator has set for themself must become what counts for everyone, or it could be switched on without a word.
- [ ] "Image folders" is changed by administrators only, which is so already, but other users do not see it at all (`PRIVATE` in `app.py`).
- [ ] Other users **see** all three and cannot change them, with the lock and "An administrator set this for everyone." (`Kept` in `SettingsViews.tsx`). The server refuses it too.
- [ ] To decide with the user: who may use the computer can also open any folder to a single chat, without a mount. If that stays, the setting for mounts keeps nobody out of a folder.

### 8zzb. Roles and permissions, finer than today (asked for on 28 Dec 2026, low priority, late in development)
An access control list (ACL), maybe with roles. Today there are two rights for a user, "Administrator" and "May use this computer", beside the levels of what is shared.
- [ ] Discuss first: which rights are worth having one by one (mounts, commands, tool servers, plugins, models, links to the internet, settings), and whether roles that bundle them are enough.
- [ ] One place that decides. `RULES` in `users.py` names the right for each route already, so it should grow from there and take the switches of 8zza and `load_by` with it.
- [ ] Goes together with the audit of who can see what.

### 8zzc. A sandbox for commands (asked for on 29 Dec 2026, not a priority)
Commands of the model run in a container that only sees the folders of the chat, instead of on the computer itself. The user leans towards Docker.
- [ ] One Linux container per user, with the user's mounts in it. It starts with the first command, stays up between commands, and stops after a short while without any.
- [ ] A read-only mount is read-only in there too. Nothing else of the computer can be seen, above all not the data folder of CalHarness or the Docker socket.
- [ ] An option, off at first: Docker is not needed to run CalHarness. When it is on and Docker does not run, the command fails and says so. It never runs outside instead.
- To decide: whether it may use the internet, which image and who may change it, limits for memory and CPU, whether installed programs stay, and whether auto-approve may allow more in there. Deleting in a mount still deletes the real file.
- Commands are then Linux ones, also on Windows, and the model has to be told. Files of Windows are slower in a container.
- The other way: a WSL distribution of its own. It needs no Docker, but by itself sees all drives and can start Windows programs, so both must be turned off, and there is no simple one per user.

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
- [ ] `react/exhaustive-deps` is off: 65 effects of the page leave something out of their list. Some mean it, some could show old values. Look at each, then turn it on.
- [ ] Types for Python (a type checker), and `any` in the four files that deal with OpenUI and plugins.
- [ ] Long conditions, nested `? :` and whole components in one expression are laid out over many lines now, but still have to be taken apart by hand.
- [ ] `styles.css` and `ui.css` are not formatted yet: one rule is one line there. One rule over several lines would make about 9,000 lines of it.
- [ ] Large files by topic: `App.tsx` (4,600 lines, nearly all state of the page), `plugins/forge/plugin.py` (4,900), `plugins/forge/ui.js` (4,200), `server/app.py` (3,100, all routes), `styles.css` (2,600), `server/agent.py` (1,400).
- [ ] Names that say what a thing is. No single letters beyond a line or two, and the same word for the same thing in server, page and docs.
- [ ] What nothing uses, packages that are old or have known holes.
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
- [ ] HTTPS in the network is there (`CALHARNESS_HTTPS`). Decide whether plain HTTP in the network should be refused. Today the start warns.
- [ ] A list of every address there is: the API, events, media, pages of plugins, shared links, and the listener of `public.py`. For each: who may, what it gives back, and a test as a visitor, a user, a user with less than that, and an administrator.
- [ ] What only administrators may know is **left out of the answer**, not only hidden on the page: LM Studio's address and token, the address of Forge and of other plugins (unless it is set per user), tool servers and their variables, paths of this computer, the monitor.
      A user sees that something works or not, without its address. Together with 8t, which says what belongs to whom.
- [ ] The ways around: messages of errors, the log, exports and copies, "What the model sees", tool results, search, tags (`#lib:`, `#kb:`, `#chat:`), what the model can be talked into telling, counting ids, and how long an answer takes.
- [ ] Chats, Libraries, folders, sub-agents, tasks and alerts of others: nothing that was not shared, also not a title or that it exists. The same after a share was taken back, in open pages and running events, and while looking as somebody else.
