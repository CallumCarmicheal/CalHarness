# Working on CalHarness

For whoever goes on with the work, in a new chat too. What to build is in TODO.md, how things work in ARCHITECTURE.md, what was asked for at first in BRIEF.md (PLAN.md wins over it), and what is done in PROGRESS.md.
Keep all of them current: when something is built it leaves TODO.md, gets a line in PROGRESS.md, and what the next one must know goes into ARCHITECTURE.md.

## What it is
A slim chat for local models on one Windows computer, with visual replies (OpenUI by Thesys), tools, image making with Forge, a library, workspaces and several users.
Python (Starlette, uvicorn, httpx2, SQLite) in `server/`, React 19 with Vite and TypeScript in `web/`, plugins in `plugins/`. `web/dist` is built and not in git: `start.bat` and `start.sh` build it (`scripts/build_page.py`), and so does `pnpm build` in `web`. Browser tests need it.

## Where to work
- In the worktree `.claude/worktrees/accounts`, branch `accounts`. The user runs CalHarness from the main checkout, branch `main`, port 8765. Never stop it.
- This branch is for the server and the page, and the terminal follows (decided on 29 Dec 2026). What affects a result belongs in the server; page and terminal only show it and may look different. When `test_tui*` fails after a change here, look first whether the server broke. If the change was meant, tell the chat of the terminal.
- The terminal app (`tui/`) is worked on in `.claude/worktrees/tui`, branch `tui`. Bring `main` in with `git merge main`, not with a rebase: `.git-blame-ignore-revs` names a commit of that branch, and a rebase would give it another number.
- Never bare `git stash`. The stash is shared.
- `plugins/forge/calharness-forge-plugin.zip`, if it is there, is the user's. Leave it out: `git add -A -- . ':!plugins/forge/calharness-forge-plugin.zip'`.
- Python for tests: `/n/ai/devel/CalHarness/.venv-dev/Scripts/python` (`-X utf8` for scripts from standard input). `python3` hangs, and `node` is not on the PATH. pnpm for the page.
- Windows does not tell apart files that differ only in upper and lower case. Look whether a name is taken before a new file is made (`Follow.tsx` and a new `follow.ts` clashed).

## What tests may do to this computer
`tests/guard.py` is under every test and refuses, whatever the app or a test does wrong: deleting, moving or writing files outside the temporary folder and `test-output`, commands that are not on its short list, ending programs the run did not start,
other computers, the ports of the user's CalHarness, LM Studio, Strata and Forge, opening windows or tunnels, and the registry. Written on 28 Dec 2026 after two new tests would have sent `rm -rf /;…` to the real tool "run", trusting the app to hold it back. They never ran.
- What is dangerous is only checked as text, with the function that looks at it. A test through the whole app uses something that hurts nobody if it does run.
- What a test started is ended by its own handle, never by what the app found.
- It does not reach into the few tests that start the app as a program of its own (`test_starter`, `test_browser_starter`, `test_https`), nor the browser. Those get folders of their own, and names of the internet are not found in the browser.

## Code style
- `$P scripts/lint/run.py` lays out all TypeScript, JavaScript and Python and puts right what it can. Run it **before each commit**. `--check` changes nothing, and `tests/test_code_style.py` runs that. `--copies` lists code that is there twice.
- Look for these before you write your own: `web/src/hooks.ts` (`useCopy`, `useNow`, `useClosing` for what closes on Escape or a press outside), `pickList.ts` (a list with a search to pick from), `webLink.ts` (links a model wrote), `WidthHandle.tsx`, `ui.tsx`. In `forge/ui.js`: `Seed`, `PresetPick`, `FoldTitle`, `Missing`.
- The style of TypeScript is the user's (28 Dec 2026): 4 spaces, 120 characters, double quotes, no trailing commas, braces around every body, blank lines after declarations and around blocks, `interface` for objects, `public`/`private` written out, camelCase, PascalCase for types and components, UPPER_SNAKE_CASE for global constants.
- What no program checks: a blank line between distinct steps, UPPER_SNAKE_CASE for constants, and comments that say why, not what. Write for a developer who sees the file for the first time: one step a line, no conditions or functions packed into one expression.
- Oxlint and not ESLint, because `typescript-eslint` does not work with TypeScript 7 (28 Dec 2026). Its rules of our own are in `scripts/lint/house.mjs`.
- `git config blame.ignoreRevsFile .git-blame-ignore-revs` lets `git blame` look past the commit that laid out everything.

