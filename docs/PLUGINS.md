# Writing a plugin

A plugin puts buttons on code blocks with a certain label, and can tell the model when to write such blocks.
`plugins/forge` is the example: a block labelled `forgeui` is shown as a card with a list of presets, and gets "Generate" and "Generate and review".
Start labels with the name of your plugin, so that two plugins for the same kind of work can be on together.

Your own plugins go in `data/plugins/<id>/` (the Plugins view shows the full path); bundled ones are in `plugins/`. The id is the folder's name:
lower-case letters, digits, `-` and `_`, but not `lib` or `kb`. After adding or changing one, press "Look for plugins again".

**A plugin is Python that runs inside the server with your rights.** It is not sandboxed. Nothing is imported until you
turn the plugin on, and the app never downloads plugins.

## plugin.json

```json
{
  "name": "Word count",
  "description": "Counts the words in a block.",
  "prompt": "## Drafts\n\nPut finished drafts in a code block labelled draft.",
  "blocks": [{
    "labels": ["draft"],
    "title": "Draft",
    "actions": [{ "id": "count", "label": "Count words", "running": "Counting", "hint": "Shown under the reply." }]
  }],
  "settings": [{ "key": "limit", "label": "Limit", "type": "number", "default": 500, "hint": "0 means none." }]
}
```

- `prompt` (optional) becomes part of the fixed start of every chat while the plugin is on. Keep it short, since it costs context, and
  turning a plugin on or off makes the model read each chat again.
- A block without `actions` only gets its title. The Forge plugin uses that for `forgeui.negative`.
- `review` in an action is a text for the model. When the job is done, the model gets the result with that text and replies. If the chat
  has moved on, it gets the result with the next message instead. Without `review` only the user sees the result, until they press
  "Show to the model", or tick "The model can see this image" while it is made. `reviews` is the text for several that were started together, which the model gets once, when the last of them is done.
- `"attach": true` in an action puts what is being made in the message box, `"attach": "reference"` only its id in the text (`#yourplugin:name-1`). A message sent meanwhile waits in the queue until it is finished. The name comes from `id` in the `data` of `block.run`, or the title.
- A plugin that is on has its own section in the settings. `"group": "Prompts"` on a setting puts it under that heading.
- A chat can turn a plugin on or off and change its settings for itself. `run` gets the values that count in that chat.
- Setting types: `text`, `long`, `url`, `number`, `switch`, `choice` with `options`, `names` (several names) and `list`. The Plugins view builds the form.
- `names` without `from` are typed. `pattern` is a regular expression that each must match in full, in any case, and `wrong` is what the form says when one does not.
- A `number` can have `min`, `max`, `step` and `"whole": true`. With `min`, `max` and `"bar": true` it also gets a bar to drag. Values outside
  the range are refused, so `run` never sees one.

Every plugin with settings has "Export these settings" and "Import settings…" below them, for another CalHarness. The file has the values of `settings` by their key. What this version of the plugin
does not know, or what does not fit, is left out when it comes in, so keys can come and go.

### Lists in the settings

A setting of the type `list` holds entries the user makes, each with a name and the same fields. The presets of Forge are one.

```json
{ "key": "presets", "label": "Presets", "type": "list", "default": [], "item": "preset", "read": "From a picture", "fields": [
  { "key": "model", "label": "Model", "type": "text", "from": "models", "empty": "As in the program" },
  { "key": "width", "group": "Image", "label": "Width", "type": "number", "min": 64, "max": 4096, "general": "width" },
  { "key": "larger", "label": "Make it larger", "type": "switch" },
  { "key": "by", "label": "By", "type": "number", "min": 1, "max": 4, "when": "larger" }
] }
```

- `job.settings["presets"]` is a list of `{"id", "name", ...}`. **A field the user left empty is missing**, so use `.get`. `general` names the setting whose value is shown as the one that
  counts then, `empty` is a text for the same place. `run` has to do what they say.
