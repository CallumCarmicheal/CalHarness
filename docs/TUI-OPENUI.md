# Visual replies in the terminal

How openui-lang blocks are shown in `tui/`. Built on 28 Dec 2026.

## The idea
The terminal reads the block itself and builds real controls of its own from it: tabs one can switch, a form one can fill in, tables and charts out of characters. It does not make a picture of the page, which could be neither read, copied nor used by keyboard, and would need a browser.

| File | What it does |
|---|---|
| `tui/openui.py` | The reader: text in, a tree of `Node(name, props)` and a list of problems out. Also where the blocks of a reply are (`split`), a form as words, the rules of its fields. No screen in it |
| `tui/charts.py` | Tables and charts as lines of characters, for any width. No screen in it |
| `tui/visual.py` | The parts on the screen. `Visual` is one block, a method for each component makes its widgets (`_Tabs`, `_Table` …), and each thing that can be used is a `Control` |
| `tui/inside.py` | The keys and the menu inside a block, the windows for its fields, keeping and sending what was filled in |

## The reader
- **Which argument is which** stands in `TABLE`, a copy of what the page knows of its 85 components. The terminal may not import `server/` or read its files. `tests/test_tui_openui.py` compares the names and which are needed with `server/prompts/openui-components.json`, so a new component on the page fails a test here and is not forgotten.
- **While a reply is written**, what is complete is shown and an unfinished end waits. Parts that did not change stay as they are.
- Code between three single quotes, icons by their name alone and paths of local pictures are read as on the page.
- **`$values`, queries, `@` functions and sums are not run.** The block says that only the page in a browser can work them out.
- Texts lose their control characters. Length (200,000 letters), depth (60) and the number of parts (3,000) have limits.
- It was compared with the reader of the page (`@openuidev/lang-core` 1.4.2) on 12,000 blocks, all but a few dozen of them spoilt at random. About 500 use what is not run here and were left out. Of the others 28 differed, those looked at all by senseless damage.

## What each component becomes

| Component | In the terminal | Keys and mouse |
|---|---|---|
| Card, CardHeader, TextContent, MarkDownRenderer, Separator, TagBlock, Callout, CodeBlock | Text, as in the rest of a reply | |
| Table, EntityList | A table with numbers on the right. Without room its columns shrink and their words wrap. Of a long one 10 rows, Enter shows all | C copies, S saves as CSV |
| Tabs | The row of tabs with one page below | ← →, a click |
| Accordion, Steps, ListBlock, FollowUpBlock | A list, with parts that open. A follow-up is sent like a suggestion | ↑ ↓ Enter, a click |
| Carousel | One slide, "2 of 5" | ← →, a click |
| Grid, SnippetCardBlock, StatsCardBlock and other cards | Side by side with room, below each other without | |
| Image, ImageBlock, ImageGallery | Real pictures, as in the chat. Only those of the server and of the folders it may show, never an address from the web: that is a line that opens the browser | Enter or a click for large |
| BarChart, HorizontalBarChart, SingleStackedBarChart | Bars out of eighth blocks (`▏▎▍▌▋▊▉█`), with the numbers beside them | T shows the numbers as a table |
| LineChart, AreaChart, ScatterChart | Braille dots, eight in each cell, with both axes | T as above |
| PieChart, RadialChart, RadarChart | Bars with shares in per cent, as a round shape is hard to read in cells | T as above |
| Form with its fields, Buttons, Button, IconButton | Real fields: text, number, choice, several, switch, date, slider | Enter or a click opens a line to write in or ticks it, ← → change a choice, a day and a slider |
| EditableTable | A table whose cells open a line to type in, with "Save the changes" and "Undo them" below once there are any | ↑ ↓ rows, ← → cells, Enter, a click |
| Anything else, also from plugins | Its texts, with its name in grey | O opens it in the browser |

The colours are those of the theme, for charts the ones the page uses (`chartColours`). With `symbols = "ascii"` bars are `#` and lines are a table.

## Acting on one
- **By keyboard**: `Ctrl+X Tab` goes into the last visual reply, and Tab into that of a chosen message (`Ctrl+X G`). Tab, Shift+Tab, ↑ and ↓ go from part to part, Enter uses it, ← → turn it, M opens the menu, Esc comes back out. What Enter does right there stands below the message box.
- **By mouse**: a click on the part, the right button for the menu.
- **The menu**: what the part can do, the data for a spreadsheet, the text and the code of the block, the chat in the browser.
- **Forms** are kept where the page keeps them (`PUT /api/messages/{id}/form-state`, same block id), so a form begun here goes on there. A password shows as dots and is not kept. A field that is wrong says so when the form is sent, and is chosen.
- **A button** sends what it says with the form as words, as `formText.ts` does, except that fields also count that stand filled in from the start and were not touched. In an older message the block is quoted, so the model knows which one is meant.
- **Links** open only after their address was shown, and only `http`, `https` and `mailto`.
- **A block with mistakes** shows what could be read, a line with what is wrong, and F asks the model to fix it, with the words of the page.
- **`visuals = "line"`** in the options shows each block as one line again.

## Not there
- `pattern` rules of a field: a bad one could stop the app, so they are left to the page.
- Of Forge's `ImagePrompt`, `PromptSet` and `PromptMixer` inside a block: the lists of sizes and qualities, the hires fix, variation, and prompts with sets. A size the model gives exactly is used, a shape such as "portrait" is not, and the card says so. `ImageEdit` inside a block is named only. The server can describe all of it once it takes the parts of a block, see TUI-PLUGINS.md, "Visual replies".
- Pies, rings and radar are bars with their shares, as a round shape is hard to read in cells.
