# Writing a plugin

A plugin puts buttons on code blocks with a certain label, and can tell the model when to write such blocks.
`plugins/forge` is the example: a block labelled `forgeui.positive` gets "Generate" and "Generate and review".
Start labels with the name of your plugin, so that two plugins for the same kind of work can be on together.

Your own plugins go in `data/plugins/<id>/` (the Plugins view shows the full path); bundled ones are in `plugins/`. The id is the folder's name:
lower-case letters, digits, `-` and `_`. After adding or changing one, press "Look for plugins again".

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
  "Show to the model".
- A plugin that is on has its own section in the settings. `"group": "Prompts"` on a setting puts it under that heading.
- A chat can turn a plugin on or off and change its settings for itself. `run` gets the values that count in that chat.
- Setting types: `text`, `long`, `url`, `number`, `switch`, and `choice` with `options`. The Plugins view builds the form.
- A `number` can have `min`, `max`, `step` and `"whole": true`. With `min`, `max` and `"bar": true` it also gets a bar to drag. Values outside
  the range are refused, so `run` never sees one.

### Commands

`commands` adds entries to the command palette (Ctrl+Shift+P). Like a button, a command runs only when the user picks it.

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

- `job.action` is the button's id, `job.block` has `label` and `text`, `job.settings` has every setting.
- `job.after` holds the plugin's other blocks that follow in the same reply, up to the next one with the same label.
- `Result(note, images, data)`: the note is shown to the user, images are `(bytes, media type)`, and `data` holds facts such as
  `{"Seed": 42}`. Facts and the time taken are shown below the images. The model gets all of it once the result is shared with it.
- Raise `PluginError` for problems worth reading. Other errors are logged and shown as a general failure.
- `run` must be async. Use `asyncio.to_thread` for slow blocking work, or the whole server waits. A job may take an hour.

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
Buttons only appear on finished replies, and only the user can press them. The model cannot start a plugin, also not in a review.