## Build and test
- Page: `( cd web; pnpm exec tsc --noEmit && pnpm build )`, and `pnpm exec vitest run`.
- One file: `$P -m pytest -q -p no:cacheprovider tests/test_x.py`. Browser tests take longest, so pick with `-k` and run independent parts at once.
- Everything: `bash scripts/dev/suite.sh`, in the background, about 6 minutes, 11 lines with "passed". Change nothing in `server`, `plugins`, `tests` or `web/dist` meanwhile. A test that "waited in vain" can be the busy computer: run its file again alone.
- Fakes, so that no real program is needed: `tests/fake_lmstudio.py` (a message `call name {json}` makes the model call that tool, ` >> ` between steps, ` ;; ` for several at once, "slow" slows it), `fake_forge.py`, `fake_strata.py`, `fake_mcp.py`, `fake_cloudflared.py`.
- Fixtures: `client`, `fake`, `requests`, `forge`, `page`, `browser`, `start_app`. Pictures of the page go to `test-output/`: look at them after a change to the page.
- In browser tests `page.wait_for_function` needs a function (`"() => …"`), as the page forbids eval.
- Look at every change to the page wide, on a phone (390 px), light and dark.
- **Before anything on the page is added or changed, read DESIGN.md**: how the user wants it to look and behave, which parts are there already, and a list to check at the end. New wishes about the look go in there.

## Rules of the code that are easy to miss
- **Migrations** in `server/migrations` are numbered. Those on `main` never change: 001 to 051. The next one is 052. The user's database is never deleted or reset.
- `db.run` is one transaction in another thread. Never call `users.current()` inside it.
- A new route needs an entry in `RULES` (`server/users.py`), and an "open" one also in `tests/test_doors.py`. A GET never writes. Polling uses GET, for everything else counts as somebody being there.
- A new table: in `db.SHARED`, or copied by `server/temporary.py` (`keep`) and named in `tests/test_temporary.py`.
- A new setting: `server/config.py`, `server/app.py` (`CHOICES`, `RANGES`), `web/src/settingKeys.ts`, `sections.ts`, and the table "Whose setting it is" in ARCHITECTURE.md. A test compares them.
- A new source of built-in tools: `server/sources.py`, `HARMLESS` in `server/users.py`, and the list in `tests/conftest.py`.
- `MessageActions` and shared pages: what is added there needs an entry in `web/src/SharedPage.tsx`, which is only loaded when needed.
- The Forge plugin has the same rules twice, in `plugins/forge/plugin.py` and `ui.js`, with the same cases in `tests/test_plugins.py` and `web/src/forgeUi.test.ts`. Change both.
- Grid columns with text are `minmax(0, 1fr)`, or a long line pushes the window wide.
- Class names of the CSS are global.

## Safety that has to stay
- Listens on 127.0.0.1 unless `.env` says otherwise. Every request needs the session of a user, also from this computer: an address or header is never a reason to let somebody in.
- Passwords are only kept as bcrypt hashes. Secrets of `mcp.json` are hidden in the page, logs and exports. No permissive CORS.
- Results of tools are untrusted: they change no permission or setting. A server's own "read-only" is no reason to approve.
- A locked workspace shows nothing before its password is given, not even how many chats it has.
- The ports for shared links answer only what was shared.
- The model never gives a path or address of a picture, only its id. It gets no access to settings of Forge or to other addresses.
- No model or LoRA is downloaded by itself, and nothing changes Forge's settings for good.

## The user's programs
Never stop, load or unload anything there without being asked. Ask before longer tries on their graphics card: they use it.
- Strata (the model server in use) at `http://127.0.0.1:47831/v1`, model `qwen4-35b-a3b-custom-heretic-iq4-xs`. LM Studio at `http://127.0.0.1:1652/v1`.
- Forge at `http://127.0.0.1:7860`, its folder `N:/ai/image_gen/forgeui-neo` only to read. Look only at pictures you made yourself, with harmless prompts. Never open its renamed output folder.
- `N:\ai\Strata` and `N:\Programming\Strata\MyStrata` only to read. Changes there go through the user's own Strata session.
- The user's chats: `data/chat.db` in the main checkout only to read (`file:…?mode=ro`), and only what the task needs.
- Never put our certificate into the user's trusted ones.

## Preview, before the suite
The user tries changes while the suite runs, which mostly finds nothing (asked for on 27 Dec 2026). So once a piece is usable and its own tests, `tsc` and `pnpm build` pass:
commit, merge into `main` (step 3 below), and tell them what is new, whether a restart is needed or a refresh is enough, and that the suite is still to come. Then run the suite, and fix what it finds in another commit.
- **Not with a new migration**, or anything else that changes what is saved in the user's data: that waits for the suite.
- The user knows that a page still open can break until it is refreshed. Nothing has to guard against that.

## Release
1. The suite passed, docs are current, `git log --oneline accounts..main` is empty (else rebase).
2. Commit without lines about an AI or a session. The message must not start with `/`.
3. `git -C /n/ai/devel/CalHarness merge --ff-only accounts`
4. `( cd /n/ai/devel/CalHarness && timeout 90 cmd //c ".\\publish.bat /q" )`
5. `timeout 80 $P scripts/dev/outofbox.py /n/ai/devel/CalHarness/release`: `'new': True`, and 401 for each route.
6. The user restarts by themself: Ctrl+Space, `>restart`, Enter.

There is no remote, and nothing is pushed.
