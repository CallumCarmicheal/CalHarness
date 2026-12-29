# How the interface should look and feel

Drawn from what the user asked for, corrected and praised while CalHarness was built. Quotes are theirs. The rest is a reading of it, so when the user says something else, that counts and belongs here.

## In one paragraph
**Rich in features, calm on the surface.** The chat is the main thing. All around it is quiet, close by, and shows more when it is wanted: on hover, folded open, in the side panel, in a wide window. Nothing gets lost to look tidy: "I do not want you to cut content … I like the current depth it gives with all the options." It should look like one app, feel alive in small ways, and never jump.

## Models for it
- **OpenChamber**: "kind of the wanted end result, in both feature set and style". A warm near-black, chats at the left, the chat in the middle, details at the right, a strip of icons at the far right.
- **Claude**: the bar of what fills the context, folded steps ("Ran 3 commands, read 3 files"), the wiggly line for what is new.
- **LM Studio**: tool calls and thinking in line with the text, the box that asks before a tool runs, sliders beside numbers, long messages that fade out with an arrow.
- **VS Code**: the command palette with its prefixes. **Discord**: `#` and mentions that are alive while typing.
- When something new is built, look first how such programs do it, then make it fit this one.

## Principles
1. **The chat stays in view.** What works *on* the chat stands *beside* it: "it should live in the window where our chats are, not as a fullscreen modal". Where the user and the model work on something together, it is a chat next to the thing, with changes as they happen.
2. **Quiet by default.** Tool calls, thoughts, model names and states are text in line with the rest, not boxes that "stick out a lot". Colour is for what matters: what is running, what is new, what differs, what is dangerous.
3. **Colour has a reason and is explained.** "What the hell gets the color treatment and what doesn't?" Different things look different (thought or its summary, prompt or what is kept out, model or size), always from the theme's own colours. "Flat" was a complaint too.
4. **One click less.** Whole titles can be clicked, not just the small arrow. What is used often is not hidden behind a menu. Remember what was open: a block that is opened again looks as it was left.
5. **One way for one thing.** One button that updates both links, not two. Chosen things look and behave alike everywhere. New parts take the look of the old ones: "it doesn't really fit the vibe of the rest of the app" sends it back.
6. **The user sees what the app does.** Progress with a share, speed and time left, the preview while a picture is made, which chat is at work, what the model was given. "So I can see it in realtime and know what changes it is making."
7. **The user has the last word.** Show the change first, as a diff to accept, reject or ask more for. A way back everywhere: undo, defaults for each section with a question before, "inherits" and "changed here" marked.
8. **Options rather than arguments.** When there are two good looks, both are there ("I like both so having the option would be cool"), with a sensible default. Switches can also be off: animation, summaries, undo.
9. **Danger is kept apart.** Stop and delete stand away from what is pressed often (the user kept hitting "Stop" for "Copy"), and ask before, with a clear red warning when more goes than expected.
10. **Nothing moves by itself.** The page never pulls the reader back, never jumps when something loads above, and never scrolls sideways.
11. **Nice where one arrives, sober where one works.** The first page, the workspaces and "What the model sees" may impress ("wow factor"): a glow, a gentle movement. Real numbers only, never sample data or guesses.
12. **It can be simple.** "Your overcomplicating things." A clear small way beats a clever large one, in the page as in the code.

## Where things go
| What | Where |
|---|---|
| Looking something up, or comparing beside the chat | A view of the right sidebar (`Inspector.tsx`, `VIEWS`) |
| Working on something with the model | A page in place of the chat, or a panel beside it, with the normal chat. Not a window |
| Much to read or many settings | A **wide** window with a list of sections at its side that follows the scrolling, a search, and a button for the whole screen |
| A quick question | A small window or a line in place. Focus on the first field, Enter to go, Esc to leave |
| Something that runs | A slim bar above the message box, with pause and stop |
| Something that waits for the user | In the chat, in the alerts, and as a notification with a sound, once and not in each tab |
| A result, or a question about one | At its place in the chat, or in the message box. Not a popup |
| Actions on a thing | Right-click, or press and hold on a phone, and the same menu behind its three dots. The most used also as icons on hover |
| Commands on the chat | `/name`, with help and completion as it is typed. It is never sent to the model by mistake |
| Everything else to find | The command palette (Ctrl+P, Ctrl+Space) |

- Many entries: groups with a heading that folds ("Folders", "Mounts", "Today"), not coloured boxes around them. Plugins have an entry each, not one heap.
- What makes something new opens on what is there already, then "Add a new one".

