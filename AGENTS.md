# For whoever goes on with the work

If there is a `docs/private/SETUP.md` in the main checkout (the first line of `git worktree list`), read it as well: it says which programs, folders and branches there are on this computer, and wins over this file. It is not in git.
Without it, assume nothing about the computer: ask for addresses, folders and models, or use the fakes in `tests/`.
"The user" in these documents is whoever CalHarness was first built for. Their wishes for the app count, their computer does not.

Read [docs/WORKING.md](docs/WORKING.md) first and follow it closely: where to work, how to test, code style, what never to touch.
Then "Next" in [docs/TODO.md](docs/TODO.md), which is in the user's order. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) as needed, and [docs/DESIGN.md](docs/DESIGN.md) before any change of the interface.

## What belongs to one person or computer goes into `docs/private/`
- That is: folder paths and drives, addresses and ports of programs, names of models, hardware and screens, accounts, which worktrees and branches are in use, and how one person likes to work.
- Write it into `docs/private/` **of the main checkout**, never of a worktree: git ignores the folder, so what is written in a worktree is seen by nobody else and is gone with it. `SETUP.md` is for the setup; make another file there for a longer subject.
- Never write it into a file that git tracks: not into this one, `docs/`, code, comments, scripts, tests or commit messages. Use a made-up example (`C:\Projects\Example`), a usual default or an environment variable, and say "see `docs/private/`" where it is needed.
- When you find such a thing in a tracked file, move it there. No passwords, keys or tokens, not even in `docs/private/`.

## How the user wants it
- Go on by yourself. No questions about small things, the simple way over the clever one, code that a person can read and extend.
- "Discuss first" in the TODO means that: talk about it, do not build it.
- A new wish in the middle of the work goes into the TODO in its place, or is built when it is small.
- Say what is new and whether it needs a restart or a refresh. **Run only the tests that cover what was changed**, not the full suite. That one is for when the user asks, or when a change really reaches everywhere, such as a migration, how data is saved, or who may see what.
- Say plainly what was only tried with fakes, and what is not done.
- Look at pictures of the page wide and on a phone, light and dark.
- The user restarts the app themself.

## Never without asking
- `data/` holds real chats and settings. It is only for reading (`?mode=ro`), and only what the task needs.
- Do not stop, load or unload anything in the model server or Forge. Longer tries on the graphics card or the model server need a yes.
- What prompts, examples and pictures are about is the user's decision. Only look at pictures that a test drew itself.
- Tests never reach the internet.
- A test never sends a dangerous command, path or address to anything that could carry it out, also not to see that the app holds it back: the app may be wrong. Check such strings only as text. `tests/guard.py` refuses the rest; do not widen it to make a test pass.
- Migrations 001 to 058 are released and never change. The next is 059.
- Other worktrees and branches can belong to another session. Leave them alone.
- Nothing is pushed without being asked. Commits carry the name that git is set to and nothing about an AI: no co-author lines, no session links, no "Generated with". Hooks are never bypassed.
