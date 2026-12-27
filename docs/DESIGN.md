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
11. **It can be simple.** "Your overcomplicating things." A clear small way beats a clever large one, in the page as in the code.

## Where things go
| What | Where |
|---|---|
| Looking something up, or comparing beside the chat | A view of the right sidebar (`Inspector.tsx`, `VIEWS`) |
| Working on something with the model | A page in place of the chat, or a panel beside it, with the normal chat. Not a window |
| Much to read or many settings | A **wide** window with a list of sections at its side that follows the scrolling, a search, and a button for the whole screen |
| A quick question | A small window or a line in place. Focus on the first field, Enter to go, Esc to leave |
| Something that runs | A slim bar above the message box, with pause and stop |
| Something that waits for the user | In the chat, in the alerts, and as a notification with a sound, once and not in each tab |
| Commands on the chat | `/name`, with help and completion as it is typed. It is never sent to the model by mistake |
| Everything else to find | The command palette (Ctrl+P, Ctrl+Shift+P) |

## Details the user cares about
- **Icons** in place of words where they explain themselves, always with a tooltip. Our own tooltip (`data-tip`), not the browser's.
- **Dropdowns** are ours, never the bare one of the system where there is much to choose. The same for the colour wheel.
- **Numbers** take only numbers. Ranges have a line to drag. Defaults show as such.
- **The slanted switch** (`Slant`) for two or three ways of seeing the same. The user likes it, but not where it takes "a lot more space": then the small `Choice`.
- **Long things**: headings and copy buttons stay in view while scrolling, long messages fade out and unfold, lists of many show a few and "View more".
- **Pictures** side by side, not one in each line. A click opens them large, with what can be done with them.
- **Space**: enough room inside boxes, edges in line with each other, nothing "cramped", nothing that wraps by accident. A new line on purpose is better than luck with word wrap.
- **Motion** is small and has a purpose: a state that changes, something that opens, light that follows the mouse as an extra. All of it can be switched off.
- **Empty and broken states** say what to do next. An error says what happened, and offers to try again or to be put away.
- **Words**: short, plain and true, as a person would say them. "Compact", not "Make room". No technical names where a plain one is there.

## Sizes
Wide screens first: the user has 32:9. Text keeps a readable width and can be set wider, visual replies and windows may use the room. On a phone nothing takes width for itself: the right strip goes to the top, and windows fill the screen. Light, dark and every theme count, also the user's own colours.

## Building it
- Use what is there before making anything new. In `ui.tsx`: `Dialog` (with `wide`), `Confirm`, `Menu`, `IconButton`, `CopyButton`, `Group`, `Part`, `Field`, `Switch`, `Choice`, `Slant`, `Slider`. Elsewhere `Diff`, `SectionNav`, `ContextMenu`, `ColourPicker`, `Editor`, and `icons.tsx`.
- Colours, sizes and corners only by the variables of the theme (`--bg`, `--raised`, `--text`, `--muted`, `--line`, `--accent`, `--danger`, `--radius`, `--small`). Never a fixed colour.
- All by keyboard, with labels.
- A new view, command or block should be open to plugins where that makes sense.
- How it looks is mostly left to whoever builds it: "Its up to you how you approach this and make it look good and user friendly." So decide, build it, look at it, improve it, and then show it.

## Before it is called done
1. Look at pictures of it: wide, normal and 390 px, light and dark. Not only at green tests.
2. A long title, a long line of code, very many entries, none at all.
3. Does it look like its neighbours? Are the edges in line?
4. Can it be done with one click less? Does it say what is going on?
5. Is there a way back, and is the dangerous button out of the way?
