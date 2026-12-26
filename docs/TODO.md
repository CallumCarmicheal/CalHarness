# To do

What the user asked for and is not there yet, in the order it will be built. Finished work is in PROGRESS.md.
The full text of older requests is in BRIEF.md and PLAN.md.

## Next

### 1. Message queue
- Type while a reply is running and the message is queued, then sent by itself when the reply is done. As many as wanted.
- **The server keeps and sends the queue**, so it goes on with the browser closed.
- Pause and go on again, without losing messages.
- Each queued message can be edited, removed and moved. Attachments can be added to it and taken away.
- A compact view above the text box, and a larger one in the right sidebar.

### 2. Long pastes as text attachments
- A paste over a certain length becomes an attachment instead of filling the text box, as Claude and ChatGPT do.
- A button on it puts the text back into the message.
- Every attachment has an id that never changes, since compaction and the library below refer to it.

### 3. Command palette (Ctrl+P)
- Opens in place of the browser's print dialog. One search over all settings, chats and the text in them.
- Actions: new chat, switch model or theme, open the monitor, dock the settings, pause the queue, what the model sees,
  export, regenerate the title, stop, continue.
- **An API for plugins to add their own commands**, for example Forge with "Generate an image from this text".
  A command from a plugin follows the same rules as its buttons: it runs only when the user picks it.

## Later

### 4. Compaction
- Old turns are replaced by a shorter version, and the user can see what is simplified and what is kept.
- Attached text is not put through compaction. The model sees that it exists and asks for it when it wants to read it.

### 5. Library of a chat
- All attachments and images of a chat in one place, for the user and for the model.
- After compaction the model still sees a list, like:

      Resources:
        Attached text 123fefecqwdw - <one sentence about it>

- A tool lets the model read one of them by its id. The user will say more about this later.

### 6. More kinds of files
- Upload files and large .txt files as attachments, beyond what fits in a request.

### 7. Users, workspaces, folders and nested chats
- Described in WORKSPACES.md. **Not to be started until the user says so.**
