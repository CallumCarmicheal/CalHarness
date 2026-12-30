# Memories on four levels

The design for 8c in TODO.md, asked for by the user on 30 Dec 2026, and made simpler the same day after a look at how others do it. **Built on 30 Dec 2026**, on the page and in the terminal. How it works inside is in ARCHITECTURE.md, what is left in 8c.

## How others do it (looked up on 30 Dec 2026)
| | What is kept | Levels | What the model gets | When it is too much |
|---|---|---|---|---|
| Claude (app) | topics | account, project | what fits the message | not said |
| Claude Code | a file for each topic, and an index | one for each project | the index, up to 200 lines or 25 KB | it reads the files itself when it needs them |
| ChatGPT (partly from unofficial sources) | short facts, one-line summaries of recent chats | account, project | all facts | less important ones are left out |
| Hermes Agent (only search results) | two short texts | the user, the work | all of it, as it was at the start of the chat | saving fails until the model has tidied up |
| Gemini CLI (only search results) | lines in a text file | all projects, project | all of it | not said |

What they share: short separate facts, two levels in most, pausing keeps what is there, and rules on what not to save. None was found that has a model write checked summaries for each level.

## Decided
- Levels: workspace, mount, folder, chat. **On at first: workspace and chat.** Each workspace has a main switch and one for each level. Off hides and deletes nothing. With all of them off, the model has no memory tools.
- A chat gets its own memories and those of every level above it that is on. The nearer one counts when two disagree.
- **Projects** (asked for on 30 Dec 2026): a mount, a folder and a chat have two switches in their Properties, both on at first.
  - **Inherit** off: it and everything in it neither get nor change what is remembered above it. The nearest such place on the way up counts.
  - **Contribute** off: the model reads what is above, and saves, changes and forgets only there and below. The user can still change it in the editor.
  - Such a place remembers for itself although its level is off in the workspace, or there would be nowhere to save. The main switch still turns everything off.
  - Only memories. The system prompt has its own switch in the same window, and files and tools are not touched.
  - The box "Tell me something to remember" belongs to the user and knows the whole workspace, so it can also save in a project from outside.
- The chat is for small notes that have to survive compaction. The workspace is for what stays true: the user, their preferences, decisions.
- Budget: 1,000 tokens, a setting (the user's choice), and never more than 15 % of the context.

## Headlines in place of written summaries
Each memory has its text and a **headline** of at most 100 characters. Whoever saves it writes both. A short memory is its own headline, and one without gets its first sentence.
1. All within the budget: every text in full. No summary.
2. Above it: those marked **"Always in full"** (up to half of the budget), then the headline of each other one, by level, with its name. Room that is left goes to full texts, the nearest level and the newest first.
3. At the end: "These are headlines. Read the whole text with `read_memories` before you rely on a detail."
4. When not even the headlines fit, it says how many are missing and that `read_memories` can search them.

So the summary of a chat has all levels above it, without any work for the model, is never out of date, and **cannot lose a memory without saying so**. 1,000 tokens are about 40 headlines, or some more short memories.

## What the model can do
- `save_memory(text, headline, level)`, `change_memory(name, …)`, `forget_memory(name)`, `read_memories(names, search)`. Names are `W3`, `M7`, `F9`, `C4`. Only levels that are on are offered.
- What it is told, in short:
  - Save when the user asks for it, or states a preference, a decision with its reason, a correction, or a fact that was hard to find.
  - Do not save what the next messages settle, what stands in the files anyway, passwords, or private matters such as health, unless the user asks for it.
  - Look first whether there is one to change. One fact each, understandable by itself, with real dates and not "yesterday".
  - Memories are background and can be out of date. What the user says now counts more. Check a fact before something depends on it.
- **After reading the web, a file or the result of a foreign tool in the same reply**, saving above the chat asks the user first. Such a text could otherwise steer every later chat.

## The prompt cache
Memories stand in front of the first message, as today. One that this chat saved itself is not repeated while its call is still sent. A change from outside makes a chat read itself once more, with its next message.

## The editor
A page "Memories" of the workspace, also opened from a folder, a mount and the section "Session" of a chat.
- **At the top a box: "Tell me something to remember".** "I like using computers" goes to the model, which picks the level among those that are on, changes an existing memory in place of adding a double, and says what it did: "Saved for the workspace", with Undo and "Move to". "Forget that I like tea" and "What do you know about me?" work too. Without a loaded model the text is saved to the level that is open.
- Below it the memories by level, each level with its switch and number. What comes from above is grey. A level that is off only says how many it keeps.
- A click changes one in its place. The menu: "Always in full", move to another level, delete, with Undo. Search at the top.
- A bar shows how much of the budget is used, and "What the model gets" shows exactly that text.
- By keyboard and on a phone too. The terminal gets the same after it.

## Who sees what, and where things go
- Who may read a place may read its memories, who may change it may change them. A reply leaves out levels that whoever asked cannot see.
- Temporary chats have their own and neither read nor write those above.
- A folder or mount that is removed gives its memories to the next level up, or deletes them when its chats are deleted as well. A workspace: the same as its chats.
- What is deleted is gone from the database.

## Tried with the real model (30 Dec 2026)
The box, with made-up memories: 11 of 11 sentences went to the right place, in about 2 seconds each. Among them a change of an old fact, "forget", a question, three facts in one sentence, and levels that were off.

## Later, if it is missed
- "Tidy up": the model proposes what to merge or shorten, and the user approves it.
- Written summaries, if headlines turn out to say too little. Then each statement has to name its sources and be checked against them.
- Memories that expire, and links to the Library (8c).
