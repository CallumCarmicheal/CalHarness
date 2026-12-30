# Panels: cards of plugins outside the browser

A proposal of 28 Dec 2026, asked for by the user. **Built so far: panels on messages, with `ImagePrompt` and `ImageEdit` of Forge, also with sets** (`server/panels.py`, `server/cards.py`), and **pages with `rows`**, with "Saved sets" of Forge as the first (`server/pages.py`). Not built: visual replies (`components`). The server side and the Forge plugin are for the chat that works on `main`, drawing it in the terminal for the one that works on `tui`.

## The problem
What a plugin shows is React in `ui.js`. The terminal cannot run that, and it holds rules nobody else has: which size "wide" gives, what the sets change, what goes along with "Generate". The terminal would have to write each plugin again.

## The idea
A plugin can describe its card as **data**, in Python: a `Panel` with texts, pictures, fields and buttons. The program that shows it draws them in its own way. It sends back what was changed and which button was pressed, and nothing else, so no rule of a plugin is ever outside the plugin.

- `ui.js` stays as it is. A panel is a second face of the same card, not a new one for the page.
- **Both faces share what the user changed**: the panel reads and writes the same `form_state` as `useSaved`, under the same names. A prompt changed in the terminal is changed on the page after it loads the chat again.
- No drawing instructions: no colours, columns or keys in cells. A panel says what a thing is.
- A plugin without panels loses nothing. The terminal then shows the text of the block and the buttons of `blocks`, through routes that are there.

## What came out differently
- `Field` has two more things. **`part`**: several fields share one name, whose value is an object, such as `Fox: own hires` with `denoising` and `hires_steps`. They are sent as `{"Fox: own hires": {"denoising": 0.4}}`, and only the parts given change. Name and part together are what is unique.
- **`empty: true`**: `""` can be sent to empty the field, which is not the same as `null`. `null` goes back to what the model wrote. An empty seed means by chance, `null` means the seed in the block.
- `One` has **`scope`** besides `source`. Every extra whose `source` starts with `scope` belongs to this card, also when it was started under another title.
- What is as usual is left out of the JSON: no `hint` means `""`, no `main` means false. A field always has `kind`, `name`, `label` and `value`.
- A number outside `min` and `max` is brought inside. Every other wrong value is a 400 with the reason, and then nothing of that change is kept.
- `panel` may return `None`: then this block is no card, and stands there as code. Forge does that with a block without tags, which has the buttons of `blocks`.
- `press` can start only some of several jobs. Those go on, and `note` says how many were started and why not the rest.
- **Sets**: the first element is `tabs`, whose options have `hint` ("made", "failed", "left out"). The field `Fox: left out` has the sets that are not made with the others. Then comes everything of the open set, whose names start with `Fox, Red bike:`. A folded heading "Combine sets" has two lists, and the button `combine`.
- Ids of buttons can hold a name: `back:Red bike`, `saved:s1`. They come and go with the state, so take them from the last answer.
- `Pressed.state` can be a function of the state as it is by then, for a `press` that took long ("Smart"). `View.may_save` says whether `save` would be allowed, so the button is not even there for others.
- `refine` ("Change something…") gives `send`, which the client sends as the message of the user.
- At most 40 cards of one message.
- `View.pictures` have two more things, `run` (the id of the result a picture belongs to) and `data` (its facts), and `view.measure(tag)` gives width and height. The size of an edit depends on its picture.
- **An edit** (`forgeedit`) has the field `picture` called `Edit: which`: the ids in their order, the first is changed. A client needs a way to change the order. When an id means several pictures there is a `choice` called `Edit: pictures` with that id as its `part`.

- **Pages**: the path of a `PATCH` is in its body too, `{"path": [], "state": {…}}`. The answer to a press also has `go`, the path that `page` belongs to: a step that was deleted is left by itself. `press` on a row sends `row`, and works in a panel as well.
- A page that cannot start something answers 409 with the reason. `ask` is `None` on a page of a workspace, which has no model of its own.
- `PageView` has `measure` and `may_save` as `View` has. Every row needs an id of its own on the page, and there are at most 2,000.