- `when` shows a field only while a switch of the same entry is on.
- `usual` of the list gives other values to an entry by a `choice` it made: `"usual": {"kind": {"Flux.1": {"steps": 20}}}`. They are shown as what counts when a field is empty. `only` shows a field for
  some of the options: `"only": {"kind": ["", "Flux.1"]}`, where an empty text is no choice. As with `general`, the plugin has to do it: see `settled` in the Forge plugin.
- `from` offers names. They come from `async def choices(settings) -> dict[str, list[str]]` in plugin.py, here `{"models": [...]}`. Other names can still be typed. It works for ordinary settings of
  the type `text` too. A `PluginError` in there is shown above the list.
- `summary` of the list says what a closed entry shows about itself: `["{model}", "{width} × {height}"]`. A part with an empty field is left out, and a switch gives its label. `"wide": true` gives a
  field a row of its own. A switch with the same label as its group, first in it, becomes the heading of the group.
- `read` adds a button to choose a file. `def read(data: bytes) -> dict` in plugin.py gives back the fields of a new entry. What it puts under `offers`, such as `{"offers": {"positive": "…"}}`, is not filled in: a button below that field does it, and says what its `load` says.
- An ordinary setting can pick an entry of a list: `{"key": "usual", "type": "text", "of": "presets", "with": "edit", "mark": "For edits"}`. It holds the entry's id. `with` offers only entries where that switch is on, and `mark` stands beside the picked one.
- `{"key": "presets_off", "type": "names", "of": "presets", "chat": true, "default": []}` gives each entry a switch. The value has the ids of those that are **off**, so a new entry is on. What that means is up to the plugin.
  `"chat": true` offers a setting only in the settings of a single chat, never for all. It works for every type but `list`.
- An entry can hold a list itself, one level deep, like the detectors of a preset. `by` names the field that stands for the name there.
- `"pick": true` with `from` only lets the user choose from the offered names. `"fold": true` closes a group at first and says how many of its fields are set. On the first of a group of ordinary settings it does the same, and the group is open where a single chat gets its own values. A bar needs `default` to show where it stands.
- `"key": "give_up"` with the type `number` says after how many minutes the app stops waiting for a job of the plugin. 0 waits for as long as it takes. Without it that is one hour.
- `"key": "library_folder"` with the type `text` says where the pictures of the plugin go in the Library, such as `Forge/{chat}-{slug}`. The app fills in `{chat}`, `{slug}`, `{mount}` and `{folder}`. Without it they go in a folder with the id of the plugin.
- `"limit": 256` is the most letters of a `text` or `long`, counted below the box, and `"rows": 12` makes the box of a `long` taller. Both work in lists.
- `colours` of the list gives groups a dot in a colour: `"colours": {"Model": "#a855f7"}`.
- `def upgrade(saved: dict) -> dict` in plugin.py turns settings saved by an older version into those of today. It must leave today's as they are.
- Lists are the same for all chats.

### Components for visual replies

`ui` adds components to the OpenUI toolkit, which the model then uses like `Table` or `Card`. `plugins/forge/ui.js` is the example.

```json
"ui": {
  "script": "ui.js", "style": "ui.css",
  "components": ["Draft"],
  "prompt": "## Drafts\n\nShow drafts with this openui-lang component:\n\nDraft(name: string, text: string)",
  "actions": [{ "id": "count", "label": "Count words" }]
}
```

- `prompt` takes the place of the plugin's ordinary `prompt` in chats where visual replies are on. Write each component as a signature, since arguments go by
  position, and give one short example. The order is the one in `props`.
- `components` lists every name the script defines. A name OpenUI has already is refused. While the plugin is off, a reply that uses one says so.
- `actions` are buttons for your components to offer. They work like those of blocks, also with `review`.
  `"for": "Draft"` says which component one is meant for. `block.actions` has them all, so pick yours.
