# Live HTML in the terminal: what was tried

28 Dec 2026, on Windows 11 and Ubuntu 24.04 (WSL). Nothing of it is built. The blocks are in `tests/live`: a canvas that moves, a form, modern CSS, an SVG chart, a plain page, and
a chart of six values that a model wrote in a chat (`6-stand.html`: Japanese, an emoji, six dropdowns, an SVG drawn by its script).

**Recommendation: the browser that is there already (Edge or Chrome) without a window.** Where there is none, the code stays, with a way to open it.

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

## Safety
A server on this computer waited for requests, and blocks tried pictures, styles, scripts, frames, fetch, WebSocket, a file, and going to another address.
- **Browser and ultralight:** the policy of the page (`LIVE`) stops all but going to another address. In a frame inside a page with `frame-src 'none'`, as in the web app, nothing got out of either.
- **Browser, also:** with a proxy that does not exist (`--proxy-server=127.0.0.1:9 --proxy-bypass-list=<-loopback>`) nothing got out even without a policy. Use both.
- **chawan ignores the policy.** Styles, scripts, pictures and fetch all reached the server. That alone rules it out for blocks of a model.

## The slowest part is ours
Windows Terminal takes 133 Sixel pictures a second at 100 × 30 letters, but making one takes `tui/sixel.py` 230 to 290 ms, so about 4 a second. With 32 colours it is 80 ms, about 12 a second.
At 60 × 18 it is about 90 to 110 ms, and 28 ms with 32 colours. Letters as dots take 2 to 6 ms. So before anything moves smoothly:
- make only the lines of the screen again that changed,
- fewer colours while it moves, all of them once it stands still,
- a faster encoder. Pictures and previews gain from it too.

## How to build it
1. `sixel.py` first, as above.
2. Start the browser with a folder of its own that is deleted afterwards, never the user's profile. Through pipes in place of a port if that works on Windows: with a port any program on the computer can steer it.
3. Load the block by address (`data:`), as putting it into the empty first page ended the browser. Pictures come by `Page.startScreencast`, only when something changed.
4. One browser for all blocks, a tab for each that is on the screen. The last one gone: close it, after a short wait.
5. Going in and out by keyboard as in a visual reply. Keys, text, mouse, dragging and dropdowns all worked.
6. An option to turn it off.

## Not tried
A browser on Linux and macOS, sound, a real chat, SSH, kitty's way. In ultralight a dropdown opened, but choosing by keyboard did not work in the test.
