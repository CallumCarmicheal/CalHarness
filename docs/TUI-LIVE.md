# Live HTML in the terminal

Blocks of HTML and SVG in a reply are drawn by **ultralight-py** (a small WebKit) and shown as real pictures (Sixel, or kitty's way). Without such a terminal, without the package, or with "Live HTML" off in `/look`, they stay code.

## How it works
- **`tui/engine.py` is one process for each block**, `tui/live.py` starts it and talks with it in lines of JSON. The engine can only be steered from its first thread, a script that never ends would hold the whole app, and its memory comes back only when its process ends.
- **It runs only while somebody looks.** Scrolled away it rests; 30 seconds later it ends, 10 minutes later if it was used. At most 6 at once. Locking a workspace, signing out, another server and leaving end all of them. What it drew last stays to be seen, and it starts anew when one comes back, so what was typed into it is gone then.
- **The page is the server's own** (`/live`), as in the web app, so its look, its pictures and `chat.send` are the same.
- **Only lines of the screen that changed are sent**, with fewer colours while much moves, and all of them once it stands still.
- **Fonts:** the engine brings only one for plain letters. `ulEnablePlatformFontLoader` of its AppCore library turns on those of the system, for every script and emoji that is installed.
- **Keys:** a terminal does not say when a key is let go, so that happens by itself after 0.12 s. `Ctrl`, `Alt` and the F keys stay with the app.
- **Installing:** `requirements-live.txt`, tried once by `calharness.bat` and `calharness.sh`. It is apart from `requirements.txt` so that a computer without a wheel for it still starts.

## What keeps it in
- The block is in a sandboxed frame with the policy of the web app, inside a page that allows no frame to go anywhere. A test lets one try pictures, styles, scripts, frames, fetch, WebSocket, a file, a form, and leaving, against a server that listens.
- The process gets no session, no address and almost no environment, a folder of its own that is deleted, and a proxy that does not exist.
- What it asks for as a file is empty. Pictures are fetched by the app, and only those the web app would show.
- After 6 seconds in one script, or with 1.2 GB, it ends. The app goes on and says so.
- `chat.send` and links count only within 5 seconds after a key or a click, once for each.

## What differs from the browser
No nested CSS, WebGL, popover, WebAssembly or `v` in regular expressions. No sound (scripts that ask for it go on in silence). Rules for the width of a container are left out. `focus()` of a script does nothing before the first key or click.

## Measured
About 0.6 s to the first picture. A chart with Japanese uses 90 MB, a canvas 42 MB; a block that stands still 1 to 2 % of a core, a canvas that always moves about 60 % while it can be seen, at about 14 pictures a second. The Sixel encoder is 1.1 to 2 times as fast as before, and 7 to 13 times with few colours.

## Licence
Ultralight is not open: free for non-commercial use and for small companies, with terms for passing it on. The Python package names no licence. It is therefore downloaded on each computer and not part of what `publish.py` packs. Look at this again before CalHarness is sold.

## Not tried
A real model, macOS, SSH, kitty's way in a real kitty, a click with a real mouse in Windows Terminal (the tests send theirs inside the app).

# What was compared before

28 Dec 2026, on Windows 11 and Ubuntu 24.04 (WSL). The blocks are in `tests/live`: a canvas that moves, a form, modern CSS, an SVG chart, a plain page, and
a chart of six values that a model wrote in a chat (`6-stand.html`: Japanese, an emoji, six dropdowns, an SVG drawn by its script).

The browser draws everything as on the page and was recommended. The user chose ultralight-py: smaller, quicker, the same on every computer, and enough for most blocks. What it broke here (Japanese, emoji, container queries, the dropdown by keyboard) works in what was built.

| | Edge or Chrome, no window | ultralight-py 0.6.1 | chawan 0.5.5 |
|---|---|---|---|
| Draws the blocks | all as on the page | five of six mostly. The modern CSS block broke: container queries collapse it. No emoji, no Japanese | as text. The chart and the canvas stayed empty |
| Lacks | nothing of what was looked for | nested CSS, WebGL, popover, WebAssembly, web audio | grid, canvas pictures and most of the above |
| Windows, Linux | both; Linux only if a browser is installed (not tried there) | both, wheels for 3.10 to 3.14 | Linux only, on Windows inside WSL |
| To install | nothing | 57 MB | 14 MB |
| First picture | 0.5 to 1.1 s, then 30 to 440 ms a block | 0.1 s, then under 10 ms | about 20 ms |
| Memory while it runs | 160 to 250 MB in 11 to 16 processes | 20 MB on Windows, 74 MB on Linux, in our own process | 5 MB |
| Click to picture | 10 to 20 ms | 3 ms | not measured. The first click only chooses, the second presses |
| A page that stands still | next to nothing | 2 to 3 % of a core when asked 30 times a second | nothing |
| Closed | all processes gone in 0.2 s | memory only comes back when its process ends | with its process |
| Script that never ends | ours goes on, the browser can be ended | hangs the process it is in | not tried |
| Licence | the user's own browser | not open: free for non-commercial use and small companies, with terms for passing it on. The Python package names no licence | not looked at, as it is out |

Percentages are of one core. Memory is what belongs to the processes alone.

### What got out
A server on this computer waited for requests, and blocks tried pictures, styles, scripts, frames, fetch, WebSocket, a file, and going to another address.
- **Browser and ultralight:** the policy of the page (`LIVE`) stops all but going to another address. In a frame inside a page with `frame-src 'none'`, as in the web app, nothing got out of either.
- **Browser, also:** with a proxy that does not exist (`--proxy-server=127.0.0.1:9 --proxy-bypass-list=<-loopback>`) nothing got out even without a policy. Use both.
- **chawan ignores the policy.** Styles, scripts, pictures and fetch all reached the server. That alone rules it out for blocks of a model.