- `picture` offers something for a picture that is there, at every picture of a chat: `{"view": "crop", "label": "Crop it", "hint": "…"}`. `view` is one of `views`. It is opened with `<picture>#forge:fox-2</picture>` as its text, in a
- `pictures` are further buttons at each finished picture the plugin made, in the chat and in the large view: `[{"id": "finish", "label": "Finish this one", "hint": "…", "icon": "finer", "action": "finish", "unless": ["Hires fix"]}]`. It is not there when the picture has one of the facts in `unless`. With `command`, one that has `shows`, it writes a card with `#forge:fox-2.1` as the text. With `action`, one of `actions` (give that a `for` that is no component, such as `"Picture"`, or it is a button of the cards too), `prepare` gets a job with the `block` and `data` the picture was made with, whatever its card says by now, and `job.of`: `{"data": its facts, "number": which of its run}`. It changes `job.data` as needed. The result appears beside the picture.
  dialog, and what it makes is kept with the reply of that picture.

The script is a plain JavaScript module the page loads without a build, so there is no JSX. It gets a kit and gives back its components:

```js
export default ({ React, h, z, define, Icon, IconButton, CopyButton, Made, useBlock, useSaved, useMenu }) => [define({
  name: "Draft", description: "A draft",
  props: z.object({ name: z.string(), text: z.string() }),
  component: function Draft({ props, renderNode }) {
    const block = useBlock("wordcount");            // The id of your plugin.
    const [text, setText] = useSaved(props.name, props.text);
    return h("div", { className: "wordcount-draft" }, h("textarea", { value: text, onChange: (e) => setText(e.target.value) }),
      h("button", { disabled: block.live, onClick: () => block.run("count", { text, title: props.name, source: props.name, data: {} }) }, "Count"));
  },
})];
```

- `useSaved(name, initial)` is `useState` that is kept with the message. The name must be one of a kind in the block.
- `useFolded(plugin, source)` gives `[folded, setFolded]`, kept in the same way. Give `folded` to `Made` too. With `"folding": "Forge blocks"` in `ui` of plugin.json, the command palette has "Forge blocks: Change visibility", which folds and unfolds all of them in the open chat, and their pictures.
  That is not saved, and a press on a single block counts from then on (`web/src/foldAll.ts`).
- `h(Made, { plugin, source })` shows what this component started: how far it is, the pictures and the facts. Without it that is shown below the reply. With `folded` set while the component is folded, the pictures fold with it. They can be opened alone meanwhile, and once it is unfolded they are as they were before. For that, `Made` has to stay the same element: give it a `key` if other things around it come and go.
- `block.settings` has the values of the settings, and `block.fields` the settings as in plugin.json.
- `views` in `ui` lists labels of code blocks the script shows itself, such as `["forgeui"]`. For that it also exports `view(label, text)`, which gives back openui-lang, or null to leave the block as code. It is
  called again and again while the block is written, so text can be cut off anywhere. This also works in chats without visual replies.
- `block.live` is true while the reply is written. Arguments can be missing or cut off then, so expect that.
- `block.run(action, { text, title, source, data })` calls `run(job)` with `job.block.text`, `job.block.label` as the title, and `job.data`. The user can have
  changed the text, so it need not be in the reply. `block.results(source)` are the jobs that this component started, with their `status`.
- `pictures: ["forge:fox-2", "img:1"]` in `block.run` gives the job pictures of this chat, by their ids. `block.picture(id)` says what an id stands for: `{ tag, label, status, data, images: [{ tag, url }] }`, or undefined.
  `await block.add(file)` adds a picture from the computer to the chat and gives its id.
  `block.pictures()` are all finished ones of the chat to choose from, newest first: `[{ tag, url, label }]`.
- `block.send(text, context, { title, text, source })` shows what the message is about as a quote above it, with the last picture made for `source`. A click on it leads back to the element with
  `data-card` set to that title. The model gets `context`, so put in it what it needs to know of the card.