## In plugin.json

```json
"panels": { "labels": ["forgeui", "imagegen", "forgeedit"], "components": ["ImagePrompt", "ImageEdit"] }
```

`labels` are code blocks, also those that a tool or command shows (`data.show`). `components` is for visual replies, see "Later". `describe()` passes `panels` on, so a client knows what there is.

## In plugin.py

```python
from server.plugins import Action, Element, Field, Panel, Pressed, View

def panel(view: View) -> Panel: ...
def press(view: View, action: str) -> Pressed: ...   # may be async
```

**`panel` is a pure function.** It is called when the card is opened and after every change, so it starts nothing, asks no other program and writes nothing. It runs on a thread, with a limit of 2 seconds.

```python
@dataclass
class View:
    label: str                      # Of the block. "" for a component.
    text: str                       # What stands in it, as the model wrote it.
    state: dict[str, Any]           # What the user changed, by the names of `useSaved`: {"Fox: seed": "42"}. Check it, it comes from outside.
    settings: dict[str, Any]        # As they count in this chat.
    pictures: list[dict[str, Any]]  # Of the chat, as in Wish.pictures.
    made: list[dict[str, Any]]      # What this card started, oldest first, also what is running (`status`).
    choices: dict[str, list[str]]   # The last answer of `choices`, or {}. Never waited for.
    component: str = ""
    props: dict[str, Any] = field(default_factory=dict)
    said: str = ""                  # For `press`: what was typed for an action with `asks`.
    ask: Callable[[str, str], Awaitable[str]] | None = None  # For `press`: the model of the chat, beside the chat. The same as in `think`.

@dataclass
class Panel:
    title: str
    about: str = ""                 # One line that stays when the card is folded: "Portrait, 832 × 1216, Anime".
    body: list[Element | Field] = field(default_factory=list)
    actions: list[Action] = field(default_factory=list)
    problem: str = ""               # Why it cannot be used now, such as "There is no preset yet".
```

### What a panel is made of

| `Element` | Fields | For |
|---|---|---|
| `text` | `text`, `label`, `tone`: `""`, `muted`, `bad`, `good`; `marks` | A paragraph. `marks` are `[start, end, kind]` with `added`, `gone`, `name`, `special`, for what a set changed, a `#name` or `(weight:1.2)`. Positions count characters (code points) |
| `facts` | `facts: {name: value}` | Size, seed, preset |
| `pictures` | `pictures: [{tag, label, url}]` | What an edit starts from |
| `tabs` | `name`, `value`, `options: [{value, label, hint, off}]` | The sets of a card. Choosing one is a change like any other, and the next panel shows that set |
| `heading` | `text`, `fold` | What follows belongs to it, up to the next one. `fold`: closed at first |

| `Field` | Values | Also |
|---|---|---|
| `text`, `long` | text | `rows`, `limit`, `placeholder` |
| `number` | number, or None when empty | `min`, `max`, `step`, `whole` |
| `switch` | true or false | |
| `choice`, `choices` | value, or list of values | `options: [{value, label, hint, group}]`, `other` for something of their own |
| `picture` | ids of pictures | `most`. The client offers those of the chat |

Each field has `name` (its key in `state`), `label`, `value` (what counts now), `usual` (what counts while it is empty, to show in grey), `hint`, `off` (why it cannot be changed) and `problem` (what is wrong with what was typed). `Control` of `server/asking.py` has the same kinds and names where it has them, so one form in a client can draw both.

```python
@dataclass
class Action:
    id: str
    label: str
    hint: str = ""
    main: bool = False              # The usual one, at most one.
    more: bool = False              # Only in the menu.
    danger: bool = False
    off: str = ""                   # Why it cannot be pressed.
    asks: str = ""                  # Asks for a line of text first, with this as its label: "Smart" of the sets.
```