## Details the user cares about
- **Icons** in place of words where they explain themselves, always with a tooltip. Our own (`data-hint`), not the browser's. An icon that switches something changes with it, not only its tooltip. Import and export must not look alike.
- **Dropdowns** are ours, never the bare one of the system where there is much to choose. The same for the colour wheel.
- **Numbers** take only numbers. Ranges have a line to drag. Defaults show as such.
- **The slanted switch** (`Slant`) for two or three ways of seeing the same. The user likes it, but not where it takes "a lot more space": then the small `Choice`.
- **Folding** a card folds what is in it, and opening it again brings back what was open. What is folded says in a few words what is in it.
- **Dragging** works where order or place matters, also into each other.
- **Names** people read first, technical ones small and muted beside them or in the tooltip.
- **Long things**: headings and copy buttons stay in view while scrolling, long messages fade out and unfold, lists of many show a few and "View more".
- A head in a visual reply that stays in view while scrolling stops at `top: var(--head)`: 0 in a chat, below the buttons of the block in the side panel, and below the names of the tabs inside tabs.
- **Pictures** side by side, not one in each line. Shown whole, without empty bands. A click opens them large, with what can be done with them. A small picture and its `#` name are two things: the picture opens it, the name goes to where it was made.
- **Space**: enough room inside boxes, edges in line with each other, nothing "cramped", nothing that wraps by accident. A new line on purpose is better than luck with word wrap.
- **Motion** is small and has a purpose: a state that changes, something that opens, light that follows the mouse as an extra. All of it can be switched off.
- **Empty and broken states** say what to do next. An error says what happened, and offers to try again or to be put away.
- **Words**: short, plain and true, as a person would say them. "Compact", not "Make room". No technical names where a plain one is there.

## Sizes
From a phone to an ultrawide screen (32:9). Text keeps a readable width and can be set wider, visual replies and windows may use the room. On a phone nothing takes width for itself: the right strip goes to the top, and windows fill the screen. Light, dark and every theme count, also the user's own colours.

## Surfaces, colours and room
- **Colours only from variables**: `--bg --side --raised --hover --line --text --muted --accent --on-accent --danger --bubble`, and `--k --s --n --f --t --c` from the code theme. Tints with `color-mix(in oklab, var(--accent) 14%, transparent)`. The user changes themes, accent, contrast and radius, so a fixed colour is wrong somewhere.
- **Accent** for one thing: the main button, what is chosen, what is running. One button of a view stands out, the rest are links, icons or plain.
- **One surface**: a border of `--line`, `--raised` on `--bg`. A shadow only for what floats. No box in a box: inside a card a line at the top parts things, not another frame.
- **Corners** from `--radius`: 0.6 to 0.7 of it for controls, 1 for menus, 1.1 to 1.4 for cards and windows, 99px for chips and tags.
- **Text**: `--small` and `--muted` for hints and controls of second rank, weight 600 for headings, `tabular-nums` for numbers.
- **Room**: 6 to 14px between things, times `--gap` in lists. Everything in a card shares one left edge: measure it in the picture.
- **Fields in cards** are flat, with no border until the mouse is there.
- **Movement** takes about 0.15s and respects `prefers-reduced-motion` and the switch for it.

## What is there already
Use these before making anything new. In `web/src`:

| For | Use |
|---|---|
| Button with only an icon, window, question before a loss, copy | `IconButton`, `Dialog` (`wide`), `Confirm`, `CopyButton` in `ui.tsx` |
| Menus, on right-click and behind three dots | `MenuContext` in `ContextMenu.tsx`, `Menu` in `ui.tsx` |
| Settings: section, sub-heading that folds, field, switch | `Group`, `Part`, `Field`, `Switch` in `ui.tsx` |
| One of a few options | `Choice`, `Slant` in `ui.tsx` |
| Text, number, slider | `Slider` in `ui.tsx`, `Input`, `Area`, `NumberBox`, `Dial` in `fields.tsx` |
| Where one is in a long page | `SectionNav.tsx` |
| Differences | `Diff`, `Changed` in `Diff.tsx` |
| Colours, code, icons | `ColourPicker.tsx`, `Editor.tsx`, `icons.tsx` |
| Part that folds and is remembered | `Fold` in `PictureInfo.tsx`. Folded at first on a phone, with a few words of what is in it |
| Tooltip | `data-hint`, or `title`. `data-pictures` shows pictures in it. `data-tip` is the larger one with a heading, as at the message box |
| Looks | `button.primary`, `.danger`, `.link`, `.icon-button`, `.hint`, `.tag`, `.shimmer` in `styles.css` |

- Plugins get the same through `ui.js` (PLUGINS.md), and their CSS uses the same variables. A new view, command or block should be open to plugins where that makes sense.
- All by keyboard, with labels.
- How it looks is mostly left to whoever builds it: "Its up to you how you approach this and make it look good and user friendly." So decide, build it, look at it, improve it, and then show it.

## Before it is called done
1. Look at pictures of it: wide, normal and 390 px, light and dark. Not only at green tests.
2. A long title, a long line of code, very many entries, none at all.
3. Does it look like its neighbours? Are the edges in line?
4. Can it be done with one click less? Does it say what is going on?
5. Is there a way back, and is the dangerous button out of the way?