- `block.send(text, context)` sends a message as the user, `block.compose(text)` only puts it in the message box, `block.settings` are the plugin's settings.
- `await block.save({ key: value })` changes settings of the plugin for all chats, such as a list the user adds to from a component. A list is given whole. It is missing for users who are no administrators, so leave its button out then.
- `await block.think(data, signal)` asks the model of the chat something beside the chat, so nothing of it stands there. It calls `async def think(data, settings, ask) -> dict` in plugin.py, which words the question, calls `await ask(system, text)`
  as often as it needs, and returns what the page gets. `signal` is that of an `AbortController`, to stop it. "Smart" in a Forge card with sets works like that.
- `const menu = useMenu()` opens the app's menu at a right click: `onContextMenu: (e) => menu(e, [{ label, icon, onSelect }, "line", { label, icon, danger: true, onSelect }])`.
- `await block.choices()` gives the lists of `choices` in plugin.py, such as `{ models: [...] }`. It is empty for users who are not admins, and when there are none, so have something else to show.
- `block.earlier("Draft")` gives the same component in earlier replies, newest first, each with `props` and what the user `saved`. Forge marks changes with it.
- A child is drawn with `renderNode(child)`. Refer to its type with `Child.ref` in `props`.
- Class names are shared by the whole page, so start yours with the plugin's id. Use the app's colours: `--text`, `--muted`, `--line`, `--accent`, `--raised`, `--hover`.
- This code runs in the page with all it can do, like plugin.py on the server. Nothing from outside this computer can be loaded.

### Commands

`commands` adds entries to the command palette (Ctrl+Space). Like a button, a command runs only when the user picks it.

```json
"commands": [{ "id": "count", "label": "Count the words of a text", "input": true, "placeholder": "The text to count" }]
```

- With `input` the user is asked for a text first. It starts with what they had marked on the page.
- `hint`, `running` and `review` work as for actions.
- `run(job)` gets it like a button: `job.action` is the command's id and `job.block.text` the text. `job.block.label` is empty.
- The result goes below the last reply, so the chat must end with a finished one.

## plugin.py

```python
from server.plugins import Job, PluginError, Result

async def run(job: Job) -> Result:
    words = len(job.block.text.split())
    if words > job.settings["limit"] > 0:
        raise PluginError(f"{words} words, which is over your limit.")
    return Result(f"{words} words.")
```

- `job.action` is the button's id, `job.block` has `label` and `text`, `job.settings` has every setting. `job.data` is what one of your components sent along; check it, since it comes from the page.
- `job.after` holds the plugin's other blocks that follow in the same reply, up to the next one with the same label.
- `job.pictures` are the pictures that were named for it, in that order, each with `tag`, `label` and `data` (the bytes). The server looks them up, and only among those of the chat, so a name is never a path or an address.
  The result remembers them and says "Edited from". They are not in `job.saved`: one that was deleted meanwhile is an error that says so.
- `Result(note, images, data, sheet)`: `sheet` is optional, one picture with all of them on it, which only the user sees. The note is shown to the user, images are `(bytes, media type)`, and `data` holds facts such as
  `{"Seed": 42}`. Facts and the time taken are shown below the images. The model gets all of it once the result is shared with it.
- `"overview": true` in plugin.json gives what plugins made a view on the right: all of a chat or of the workspace, with how far the running ones are.
- What runs has a "Stop". It cuts `run` off. If there is something to tell the program first, write `"stop": true` in plugin.json: then only `job.stopping` is set, an `asyncio.Event`, and `run` ends itself, by
  raising `Stopped` or with what is finished.
- `job.tell(share=0.4, note="about 12 s left", picture="data:image/jpeg;base64,…")` says how far a long job is. All three are optional. It is kept in memory only.
  But if the job is stopped or fails, the last `picture` stays as one that is not finished. `job.tell(data={"Seed": 42})` gives it its facts, so say them at the start.
- `"one_at_a_time": true` in plugin.json is for a program that does one thing at a time, like Forge. The app then keeps the queue: `run` is only called when the job before is done, and the user can change the order and hold it back.
  If the program is busy with something of somebody else, say so with `job.tell(note="Waiting for Forge", queued=True)`. The time until then does not count as time that the job took.
