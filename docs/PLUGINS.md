# Writing a plugin

A plugin puts buttons on code blocks with a certain label, and can tell the model when to write such blocks.
`plugins/forge` is the example: a block labelled `imagegen.positive` gets "Generate into chat" and "Queue in Forge".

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
- A block without `actions` only gets its title. The Forge plugin uses that for `imagegen.negative`.
- Setting types: `text`, `long`, `number`, `switch`, and `choice` with `options`. The Plugins view builds the form.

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
- `Result(note, images)`: the note is shown to the user, images are `(bytes, media type)`. Images appear under the reply and
  the model sees them with the user's next message.
- Raise `PluginError` for problems worth reading. Other errors are logged and shown as a general failure.
- `run` must be async. Use `asyncio.to_thread` for slow blocking work, or the whole server waits. A job may take an hour.

The result is stored in the message's `extras`, so it survives a restart, a branch and an export.
Buttons only appear on finished replies, and only the user can press them. The model cannot start a plugin.
