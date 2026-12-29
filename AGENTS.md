# For whoever goes on with the work

Read [docs/WORKING.md](docs/WORKING.md) first and follow it closely: where to work, how to test, code style, what never to touch.
Then "Next" in [docs/TODO.md](docs/TODO.md), which is in the user's order. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) as needed, and [docs/DESIGN.md](docs/DESIGN.md) before any change of the interface.

## How the user wants it
- Go on by yourself. No questions about small things, the simple way over the clever one, code that a person can read and extend.
- "Discuss first" in the TODO means that: talk about it, do not build it.
- A new wish in the middle of the work goes into the TODO in its place, or is built when it is small.
- The user tries things early. Once a piece works and its own tests, `tsc` and `pnpm build` pass: commit, bring it to `main` (`git merge --ff-only accounts` in the main checkout), say what is new and whether it needs a restart or a refresh. Then the full suite, and the release zip only after that. **Migrations and changes to how data is saved wait for the suite.**
- Say plainly what was only tried with fakes, and what is not done.
- Look at pictures of the page wide and on a phone, light and dark.
- The user restarts the app themself.

## Never without asking
- The user's data is only for reading, and settings only from `data/` of the main checkout (`?mode=ro`). Never the other installs beside it.
- Do not stop, load or unload anything in Strata, LM Studio or Forge. Longer tries on the graphics card or the model server need a yes. Measuring `/fork-with-edits` with made-up chats is allowed.
- What prompts, examples and pictures are about is the user's decision. Only look at pictures that a test drew itself. Never open Forge's renamed output folder.
- Tests never reach the internet.
- A test never sends a dangerous command, path or address to anything that could carry it out, also not to see that the app holds it back: the app may be wrong. Check such strings only as text. `tests/guard.py` refuses the rest; do not widen it to make a test pass.
- Migrations 001 to 055 are released and never change. The next is 056.
- The terminal (`tui/`, `tests/test_tui*`, `docs/TUI*.md`) belongs to another session, which works in the branch `tui` and takes in `main`. Its worktree is left alone. This branch is for the server and the page.
- Nothing is pushed. Commits carry the user's own name and nothing about an AI: no co-author lines, no session links, no "Generated with". Hooks are never bypassed.
