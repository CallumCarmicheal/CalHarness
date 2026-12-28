# Visual replies in the terminal

How openui-lang blocks are to be shown in `tui/`, worked out on 28 Dec 2026. **Nothing of it is built.** Today such a block is one line, and `Ctrl+X O` opens the chat in the browser.

## The idea
The terminal reads the block itself and builds real controls of its own from it: a table that scrolls, tabs one can switch, a form one can fill in. It does not make a picture of the page, which could be neither read, copied nor used by keyboard, and would need a browser.

Two parts, kept apart so that each can be tested alone:
1. **`tui/openui.py`, the reader**: text in, a tree of `Node(name, props)` out, plus a list of problems. No screen in it.
2. **`tui/visual.py`, the drawing**: one small function or widget for each component.

## The reader
The language is small: a statement a line, and strings, numbers, lists, objects, names and `Component(…)` with arguments by position.
- **Which argument is which** comes from `server/prompts/openui-components.json`, which `pnpm prompts` makes from the library of the page (85 components with `params` and `required`). The terminal must not import `server/` or read its files, so it keeps its own copy and a test compares the two. A new component on the page then fails a test here, and is not forgotten.
- **While a reply is written**, everything that is complete is shown, and an unfinished last line waits. A name that is not defined yet leaves its place empty.
- The rules of `localImages.ts` count too: code between three single quotes, paths of local pictures, half addresses.
- What the reader does not know (`$state`, queries, `@` functions) is a problem that is said, never run.
- Texts lose their control characters (`clean`), as everything a model writes. Depth, number of nodes and length have limits, so that a broken block cannot stop the app.

## What each component becomes

| Component | In the terminal | Keys and mouse |
|---|---|---|
| Card, CardHeader, TextContent, MarkDownRenderer, Separator, TagBlock, Callout, CodeBlock | Text, as in the rest of a reply | |
| Table, EntityList | A table with numbers on the right. Wider than the window: columns shrink, then it scrolls sideways | ← → scroll, C copies as CSV |
| Tabs | The row of tabs with one page below | ← →, a click |
| Accordion, Steps, ListBlock, FollowUpBlock | A list, with parts that open. A follow-up is sent like a suggestion | ↑ ↓ Enter, a click |
| Carousel | One slide, "2 of 5" | ← →, a click |
| Grid, SnippetCardBlock, StatsCardBlock and other cards | Side by side with room, below each other without | |
| Image, ImageBlock, ImageGallery | Real pictures, as in the chat. Only those of the server, never an address from the web | Enter or a click for large |
| BarChart, HorizontalBarChart, SingleStackedBarChart | Bars out of eighth blocks (`▏▎▍▌▋▊▉█`), with the numbers beside them | T shows the numbers as a table |
| LineChart, AreaChart, ScatterChart | Braille dots, eight in each cell, with both axes | T as above |
| PieChart, RadialChart, RadarChart | Bars with shares in per cent, as a round shape is hard to read in cells | T as above |
| Form with its fields, Buttons, Button, IconButton | Real fields: text, number, choice, several, switch, date, slider | Tab goes on, Enter sends, a click |
| EditableTable | A table whose cells open a line to type in | Enter, a click |
| Anything else, also from plugins | Its texts, with its name in grey | O opens it in the browser |

The colours are those of the theme, for charts the ones the page uses (`chartColours`). With `symbols = "ascii"` bars are `#` and lines are a table.

## Acting on one
- **By keyboard**: the block is part of the message, so `Ctrl+X G` chooses the message and Enter on it goes into the block. Tab and Shift+Tab go from control to control, Esc comes back out. The message box never loses a key by itself.
- **By mouse**: a click on the control. The right button opens a menu: copy, copy as CSV, as a table, code of the block, open in the browser.
- **Forms** keep what was typed where the page keeps it (`PUT /api/messages/{id}/form-state`, with the same block id), so a form begun here goes on there. A button sends the same text as `describeForm` in `formText.ts`. Password fields are never sent to `form-state` by the terminal, and are shown as dots.
- **Links** open only after their address was shown.
- **A block with mistakes** shows what could be read, a line with what is wrong, and F asks the model to fix it, with the words of the page.

## Components of plugins
`ImagePrompt` and `ImageEdit` stand inside such blocks. The reader gives their name and props, and they are drawn as panels (TUI-PLUGINS.md, "Visual replies").

## Order
1. The reader with its tests: the examples of `openui-guides.json`, which the page checks too, and broken and half-written blocks.
2. Text, tables, lists, tabs, accordion, steps, pictures. Most replies need no more.
3. Forms and buttons.
4. Charts.
5. The rest, one by one, whenever one is missed.