- `def profile(job) -> tuple[what, rounds]` in plugin.py says what a job is like, for the time it will probably take. `what` is anything that JSON can hold: jobs with the same `what` take about as long. `rounds` is how often it is done in one go,
  such as 4 pictures. Without `profile` nothing is estimated.
- Raise `PluginError` for problems worth reading. Other errors are logged and shown as a general failure.
- `run` must be async. Use `asyncio.to_thread` for slow blocking work, or the whole server waits. A job may take an hour.

### Panels: a card as data
Components in `ui.js` run only in the browser. For the terminal a plugin can describe the same card in Python. Name its code blocks in plugin.json, in small letters: `"panels": {"labels": ["dish"]}`.

```python
from server.plugins import Action, Element, Field, Panel, Pressed, Start, View

def panel(view: View) -> Panel | None:
    people = view.state.get("people", 2)
    return Panel("Soup", f"for {people}", [
        Element("text", view.text),
        Field("number", "people", "People", people, min=1, max=12, whole=True),
    ], [Action("cook", "Cook", main=True)])

def press(view: View, action: str) -> Pressed:
    return Pressed([Start(action, view.text, "Soup", data={"people": view.state.get("people", 2)})])
```

- `panel` runs after every change, on a thread and with a limit of 2 seconds. It only works something out: it starts, asks and writes nothing. `None` leaves the block as code.
- `view.state` has what the user changed, by the names of `useSaved` in ui.js. Use the same names, and a change in one is there in the other. It can also come from the page, so check it.
- `view.measure(tag)` gives width and height of a picture of the chat.
- `press` works out what is made from `view`, and may be async. It returns jobs to start, changes to the card (`None` takes one away), text for the message box, settings to save (administrators only) or a note.
- `as_text=True` for a number that ui.js keeps as text. `part` when several fields are kept together under one name.
- All elements and fields are in `server/panels.py`, with what they are for in TUI-PLUGINS.md. `components` can be named too, but cards in visual replies are not read yet.

### Pages
What belongs to no single message can have a page: `"pages": [{"id": "jars", "label": "Jars", "of": "chat"}]`, where `of` is `chat` or `workspace`.

```python
def page(view: PageView) -> Page | None:
    if not view.path:
        return Page("Jars", body=[Element("rows", rows=[{"id": j, "title": j, "open": True, "actions": [Action("throw", "Throw away", danger=True)]} for j in view.settings["jars"]], empty="No jars yet.")])
    return Page(view.path[0], path=[view.path[0]]) if view.path[0] in view.settings["jars"] else None
```

- `view.path` are the steps below the page and comes from outside. Return `None` for one that is not there. `Page.path` has a name to show for each step.
- `press_page(view, action)` works as `press`. `view.row` is the row it was pressed at, and `Pressed(go=[…])` shows another step.
- Jobs can only be started from a page of a chat, and go below its last reply.

### Numbers in the monitor

A plugin can have a `monitor` function, with or without `run`. It is called about every two seconds while the monitor is open and the plugin is on.

```python
from server.plugins import Look, Reading

def monitor(look: Look) -> Reading:
    return Reading([look.program("Forge", folder=look.settings["folder"])], data={"Waiting": 3}, note="")
```

- `look.program(name, folder=, names=, port=)` finds a program by the folder its files are in, by file names such as `("forge.exe",)`, or by the port of
  this computer it answers at, with everything it started. It gets a line with its VRAM and RAM, and a button that filters for it.
- `data` holds other numbers to show beside it and `note` a remark. Both show also when the program does not run.
- It is an ordinary function on a thread of its own. After 1.5 seconds the monitor goes on without it. It gets the general settings, not those of a chat.
- Let users choose folders in a setting. Never write a path of your own computer into a plugin.

The result is stored in the message's `extras`, so it survives a restart, a branch and an export.
Buttons only work on finished replies, and only the user can press them. The model can only start a plugin through a tool the plugin offers, as below.

### Running again