### What a press does

```python
@dataclass
class Pressed:
    start: list[Start] = field(default_factory=list)      # As in Reply. The server starts them with `source` set to that of the card.
    state: dict[str, Any] = field(default_factory=dict)   # Changes to the card: a set was added, taken out, brought back. None takes a key away.
    write: str = ""                                       # Goes into the message box: block.compose.
    send: tuple[str, str] | None = None                   # (text, context): block.send.
    save: dict[str, Any] = field(default_factory=dict)    # Settings of the plugin, for administrators only: block.save.
    note: str = ""                                        # Said to the user for a moment.
```

`press` works out by itself what is made, from `view`. The client cannot send a request for Forge, only "generate was pressed". A `PluginError` is shown as it is written. If the client goes away, `press` is cut off as `think` is.

## Routes

| Route | |
|---|---|
| `GET /api/messages/{id}/panels` | `{"panels": [One, …]}`, in the order they stand in the message. `[]` while the reply is written |
| `PATCH /api/messages/{id}/panels/{panel}` `{"state": {name: value}}` | Saves the changes into `form_state` and gives the new `One`. `null` takes a key away. Only the names given change |
| `POST /api/messages/{id}/panels/{panel}/press` `{"action", "said"?}` | 202 `{"started": [{extra, tag, attach}], "write", "send", "note", "panel": One}` |

```json
{ "id": "…", "plugin": "forge", "part": 2, "block": 0, "source": "…", "panel": { "title": "Fox", "body": [], "actions": [] } }
```

- `id` is the one the page uses for the block (`blockId` in `pluginUi.ts`, or `data.show.id`), or shared changes are lost. `part` is the number of the part of the message, `block` which fence of that text (0 for `data.show`), so that a client can put the panel in the place of the code.
- `source` is what the extras of this card have as `source`. The client puts their pictures below the card and not below the reply.
- `form_state` keeps `{"value": …}` around some values. The server takes that off and puts it on, plugins never see it.
- A plugin that fails in `panel` gives a `One` with `"panel": null, "error": "…"`, and the others are there all the same.
- The rights of `POST /messages/{id}/plugin` and of `form_state` count, also those of a locked workspace and of a chat one can only read. `panels` is not in shared links. New routes need their entries in `RULES`.
- `MAX_FORM_STATE` counts after a change too.
- `said` has the limit of `think`. `send` is given back, not sent: the client sends it, so that the queue and the draft work as they do today.

There is **no new event**. The `state` event comes already when extras or the message change, and the terminal asks again then. A change made on the page shows when the card is opened again, as between two tabs today.

What is there already and stays: progress (`GET /messages/{id}/progress`, with `share`, `note` and `picture`), stop, run again, show to the model, delete, the buttons at a finished picture (`ui.pictures`), `/api/media/{name}` for the pictures, and the forms for settings.

## Pages of plugins
Added on 28 Dec 2026, after the terminal got pages in the place of the chat, with the path to them in the first line: "Chat name › Library › Notes". A plugin can have such a page too, "Chat name › Forge › Saved sets". It is for what belongs to no single message. **It comes after panels on messages, and uses the same elements.**

```json
"pages": [{ "id": "sets", "label": "Saved sets", "of": "chat" }]
```

`of` is `"chat"` or `"workspace"`: what the page is about. The label is a command in the client and the first step of the path. `describe()` passes `pages` on.

