# Memories on four levels

The design for 8c in TODO.md, asked for by the user on 30 Dec 2026. **Not built yet.** What is there today is the level "chat", see "Memories of a chat" in ARCHITECTURE.md.

## What the user asked for
- Memories of a chat, a folder, a mount and a workspace. A chat gets its own and all above it.
- Each workspace has a switch for memories as a whole, and one for each level. Off hides them and deletes nothing.
- An editor that is easy to use.
- Up to a budget (5,000 tokens, a setting) the memories go along word for word. Above it the model gets a summary, which ends with how to read the originals.
- The summary of a level holds everything above it too. A chat without memories of its own uses that of its folder, then the mount, then the workspace.
- Useful, but light on tokens, and the summary must not lose what matters.

## What a chat is given
1. All levels that are switched on are put together, the widest first: workspace, mount, folders from the outside in, chat. When two disagree, the nearer one counts, and the text says so.
2. Together within the budget: all of them, word for word. No summary is made at all.
3. Above it:
   - memories marked **"Always in full"**, word for word, up to half of the budget,
   - the summary of the others,
   - what was added or changed since that summary, word for word,
   - one line on how to read the originals.

The budget is never more than 15 % of the context, or a small model would have no room left to work.

Each memory has a short name that stays the same: `W3` (workspace), `M2` (mount), `F1` (folder), `C4` (chat). With several folders in each other: `F1`, `FF1`.

## How the summary does not lose anything
A model that shortens a list leaves things out without saying so. So it is not trusted, but checked by the program:
- **It is always written from the originals**, never from the summary before, so mistakes do not add up.
- **Each statement names its sources**, such as "Deploys only on Fridays, never by hand [W3, M2]".
- **The program checks the names.** A memory that is named nowhere is added below as its first line. So every memory is at least visible, whatever the model does.
- **It checks what must be exact**: numbers, paths, addresses, commands and names in quotes. When one of those is missing, that memory is asked for once more, and after that added word for word.
- **What contradicts is not blended**: the nearer level counts, and both are named.
- When too much is left to add, the summary failed. The one from before stays in use.

## When it is written
- Only for a place that a chat really uses, and only above the budget. It is kept with a fingerprint of the memories it was made from, so chats in one folder share one, and nothing is made twice.
- While nothing else is to do, like the descriptions of the Library (`describing.py`). It stops at once when a chat needs the model, and never loads one.
- Not after every change. New and changed memories stand below the old summary word for word. It is written anew when those take more than a fifth of the budget, or one that it names was deleted.
- Nobody waits for it. Until the first one is there, the model gets those marked "Always in full", the newest ones, and the first line of each of the rest.

## The prompt cache
A change near the start of the prompt makes the model read the whole chat again. So a chat keeps the text it began with. What changes meanwhile comes with the next message of the user, as one short note. The text at the start is only renewed when the chat is compacted, as it is read again then anyway.

## What the model can do
- `save_memory(text, level, always)`: `level` is the chat unless something else fits better. The description says what belongs where: what the user likes to the workspace, facts on a project to the mount, a topic to the folder.
- `read_memories(names, search, level)`: the originals, by name, by words, or all of a level.
- `change_memory` and `forget_memory`, by name.
- A level that is off is not offered.

**A web page or a file could tell the model to remember something**, and a memory of a workspace then steers every later chat. So: saving in the chat is free. Saving wider is free too, unless the model has read the web, a file or the result of a foreign tool in this reply: then the user is asked first. Each saved memory shows as a line in the chat, with "Undo".

## Who sees what
- A memory belongs to its place. Whoever may read the place may read it, whoever may change the place may change it.
- Somebody who only got one chat or folder shared must not learn the memories above it by asking the model. So a reply leaves out the levels that whoever asked cannot see. Those have a summary of their own, as the fingerprint is another one.
- Temporary chats read none of the levels above and write none, unless the user switches that on.

## Where things go
- A folder is deleted: the question says how many memories it has, and offers to move them up a level. Nothing is lost unasked.
- A chat moves to another folder: it gets the memories of the new place from its next message on.
- Exported chats carry the memories of the chat, not those above it.

## The editor
A page "Memories" in the settings of a workspace, also opened from a mount, a folder and the section "Session" of a chat.
- At the left the places as a tree with their number of memories. At the right the memories of the chosen one, with what comes from above in grey, and from where.
- Typing at the bottom adds one. A click changes it in its place. Search, choosing several, moving to another level by dragging or the menu, "Always in full", delete with "Undo".
- Above it a bar with the tokens used of the budget, by level, and the switches.
- "What the model gets": exactly the text, with the summary. A click on `W3` goes to the original. "Write it anew" makes a summary now.
- By keyboard and on a phone too. The terminal gets the same after it.

## Storage (migration 056)
- `place_memories`: kind (workspace, mount, folder), id of the place, number, text, always, by, source chat, created, changed, forgotten. The table of the chats stays and gets `always`.
- `memory_summaries`: fingerprint, text, the names it covers, model, written.
- `workspaces.memory_levels`: which levels are on. Settings: `memory_budget` (5000).

## Order of building
1. Levels, switches, budget, tools and rights, with what the model gets without a summary.
2. The editor.
3. Summaries with their checks. Tried first on made-up memories with the real model: how many facts are still found in the summary, and how many the model finds again with `read_memories`.
4. The terminal.

Not in it yet: memories that expire after a month without use, and links to the Library (both in 8c).