`def prepare(job: Job) -> dict` is optional. What it returns comes to `run` as `job.saved`, and is kept in the database with the block, `job.data` and the action until the job is finished. If CalHarness or the It can set `job.many`, how many pictures there will be, so that their numbers are in a row also when the next job starts before they are there.
other program closes meanwhile, "Run it again" starts the job with the same `job.saved`. Settle there whatever is left to chance: the Forge plugin puts its whole request with the seeds in it. No secrets: it is stored as it is.

`def prepare_again(job: Job) -> dict` is optional too. It gets the old `job.saved` when a job is run again, and returns what to use now. The Forge plugin gives the request a new id there and remembers the old one, so
that `run` can take back a request that Forge still has.

### Tools for the model

```json
"tools": [{ "name": "make_word", "description": "When to use it", "free": true, "parameters": { "type": "object", "properties": { "word": { "type": "string" } } } }]
```

- `tool(wish: Wish) -> Reply` answers the call. `wish.args` is what the model wrote, so check it. `wish.made` is what this plugin made in the chat so far, and `wish.running` what it is making right now.
- `Reply(text, show, start)`: `text` goes to the model, `show` is a block (label, text) that appears below the call with all its buttons, and `start` is a `Start` that runs one of `ui.actions`, as if the user
  had pressed it.
- `start` can also be a list of `Start`. `{id1}`, `{id2}` … in `text` become their ids, and `{id}` is the first. With the same `"press": {"id": …, "of": how many}` in the `data` of each they count as one: the model reviews them together. `block.run` in ui.js can give `press` in its `data` as well.
- `wish.pictures` are all pictures of the chat. `made` in one is what the Library knows of how it was made: `prompt` and `data`.
- `wish.named` are the ids of the pictures that the user's message names or brings along. They mean exactly these, so do not send the model to a newer version. What was made or started after that message has `since` in `made` and `running`, and `ids` are the ids of its pictures.
- `ask(wish)` is optional and gives the question the user sees first, with controls. What they chose is in `wish.answers`. Without a question the tool runs at once, so ask before anything that costs something. `Ask(…, auto=True)` lets auto-approve answer it in chats that have that on: the controls then count as they stand by default, so each required one needs a default. Leave it out for what only the user can know, such as which picture is meant.
- `"free": true` leaves out the general question of the app, because `ask` has a better one.
- `"looks": true` says that it changes nothing. While "Plan first" is on in a chat, the user is asked about every tool that does not say so.
- `Reply(wait=[id, …])` waits until those results of `wish.running` are finished, and then calls `tool` again. The new `wish.waited` says what came of it, also of what failed. The time limit for tools does not count, and stopping the reply ends only the waiting.
- `Reply(pictures=["img:1"])` lets the model see pictures of the chat. Such a tool has `"vision": true` in plugin.json, so models that cannot see do not get it.
- `lasting(again, chat, always)` gives a control for `ask`: ask again, or not again in this chat or in every chat. `Reply(keep={"direct": "Generate"})` says which settings the last two save. The app checks who may choose them.
- A choice whose label is the id of a picture, such as `#img:2`, shows the picture.
- A command with `"shows": true` puts a block into the chat without asking the model: `/forge:gen a fox` calls `write(wish) -> (label, text)` with the text in `wish.args["text"]` and the ids of the files that came with it in `wish.args["attached"]` (`"files": true` lets it have some). A `PluginError` leaves no message behind.
- `wish.pictures` lists the pictures of the chat, `{"tag", "label", "url"}`, oldest first, also those the user attached. `Start(…, pictures=["img:1"])` starts a job with some of them, and `Ask(…, images=[url])` shows them in the question.
- A long guide can be a file beside plugin.py, such as `guide.md` of Forge: its chapters are read by a tool, or all of them stand in the prompt, as a setting says. Each begins with `<!-- name | what is in it | the models it is for -->`, so a chapter is added without code.
- `def tools(given, settings) -> list` can leave out tools or change their words, and `def told(prompt, settings) -> str` what the model is told about the plugin, both by the settings of the chat. The Forge plugin explains editing only once a preset can.