```python
def page(view: PageView) -> Page: ...                    # pure, as `panel`
def press_page(view: PageView, action: str) -> Pressed: ...  # may be async

@dataclass
class PageView:
    id: str                         # Of plugin.json.
    path: list[str]                 # The steps below it, [] for the page itself: ["fox"].
    state: dict[str, Any]           # What the user changed on this page.
    settings: dict[str, Any]
    pictures: list[dict[str, Any]]  # Of the chat, or [] for a workspace.
    choices: dict[str, list[str]]
    row: str = ""                   # For `press_page`: the row it was pressed on.
    said: str = ""
    ask: Callable[[str, str], Awaitable[str]] | None = None

@dataclass
class Page(Panel):
    path: list[str] = field(default_factory=list)  # The names to show for `PageView.path`, one for each step.
```

One more element, also allowed in a panel:

| `Element` | Fields | For |
|---|---|---|
| `rows` | `rows: [{id, title, about, facts, picture, open, actions}]`, `empty` | A list. `open: true`: choosing the row goes one step further, to `path + [id]`. `actions` are `Action`s for this row, which a client puts into the menu of the right button and gives keys. `picture` is `{tag, label, url}`. `empty` is what stands there without rows |

| Route | |
|---|---|
| `GET /api/chats/{id}/pages/{plugin}/{page}?path=a&path=b`, the same under `/api/workspaces/{id}` | `{"page": Page}`, 404 when there is no such step any more. The client then goes one step back |
| `PATCH` on the same address `{"state": {…}}` | Saves and gives the new page |
| `POST …/press` `{"path", "action", "row"?, "said"?}` | As for a panel. `start` works only on a page of a chat, below its last reply, and is 409 without one |

- `state` of a page needs a place of its own on the server: for each chat or workspace, plugin and page, with the limit of `MAX_FORM_STATE`. It goes with the chat or workspace.
- The path is made of ids of the plugin and comes from outside: at most 8 steps of 200 characters, and the plugin checks that they exist. It is never a path of files.
- `Pressed` gets `go: list[str] | None = None`: the step to show next, such as a set that was just made. `None` stays.
- The rights are those of the chat or the workspace, a locked one gives nothing, and a page is never in a shared link. `RULES` needs the routes.
- The client asks again when it comes back to the page, after a press, and every 10 seconds while it is shown.

Keys, menus and clicks are the client's business. A plugin names actions and never keys, so that everything works by keyboard alone and by mouse without the plugin knowing.

For Forge the first page would be **Saved sets**: `rows` with the sets, one step further what is in a set, and rename, delete and "use in a new card" as actions.

## Forge as the first one
1. **`ImagePrompt` without sets** (`forgeui`, `imagegen`): prompt, negative prompt and its type, preset, size, quality, hires, seed, batches, variation. Buttons: `generate` (main), `review`, `attach`, `refer`. Names of the state as in `ui.js`: `{title}: prompt`, `: negative`, `: type`, `: preset`, `: size`, `: quality`, `: own size`, `: flipped`, `: hires`, `: own hires`, `: seed`, `: batches`, `: batch size`, `: variation`.
2. **`ImageEdit`** (`forgeedit`): instruction, pictures, preset, quality, size, seed, batches.
3. **Sets**: `tabs`, with leave out, take out, bring back, add, generate all, saved sets, "Smart" (`asks`).

`press` can use what is in `plugin.py` already (`wished`, `in_quality`, `picked_hires`, `runs_of`, `edits_of`). What only `ui.js` knows, such as the size of a picked preset, moves to Python, with a test that both give the same `data` for the same card, as `tests/forge_today.json` does for calls.

## Tests on the server
- A small plugin in the tests with one of each element and field, so the shape is checked apart from Forge.
- `PATCH` changes only the given names, and the page reads the same values.
- `press` starts the same job as the button of the page for the same card.
- No panel for another user, a locked workspace, a plugin that is off, or while the reply is written. A `panel` that raises or hangs does not take the others with it.

## Later
- **Visual replies**: components inside openui-lang. The server has no reader for it. The terminal needs one in any case, and would then send `{component, props, source}` to be described. The fields are in `View` from the start.
- **The page drawing panels too**, for plugins without a `ui.js`. Then one Python file is enough for a card everywhere.
