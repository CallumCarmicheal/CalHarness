# Progress

- [x] Stage 1: server, database, streaming, basic UI
- [x] Stage 2: tree, versions, edit, stop, Continue. Tested against the fake LM Studio.
- [x] Real-model check (`scripts/check_lmstudio.py`): passed, see NOTES.md
- [x] Stage 3: context assembly and its panel, OpenUI rendering, forms, actions, local images. Tested against
  the fake and with the real model (see NOTES.md). Not tried on the real model: UI mode Always, the full prompt.
- [x] Stage 4: MCP servers, tool loop, approvals, tool cards, the Tools dialog, `list_images`, per-chat servers,
  on-demand tools, LM Studio token setting. Tested against `tests/fake_mcp.py` (stdio and HTTP) and with the
  real model. Not tried: the user's own MCP servers, an SSE server, `npx`, `start.sh`.
- [x] Stage 5: search, attachments, export and import, context meter, leaving out old turns, side panel. Images
  and text files also tried on the real model. Not tried there: a chat long enough to need cutting.
- [x] Polish asked for before stage 6 (26 Dec 2026): LM Studio-like look, Appearance page, thinking box, smart titles,
  `view_images`, editing tool results, chat settings beside the chat. Titles and `view_images` also tried on the
  real model. The user plans more polish of their own before stage 6.
- [x] Second polish round (26 Dec 2026), after the user's OpenChamber picture: sidebar on the right (session, chat settings,
  tools, plugins, appearance, settings, visual replies), context breakdown, themes with matching code colours, plugins
  with Forge as the example, quiet tool and thinking lines, new approval prompt. The look, code, chart, approval and
  `imagegen` blocks were tried on the real model. **Forge itself was only tested against `tests/fake_forge.py`.**
- [x] Third polish round (26 Dec 2026): large settings window with search and a list that follows the scrolling, background
  summaries of thoughts and of whole "Worked" sections, one-line steps, right-click menus, "Regenerate smart title".
  Summaries and titles were tried on the real model with "Same model" only, not with a second model.
- [x] Fourth polish round (26 Dec 2026): visual replies keep to the chat's width, sizes for chat and text box, minimal text box,
  model list with search, right-click menus on charts and tables, follow-up suggestions. Titles and suggestions were tried on
  the real model. Not tried there: a model that cannot turn thinking off, and choosing between two models that are really loaded.
- [x] Fifth round, first half (26 Dec 2026): `forgeui.*` blocks with "Generate" and "Generate and review", settings per chat, wider settings
  window with titles that stay in view, new "What the model sees". Forge itself was not running, so this was tried against a stand-in only.
- [x] Library (26 Dec 2026): a file system of the app's own for the user and the model, with versions, search, attached files, deleting that can be undone. Also a
  plan the model keeps above the message box, and the "New" line goes with a click. Both were tried on the real model.
- [x] Knowledge Base (26 Dec 2026): marked folders of the Library that the model searches by sections and opens in parts, also usable for skills.
- [x] Chats that work together (26 Dec 2026): find, ask and send to other chats, and agents that are seen below their chat.
- [x] Loading and unloading models from the app, and variables in the system prompt (26 Dec 2026).
- [x] PDF, Word, Excel and PowerPoint as attachments, and texts of up to 5 million characters (26 Dec 2026).
- [x] Workspaces, folders for chats, folders of this computer, and tools that read, change and run things in them (26 Dec 2026).
- [ ] More refining of the interface with the user, until they like it.
- [x] Stage 6: users and workspaces (26 and 27 Dec 2026). What is left is in TODO.md, section 7.
- [ ] Stage 7. Already done early: `start.bat`, `start.sh`, Host/Origin/CSP checks.
- [x] Sixth round (26 Dec 2026): monitor page, how far the model is with the prompt and the time left, "New" line where the reader stopped,
  spinner for running chats, new first page, a section of settings for each plugin, settings that can move to the sidebar, looks for
  plain messages. What is next is in TODO.md. **Not tried: more than one graphics card, a card that is not from NVIDIA, LM Studio on another computer.**
- [x] Seventh round (26 Dec 2026): message queue on the server, long pastes as files, "Restore defaults" for each part of the appearance
  settings, layout for phones, "New · Seen 3 days ago", the monitor shows only our own requests unless asked,
  a setting for how long a thought must be to get a summary, and number settings that stay in their range, with a bar to drag. Tested against the fake
  LM Studio. **Not tried: a real phone (only a small window), and the queue on the real model.**
- [x] Eighth round (26 Dec 2026): marks beside the chat to jump between messages, switches for servers and single tools (for all chats and for one),
  command palette with VS Code's shortcuts and prefixes and commands from plugins, cost of electricity in the monitor, a card with a recap in the chat list,
  a context meter that moves while a reply is written, a quieter queue button, and requests of other programs set apart in the monitor.
  The recap and the context limit were tried on the real model (see NOTES.md). **Not tried: the rest on the real model, and a real Forge.**
- [x] Ninth round (26 Dec 2026): compaction, grids in visual replies with code inside them, an editor for thoughts and tool calls, VRAM and RAM of each
  program in the monitor with an API for plugins, marks beside the chat that can be pointed at one by one, follow-up questions that look like buttons,
  greetings by the time of day, a limit on the marks, a setting for the thoughts the model gets again (measured in NOTES.md), and panels that step aside in a
  narrow window. Notes and a grid with code were tried on the real model, and the numbers per program with the real LM Studio and Forge.
  **Not run after the last changes: every test that involves Forge, as the user asked.**
- [x] Tenth round (26 Dec 2026): chats of a thousand messages stay light and do not move by themselves, the user's messages are markdown and fold when long,
  stored images go when nothing uses them, tidier thumbnails, "Compact" in place of "Make room". Tested against the fake LM Studio in Edge only.
- [x] Eleventh round (26 Dec 2026): messages can be pinned so that the model always gets them word for word, and the notes can be watched in the sidebar while
  they are written, with the thoughts. Tested against the fake LM Studio in Edge only.
- [x] Twelfth round (26 Dec 2026): prompts with controls for folders outside the list, `ask_user`, a time to answer per tool, a notification and a sound from one
  tab, `.env`, and `publish.bat`. The release was unpacked into an empty folder and started with its own `start.bat`.
- [x] Chats from LM Studio (26 Dec 2026): drop, paste or pick a conversation, choose what comes along, and "Post process" it. The preview of a running
  thought always shows the newest text.
- [x] Slash commands in the message box (26 Dec 2026), from the same list as the command palette, also those of plugins.
- [x] LM Studio's own marks around thoughts are taken out of replies and imported chats, and part the thoughts into blocks.
- [x] What the model does in the background (title, suggestions, recap, summaries) is shown beside the model picker, and can be stopped there.
- [x] Long lines of code wrap. A button on each block, a setting and the command palette turn that off for all blocks.
- [x] `/aside` (or `/btw`): a question on the side that knows the chat but does not become part of it. Shown at the right, only in memory, can be kept as a chat.
- [x] Temporary chats: only in memory, gone when CalHarness closes, marked in the list, can be kept.
- [x] Plugins can add components to the OpenUI toolkit, with their own instructions, buttons and saved values.
- [x] Forge: `ImagePrompt` (tags and phrases to click, weights, ideas, asking for changes, what changed since the last version), `PromptSet` and `PromptMixer`.
      Tested without Forge. The user tests it with Forge.
- [x] Live HTML and SVG that the model writes itself, in a closed frame that looks like part of the chat.
- [x] The compact instructions also name horizontal bar, area, radar and scatter charts, tags and lists of facts.
- [x] Thirteenth round (26 Dec 2026), on what was new: titles and the close button of dialogs stay in view, chats line up with the folders beside them, long names of
      folders end in dots, a change says which line it is at, a changed file shows its path and its lines added and removed, a command shows its output at once,
      and the first page offers only the chats of the open workspace. Looked at in light, dark and a phone's width, against the fake LM Studio only.
- [x] Mounts and folders (26 Dec 2026): two words for two things everywhere. Mounts are boxes with their path, can be opened in the file explorer, and are chosen by going through
      the folders of the computer. Read, write and execute are flags of their own, with a default per mount and a choice per chat below the message box. Each tool, also of MCP
      servers, can be allowed, asked about or off for one chat. "Always allow in this chat" is new where a tool asks. Tested against the fake LM Studio in Edge only.
- [x] Auto-approve (26 Dec 2026), see AUTO-APPROVE.md: fixed rules, then a System One server such as Jev, or else the model, and the user for all the rest. The model was tried on six
      commands, a real Jev was not.
- [x] Folders on request (26 Dec 2026): a chat in no mount starts without access and asks for a folder when it needs one. Dragging stays within a mount, the menu has "Unmount",
      and a slider shows the chats by folders or by last use. Tested against the fake LM Studio in Edge only.
- [x] Users (26 Dec 2026): sign-in, workspaces of their own, sharing of workspaces, folders and chats at three levels, a right for the computer itself, and passwords for
      workspaces. One person without a password notices nothing of it. Tested against the fake LM Studio in Edge only.
- [x] A long chat stays where it is read when a reply arrives (26 Dec 2026). Rounding made the text creep away, and a scroll that was not reported yet could make it jump.
- [x] Changing files (26 Dec 2026): a patch tool, no writing over what the model has not seen, undo (off by default, no copies of files), and `AGENTS.md` of the mount in the prompt.
      A reply is saved far less often while it is written. Tested against the fake LM Studio only.
- [x] The chat list again (26 Dec 2026): each mount is a part of its own that folds, its plus offers a chat or a folder, chats and folders are dragged anywhere, a folder can go with its
      chats, and the card of a chat says in which mount and folder it is.
- [x] Settings sorted anew into Model, Replies, Tools and files, Plugins, Appearance and CalHarness (26 Dec 2026). No image folder is allowed at first.
- [x] Pictures in a mount are listed and looked at without asking (26 Dec 2026). The judge had not been told which folders were open, and so called them outside.
- [x] The flags of a mount are the permission (26 Dec 2026): writing, patching and commands run without a question where the chat has the flag, except deleting, secrets, files that
      programs trust and risky commands. Tested against the fake LM Studio only.
- [x] Smaller things (26 Dec 2026): tips and a shorter model name below the message box, bars for VRAM and memory in the monitor that can be pointed at and picked, and a "New" line that
      needs three minutes away and goes by itself.
- [x] Pictures open over the whole window (26 Dec 2026), with zoom, the others of the message, copying, saving and a follow-up. Live HTML can show pictures of the user's folders, and
      the model is told how. Tested against the fake LM Studio only.
- [x] The Library again (26 Dec 2026): the folder is called Attachments, `list_items` works like ls, items and folders can be put in an order (by the model, by dragging or from the
      menu), and the model writes summaries and tags while nothing else is to do. A button writes what a Knowledge Base is about, and a chat can be forked from the list. Tested
      against the fake LM Studio only.
- [x] Properties of folders and mounts (26 Dec 2026): folders can have access and a system prompt of their own and hand them down, mounts a system prompt. The popup for a chat's access is new.
- [x] More looks (26 Dec 2026): twelve more themes, a theme of one's own, another theme for the dark, and patterns behind the chat. Colours are chosen on a wheel, and the ones the user
      keeps stand beside the accent colours.
- [x] Finding what a chat changes (26 Dec 2026): the list of settings scrolls along with the reader, counts what a chat has of its own beside each section, and a button goes from one to the next.
- [x] Right-click on everything in a visual reply (26 Dec 2026): pies, rings, radar, stacked bars and areas know what is under the pointer, also with more slices than colours, and every other
      part can be copied or asked about. Before, a pie or ring chart whose values were not sorted could name the wrong slice.
- [x] The buttons of long code and long visual replies stay at the top while they scroll by (26 Dec 2026), and going from the code back to the result shows its start.
- [x] A Library for each workspace (26 Dec 2026), private to its owner, also by the address of a file or a picture.
- [x] Appearance again (26 Dec 2026): nine themes at first, a button for the colour wheel, a rainbow accent in four palettes, light that follows the mouse, sub-headings and a bar that says where you are.
- [x] "Send now" in the queue stops the reply and sends that message next (26 Dec 2026).
- [x] Accounts (26 Dec 2026): full name, email and password, kept as bcrypt hashes, a welcome that makes the first user on a new install, and menus to switch users and workspaces.
- [x] Share (26 Dec 2026): links to a chat or a file for anyone, signed-in users or with a password, and export as HTML and PDF. What is hidden is left out by the server.
- [x] Live views open in the side panel or in a tab of their own, below a bar with the chat's name that can be hidden (26 Dec 2026).
- [x] Forge (26 Dec 2026): presets for model, VAE, text encoder, prompts, size, Shift and hires fix, picked at each image prompt; a `forgeui` block with tags; coloured prompts; pictures and progress in the card. ADetailer, types of models, and "Generated" as an overview. Seeds and a stop. Tried on the real Forge with Anima and Illustrious.
- [x] A pass over the settings (26 Dec 2026): Plugins stand after Appearance, "Separate themes for light and dark", one layout for every number with a bar, names in line with their fields, wider hints. A chat's system prompt is compared with that of its folder, mount or workspace. Two more backgrounds, and the light behind the chat also follows over live views and visual blocks.
- [x] Forge again (26 Dec 2026): any number of ADetailer detectors, batches, variation, pictures side by side, cards that fold, "Review and Attach" with a message that waits for its picture, a tool so
      the model can start an image, ids that link the versions of a prompt, and seeds saved beforehand so that a cut off picture can be run again. The card looks like the message box now. Tried on the real
      Forge: detectors, batches, variation and running again. The tool and "Review and Attach" only against the stand-in.
- [x] Settings over the whole window (26 Dec 2026), remembered by the browser.
- [x] Starting again without a new window (26 Dec 2026): Ctrl+R in the terminal, or a button under About.
- [x] Quotes (26 Dec 2026): a message sent from a card or a button shows what it is about, with the last picture made from it, and a click leads back there. Links to a heading of the same text work.
- [x] Pictures in the message box (26 Dec 2026): "Review and Attach" puts the picture in the box while it is made, in place of a window. `#forge:` names one anywhere in the text. Failed ones can be cleared, and self-explanatory buttons of the card are icons.
- [x] Smaller things (26 Dec 2026): tooltips that show at once on every button with only an icon (`web/src/tips.ts`), a click on the title folds an image prompt, detectors and presets can be dragged, and the model writes new ideas for every version of a prompt.
- [x] Generated pictures in the Library (26 Dec 2026): each goes in a folder named after its plugin, such as "Forge", with its prompt as the description, also those from before. A picture can be deleted from its card or from "Generated", which takes it out of the chat, the Library and the disk.
- [x] Open pages load themselves anew after a restart (26 Dec 2026), also after Ctrl+R in the terminal, but not while something in them is not saved (`web/src/restarts.ts`).
- [x] Prompts in ordinary words have colours by what they are about, pictures fold with their card, presets read from a picture bring its negative prompt, and every tooltip in the app is drawn by CalHarness (26 Dec 2026).
- [x] A size such as 960x1680, pasted into the width or height of a plugin's settings, fills both (26 Dec 2026).
- [x] At an image prompt: a size from a list, a quality and a quick hires fix over those of the preset, with their lists in the settings (26 Dec 2026).
- [x] Several pictures from one start have numbers. `#` below them names them all, `#` on one only that, and Forge's grid stands beside them (26 Dec 2026).
- [x] Resting on `#forge:…` shows the picture. A click on its small picture opens it large, one on its words goes to where it was made (26 Dec 2026).
- [x] Guides: the model looks up what the compact visual instructions leave out, by topic, with `guides__read`. Notes of compaction only name what it viewed (26 Dec 2026).
- [x] Image prompts written half in the format of a tool call are read as well (26 Dec 2026).
- [x] An image prompt that becomes another scene gets a new id and title, so the Library names its pictures after it (26 Dec 2026).
- [x] The Library's buttons stay above the list, its search opens from an icon, and it can be refreshed (26 Dec 2026).
- [x] A custom hires fix at an image prompt, and qualities that show the size they make (26 Dec 2026).
- [x] Lists of our own for checkpoints, VAE, upscalers, samplers, schedule types and detectors in the settings of plugins, with search, folders and "Look again" (27 Dec 2026).
- [x] A slash and a word is never sent to the model by accident. `/auto` and `/pin` say what they did.
- [x] A picture that was stopped or failed keeps how far it got (27 Dec 2026): in the Library, marked as not finished, and with a `#forge:` name. The model is told that it is not finished.
- [x] Generated pictures in the Library have their prompt, seed and other details beside them (27 Dec 2026).
- [x] Deleting a message takes only that one. A switch in the dialog, off at first, also deletes its other versions and everything after them, and asks once more (27 Dec 2026).
- [x] Files, folders and Knowledge Bases can be dragged from the Library into the message, or named with `#`. The name follows when they are renamed or moved (27 Dec 2026).
- [x] A preview opened over the whole window follows Forge until the finished picture, and small pictures can be scaled to the screen (27 Dec 2026).
- [x] Pictures that were opened on a folded prompt card stay open when the card unfolds (27 Dec 2026).
- [x] Colours in an image prompt: word by word, whole phrases, green, or none (a setting of Forge, 27 Dec 2026). More words are known.
- [x] Slash commands are only for this chat and what is being written. What belongs to the app is in the command palette, and typing its name after a slash leads there (27 Dec 2026).
- [x] User and workspace at the bottom left with one menu, commands for them in the palette, the list of signed-in browsers, and switching user without a password for those who want it (27 Dec 2026).
- [x] Admin center: users with role, storage, last visit and browsers; administrators can be made and unmade, users switched off, and "Proxy as" shows CalHarness as somebody else, only to read and written down for both (27 Dec 2026).
- [x] Editing pictures with Forge (27 Dec 2026): "make it blue" changes a picture of the chat with Anima or FLUX.2 Klein, from the model, from a button at each picture, or from the large view. The result knows what it was made from, and a held button compares the two. Attached pictures have names, `#img:1`.
- [x] A default preset for new images and one for edits, a description at each preset, and a tool with which the model looks up what they are for. What the model is told about writing prompts depends on the models of the presets (27 Dec 2026).
- [x] Compaction notes are in every export (27 Dec 2026): Markdown, HTML, PDF and shared links show where the chat was compacted, with a switch to leave them out. The JSON file had them already.
- [x] The first workspace of a new account is called "Home" (27 Dec 2026).
- [x] A shared link can be opened to the internet for a while, with a temporary address from Cloudflare. Only that link can be reached (27 Dec 2026). The user uses it for real and says that it works (28 Dec 2026).
- [x] All of CalHarness through a tunnel of your own, with signing in, when `.env` names its address (27 Dec 2026).
- [x] "What the model sees" has kinds of their own, with their own colours, for compaction notes and for what CalHarness adds (27 Dec 2026).
- [x] The monitor finds Forge also when it answers at another port than in the settings, and says so (27 Dec 2026).
- [x] Visual replies: an icon given by its name alone, such as `IconText("star", …)`, is shown and no longer drops the card. The code of a block has a title bar with Copy, and so have the details of a problem (27 Dec 2026).
- [x] Tasks: a view with all work in the background, why each waits, and buttons to start it now, stop it for now, or leave it out. Work of chats that was cut off is written down and goes on by itself, also after a restart (27 Dec 2026).
- [x] Sub-agents: a view with all of a chat, opened from its title bar. In the chat list they fold under a tag with a robot, three at most, with "See all". A shared link, HTML and PDF can hold them too (27 Dec 2026).
- [x] One thought can be summed up by hand, however short it is (27 Dec 2026).
- [x] Alerts: a bell in the top right corner lists the chats that wait for an answer or for a tool to be allowed (27 Dec 2026).
- [x] A new address for a link that is open to the internet. The address is only shown once the internet knows its name, and it is said when only this computer does not find it (27 Dec 2026).
- [x] Exporting a chat opens a dialog: messages, thoughts, tool calls, sub-agents and pictures can be ticked. With pictures it is packed as a ZIP file, which can be imported like the JSON file (27 Dec 2026).
- [x] Imports have the same choices, sub-agents included. Beyond 64 MB only administrators can import, with "Import anyway" (27 Dec 2026).
- [x] "Share your look": the appearance is copied as JSON and pasted elsewhere. CSS in it is only used when that is switched on (27 Dec 2026).
- [x] Forge presets have a knowledge base: a short text (256 letters) that the model always has, and a full guide that it reads with a tool when it needs it (27 Dec 2026).
- [x] Settings of a plugin can be exported to a file and imported in another CalHarness: which parts, and added to one's own or in their place (27 Dec 2026).
- [x] No request is trusted for where it comes from: each needs a session of a user, also on this computer. The first account takes a code from the window of CalHarness. The page that opens at the start can be signed in with a link that works once, for 30 seconds (27 Dec 2026).
- [x] CalHarness can be reached in the network with `CALHARNESS_HOST` (27 Dec 2026).
- [x] No port of its own for a tunnel any more (`CALHARNESS_OUTSIDE` is gone): this computer, the network and a tunnel or proxy use the same port, and only a session counts (27 Dec 2026).
- [x] Whoever gives the password of a shared link is in for a day, counted for each visitor. It ends at once when the link is removed, goes offline or gets another password (27 Dec 2026).
- [x] The Forge settings that count without a preset fold away. They are open under "This chat" and when something in them is looked for (27 Dec 2026).
- [x] The card of an edit lets you add pictures of the chat, take them out and change their order. "Edit" is in "Generated" and the Library too, and the large view can attach or name a picture (27 Dec 2026).
- [x] Workspaces and their passwords (27 Dec 2026): sub-agents drop down from the bar at the right; a wider workspace menu with the last three and a page with all of them; the user menu only has what is of the user; padlocks.
  The last workspace asks for its password when CalHarness opens, and Cancel leads to all workspaces. "Expire password session" after hours or days. Checked at every address without the password, which found four gaps, now closed:
  names in the list of one's shared links, pictures up to 20 seconds after locking, pictures the browser had kept, and pictures from the mounts of a locked workspace.
- [x] Settings as General / Chat, with Defaults / Current under Chat (27 Dec 2026): sliders cut at an angle, nothing about chats in General, searching looks on both sides. A workspace can have a default model, default presets of plugins, and an appearance of its own for each user.
  Picking two pictures for an edit and turning their order was tried on the real Forge with Flux.2 Klein. Not tried there: the same with Anima.
- [x] Edits go on from the latest picture (27 Dec 2026), with tools to wait for one, to look at it and to let the user pick. See IMAGE-EDIT.md.
- [x] Picture ids that always name one picture and are never given twice (27 Dec 2026). See IMAGE-EDIT.md.
- [x] The model can choose the preset of an image card with `<preset>name</preset>` (27 Dec 2026). The guide lists the presets with their descriptions. Before, the card only knew their internal ids.
- [x] Workspaces with a password lock by themselves (27 Dec 2026): when nobody is there, when they are left, when CalHarness is closed. With a notice a minute before, and what was typed is kept on the server. See ARCHITECTURE.md.
- [x] The model is told what “Asking first” is set to, and several open questions no longer share their radio buttons (27 Dec 2026).
- [x] A full prompting guide for Forge (`plugins/forge/guide.md`, from the user's audit), Compact or Full in the settings, with `read_image_guide` to look up a chapter. Anima is no longer described as only for drawings (27 Dec 2026).
- [x] Pictures and Library names are suggested after `/forge:edit` and `/aside` too (27 Dec 2026).
- [x] The model waits for the one picture it names, not for the whole queue, and an edit card takes pictures from the computer (27 Dec 2026).
- [x] Sizes for Flux.2 Klein, also added to saved settings (036), and two automatic sizes for edits (27 Dec 2026).
- [x] `/forge:gen` and `/forge:edit`, the choice to not be asked again about images, and a restart from the command palette (27 Dec 2026).
- [x] Closed (27 Dec 2026): someone with access to the computer, but not an administrator, could open an image folder for every chat in the question of a tool, as the check did not know the form in which the page sends such a choice.
- [x] Strata works like LM Studio (27 Dec 2026): it is recognised at its address, its models can be loaded and unloaded, and the monitor has its speeds. Any other server with the OpenAI API can chat. What a server cannot do is not shown.
- [x] A chat never waits for the pictures of another chat; now also tested (27 Dec 2026).
- [x] The Library says about how many tokens a file or folder takes, and how much of the context of the model in use (27 Dec 2026).
- [x] Made pictures are described from what is seen, in plain sentences. Before, their prompt stood there and kept them from ever being described. It is now with the facts, also for old ones, and can still be searched (27 Dec 2026).
- [x] Each search of the model (Library, Knowledge Base, chats, earlier messages, files) says where a place is from and which tool reads on (27 Dec 2026).
- [x] A tool call that comes as text at the end of a reply is run, with the usual permissions. Strata gives calls of tools on demand that way when the model calls them directly (27 Dec 2026).
- [x] Pictures that were waiting when CalHarness closed: asked once after the start ("Make them now", "Leave them"), or made without asking (a switch under "After a reply"). What Forge still has of the old requests is taken back, so nothing is made twice. Before a restart the app can wait for the pictures (27 Dec 2026).
- [x] Whole files in the chat (27 Dec 2026): any text goes along word for word when the user says so at its chip, and "Keep whole" pins it through every compaction. A Knowledge Base article can go into every chat in full. What does not fit is not sent, and says by how much. A version that was changed in the Library since is offered.
- [x] Sharing (27 Dec 2026): who can open a link and its password are two choices, so signed-in users can be asked for a password too. The copy of a chat can be encrypted with that password. Thinking and tool calls come in batches or one by one; a batch opens or is only its summary, and thinking has levels like tool calls (full, summary, none). The window opens on the links there are; a new one is made beside a live preview, which the server makes just as it makes the copy.
- [x] Memories of one chat, a first version of 8c (27 Dec 2026): the model saves, changes and forgets short notes, and the user sees and changes them under "Session". They survive compaction and go with a branch.
- [x] "Show to the model" below a picture has a crossed-out eye while the model does not get it (27 Dec 2026).
- [x] Shared links end at any date and time, which can be changed later. Encrypted shared chats: pictures are encrypted too, and the browser opens everything, so neither the password nor anything readable goes over the wire (27 Dec 2026).
- [x] HTTPS for the LAN with an authority of its own (`CALHARNESS_HTTPS=1`), and Settings → HTTPS says how a device comes to trust it (27 Dec 2026).
- [x] Random passwords for shared links, and a link that has the password after `#`, which opens without asking (27 Dec 2026).
- [x] Own words for what plugins and MCP servers tell the model: before, after or instead of each text, with earlier versions, a notice when the original changes, and a merge by itself or in a chat (27 Dec 2026).
- [x] The prompt of a picture (27 Dec 2026): every picture that comes into the Library is looked through for what Forge, ComfyUI, NovelAI, InvokeAI and others wrote into it, also hidden in its pixels. It can be searched, and the model has `view_image_with_prompt`.
- [x] The user changes the plan above the message box, or writes one with `/plan`, and the model goes by it (27 Dec 2026).
- [x] Goals (27 Dec 2026): `/goal` keeps a chat at work until it is reached. What the model claims is checked by a question of its own, and turns and minutes are limited.
- [x] The model sets the size of a picture when the user asks for one: exact, a ratio, or a shape such as widescreen. It stands in the size list as its choice and can be changed (27 Dec 2026).
- [x] `/fork-with-edits` (27 Dec 2026): a copy of the chat in which something changes all through it, such as C++ to C#. The model looks through it first, then rewrites it piece by piece by rules the user can change, and each change is taken or left. Plain find and replace too, without a model.
- [x] "All workspaces" in the Library (27 Dec 2026): a folder, with Knowledge Bases, that a user has in each of their workspaces. The model reads it everywhere and asks before it changes something there. A workspace can turn it off.
- [x] The rest of "All workspaces" (27 Dec 2026): copying there and back, a question when a name is taken (merge or keep both), Knowledge Bases that one workspace does not use, and a deleted workspace can leave its Library there.
- [x] Settings of the server and of each user (27 Dec 2026): everyone has their own system prompt, model, limits and so on, and starts with what administrators set for all. In the admin center they say which settings users change, only see or do not see, which models are there, what they are called, and who loads them.
- [x] A chat beside the own words for plugins and MCP servers (27 Dec 2026): the user says what should be different, such as another name everywhere, and the model changes the drafts with tools. All of it can be saved, discarded or taken back at once. Long lines no longer push the window wide.
- [x] Who opened a shared link (27 Dec 2026): the bell and a notification say so, and the link shows visits by day, who and with which browser, wrong passwords and downloads. No network addresses are kept.
- [x] The texts of plugins and servers as a page beside the chats, opened from the Plugins section. The model there compares and merges three versions (the original from back then, the own text, the original now), can undo, and suggests improvements to it (27 Dec 2026).
- [x] A port for shared links alone, for a public reverse proxy of the user's own, with its domain and HTTPS or HTTP in `.env` (27 Dec 2026). The share dialog makes and copies links with that domain.
- [x] Invites and registration (27 Dec 2026): an administrator sends a link that works once and for 48 hours, for a new account or a new password. "People can register themselves" is a switch, off by default.
- [x] Fixed: while a reply was written, scrolling up a little was pulled back to the end (27 Dec 2026).
- [x] An appearance for one device, kept in a cookie of that browser (27 Dec 2026).
- [x] When the model asks another chat something (`chats__ask`), the question is a sub-agent: it can be watched, stopped and gone on with (27 Dec 2026).
- [x] The model can choose a quality as well as a size, for new pictures and for edits, and knows the size and ratio of each preset. Without a choice it stays with the preset and "Recommended" (27 Dec 2026).
- [x] Sets (27 Dec 2026): one call of `generate_image`, or one `forgeui` card, makes several pictures from one prompt, and each set only says what differs. `from` takes the prompt, preset, size and seed of a picture that is there. The card has a tab for each set, makes all, some or only what failed, and shows the pictures side by side. The model reviews them once, together. The calls were tried on the user's Qwen, the making only with a fake Forge.
- [x] Commands in the palette that fold or unfold all Forge blocks of the open chat, or only their pictures (27 Dec 2026). A passing thing: nothing is saved, and a press on a single block counts from then on.
- [x] `CALHARNESS_ENV` names another `.env` file, so CalHarness can run a second time from another folder with data of its own (27 Dec 2026).
- [x] "Allow auto-login" in each user's own account: when it is off, `CALHARNESS_AUTO_LOGIN` does not sign them in (28 Dec 2026).
- [x] Fork with edits has a panel beside the chat: watch it write, say something in between, and accept the changes by message, by text or by word (28 Dec 2026). Only tried with a fake model.
- [x] Escape chooses nothing in the Library. The start lists every address CalHarness can be opened at (28 Dec 2026).
- [x] The start says which program folder, `.env`, data folder and database it uses, and where each setting comes from (28 Dec 2026).
- [x] The settings in `.env` have clearer names and are there once: `CALHARNESS_SHARE_URL` is domain and HTTPS in one, `CALHARNESS_AUTO_LOGIN_USER` takes a number too, `CALHARNESS_HOST` is gone. Older names still count (28 Dec 2026).
- [x] Several edits in one call or one card: one picture changed in several ways, or several pictures in the same way, each from its original (27 Dec 2026). Only tried with a fake Forge and a fake model.
- [x] The commands open with Ctrl+Space, or F1 as before. Browsers take Ctrl+Shift+P for a private window (27 Dec 2026).
- [x] Plain HTTP and HTTPS can listen at different addresses: `CALHARNESS_HTTP_HOST`, `CALHARNESS_HTTPS_HOST` (27 Dec 2026).
- [x] The port for shared links can be HTTPS itself, for a reverse proxy on another computer: `CALHARNESS_SHARE_PROXY_HTTPS` (27 Dec 2026).
- [x] The command palette puts what acts on the open chat first, and says which plugin a fold command is from (27 Dec 2026).
- [x] Sets in a Forge card: take one out by right click, Delete or its bin, and bring it back. "Smart" writes a new one from what should be different in the open one (27 Dec 2026).
- [x] Two pictures large, side by side, zoomed and moved together, with what they were not made with alike (27 Dec 2026).
- [x] At every picture Forge made: "Go on from this one" puts its prompt, preset, size and seed in a new card, and "Finish this one" makes a draft once more with the hires fix (28 Dec 2026). Only tried with a fake Forge.
- [x] Sets of a Forge card can be saved under a name and used with another prompt, and two lists of them combined, each with each. Any card with one prompt or one edit can get sets with its plus (28 Dec 2026).
- [x] A block that cannot be shown says why, and can be tried again without a refresh. One that is slow to draw is no longer called empty after 0.3 seconds. A page that is older than the server says so and offers to refresh (28 Dec 2026).
- [x] Deleting a workspace deletes what is in it: chats and Library each with a choice to delete or move, to any other workspace, and the Library also to "All workspaces". What goes for good is counted and asked once more. Moved chats keep their folders (28 Dec 2026).
- [x] Fork with edits is faster: the app replaces plain words itself, the model gets only the rest, several texts at once and in one conversation, and the bar says how long is left (28 Dec 2026). Only tried with a fake model.
- [x] The Library shows which chats use a file, and cleans up: files that no chat uses, and what is on the disk or in the database without the other (28 Dec 2026). Several files can be chosen with Ctrl and Shift, there and in the Library itself.
- [x] Deleting a chat can take its files along: how many go, how many stay and which chats still use them (28 Dec 2026).
- [x] What is deleted from the Library is gone from the database and the disk at once. The list of deleted items and "Restore" are gone, also for the model, which now always has to ask before it deletes (28 Dec 2026).
- [x] Tried on the real Forge (28 Dec 2026): finishing one draft with the hires fix (same picture, 960 × 1680 to 1216 × 2112), several edits of one picture, and Klein into another shape.
- [x] Pictures of one card count up together, `#forge:red-car-1.1`, `1.2`, `1.3`, also those the user starts there (they were 2.1 and 3.1). A picture the user names is edited as it is, also when there is a newer version (28 Dec 2026).
- [x] Cards of plugins as data, for the terminal: which cards a reply has, changing them and pressing their buttons, with Forge's cards for images, edits and their sets as the first. Both faces start the same job (28 Dec 2026). Only tried against the fake Forge.
- [x] Pages of plugins as data, for the terminal: about a chat or a workspace, with steps, lists and buttons at each line. "Saved sets" of Forge is the first, to use, rename, thin out and delete them (28 Dec 2026).
- [x] Press and hold on a touch screen opens the menus of a right click, larger and beside the finger, with "Mark this text" in messages (28 Dec 2026).
- [x] Large attached files: the model is told only of tools it has, no text falls off the list after a compaction, and a reply that reads more than fits makes notes in the middle and goes on (28 Dec 2026).
- [x] Compressing pictures: a PNG becomes a JPG with its prompt kept, by hand for one, for all from the settings, or by itself after a day (off by default). Its address stays, so every chat, link and Library file goes on with it (28 Dec 2026). Only tried with drawn pictures.
- [x] What is picked in a "mix a prompt" card of Forge always shows in the prompt, also when the model named a place differently from its option or left it out (28 Dec 2026). Before, such a choice did nothing.
- [x] Several Forge prompts in one reply: size, quality, hires, seed and preset are there once for all, with "Generate all", ticks for which ones, and small cards that can have settings of their own (28 Dec 2026).
- [x] In a "mix a prompt" card each option has a colour, at its name, at what is picked and at the words it fills. On a phone the names stand above their choices (28 Dec 2026).
- [x] The mixer fills every place of its prompt, also when the model named it differently, such as {hero} for "Subject". Each option is a band in its colour, pointing at it marks its words, and a click on the words goes to its choices (28 Dec 2026).
- [x] While scrolling, the head of a mixer, the titles of code and the names of OpenUI tabs stay at the top, below each other. Another tab begins at its beginning (28 Dec 2026).
- [x] The settings say under Model server which program was found, what it adds and what is not available with it (28 Dec 2026).
- [x] **All pictures over the page** (28 Dec 2026): of a chat, a workspace or its Library, by day, chat or folder, with a search in names, prompts and settings, and a size to choose. From the Library, from "Generated" and from the command palette.
- [x] All code has one style (28 Dec 2026), the user's for TypeScript and PEP 8 with 120 characters for Python. One command formats and checks it: Prettier, Oxlint, Ruff, and jscpd for code that is there twice. A test keeps it that way. The terminal follows the same rules.
- [x] Code that was there twice brought together (28 Dec 2026): the pickers for models and names, closing what lies over the page, the copy buttons, links to the web, the edge of a panel, the notes in a chat, and in Forge the seed, the preset and the question before a picture.
- [x] Sub-agents are a list in the right sidebar (28 Dec 2026), like the other views there. While the mouse is over their button the last three are shown beside it, and it can be moved onto them. What an agent wrote stands in a coloured box of its own.
- [x] The large view of a picture (28 Dec 2026): how it was made beside it, or from below on a phone, in parts that fold and stay as they were left. "Follow up" is a small button like the others. On a phone: swipe to the next, drag down to close, a tap leaves only the picture, two make it large, and the buttons are at the bottom.
- [x] Cards of plugins as data, for the terminal: which cards a reply has, changing them and pressing their buttons, with Forge's image card (without sets) as the first. Both faces start the same job (28 Dec 2026). Only tried against the fake Forge.
- [x] CalHarness in the terminal, step 1 (28 Dec 2026): `calharness.bat` and `calharness.sh` open a full-screen app over the same API, with chats, replies as they come, approvals and questions, queue, commands and palette, the theme of the page, and options for look, layout and keys. `calharness ask "…"` is for scripts. Tried on Windows and Ubuntu, with the fake model only. See TUI.md.
- [x] CalHarness in the terminal, step 2 (28 Dec 2026): acting on a chosen message, files with `@`, `#`, a path, a drop or the clipboard, drafts kept on the server, plan, goal, notes of a compaction, changed files with undo, what the model sees, and questions on the side. The edge of the terminal has the colour of the app, and the message box the whole width. Tried on Windows and Ubuntu with the fake model. See TUI.md.
- [x] Real pictures in the terminal (28 Dec 2026): in the chat side by side, and large with zoom, saving and the others of the chat. By Sixel or kitty's way, or as coloured blocks where neither works. "What the model sees" has the coloured bar of the page. Sixel seen in Windows Terminal with sample pictures; kitty's way is not tried in a real one. See TUI.md.
- [x] Pages in the terminal (28 Dec 2026): the Library and the generated images in the place of the chat, with a path in the first line whose parts can be clicked, and menus for the right button on messages, pictures, chats and everything on a page. All of it by keyboard alone or by mouse. Tried on Windows and Ubuntu, and the pictures in Windows Terminal, with samples. See TUI.md.
- [x] Cards of plugins in the terminal (28 Dec 2026): a line in the reply, and a page with every field, button and picture, by keyboard alone or by mouse. Forge's cards for images and edits, also with sets, and any plugin with a `panel`. Tried with a Forge that draws samples, on Windows and Ubuntu, not with the real one. Two errors went with it: a second letter after an `@` while files were looked up began the search again without end, and closing could leave an error in the terminal. See TUI.md.
- [x] CalHarness in the terminal, step 3 (28 Dec 2026): mounts and folders in the list, moving, workspaces, all settings for the user and for one chat, plugins with their lists, tool servers and permissions, loading models, sub-agents, tasks, links, people, export and import. By keyboard alone or by mouse. Tried on Windows and Ubuntu with the fake model server; loading models with a real one, a link to the internet and LM Studio's own files are not tried. See TUI.md.
- [x] Pages of plugins in the terminal (28 Dec 2026): rows with their own buttons, steps in the path, of a chat or a workspace, by keyboard alone or by mouse, with Forge's saved sets as the first. Pages with very many rows open quickly now, 1,000 in about 1 second in place of 18. Tried on Windows and Ubuntu with the Forge of the tests, not with the real one. See TUI.md.
- [x] Visual replies in the terminal (28 Dec 2026): a reader for openui-lang in Python, and all 85 components drawn or named: text, tables, charts out of characters, tabs, slides, lists, pictures, forms whose fields are shared with the page, tables that can be changed, and asking the model to fix a broken block. By keyboard alone or by mouse. The reader was compared with that of the page on 12,000 blocks. Tried on Windows and Ubuntu with the fake model server, not with a real model. See TUI-OPENUI.md.
- [x] Cards of plugins stand in the chat in the terminal (28 Dec 2026), open where their code was, in place of a line that led to a page. They can be filled in and pressed right there, by keyboard alone or by mouse, and folded to one line, which is kept. Tried on Windows and Ubuntu with the Forge of the tests, not with the real one. See TUI.md.
- [x] Several prompts and the prompt mixer of Forge in the terminal (28 Dec 2026): a card for each prompt, one above them for all with "Generate all", and a mixer that fills its prompt exactly as the page does, which a test compares. By keyboard alone or by mouse. Tried with a mixer of 18 options and five long prompts, on Windows and Ubuntu, with the Forge of the tests, not with the real one. See TUI.md.
- [x] Pictures in the making in the terminal (28 Dec 2026): how far each is, with its preview, in the chat and on its card, large if wanted, to stop and to make once more, by keyboard alone or by mouse. And another server can be chosen while signing in. Three errors went with it: a right click on a picture in the chat opened the large picture above the menu, and closing a page while it loaded, or a picture while it was drawn, could end the app. Tried on Windows and Ubuntu with the Forge of the tests, not with the real one. See TUI.md.
- [x] Live HTML in the terminal, looked into (28 Dec 2026): ultralight-py, chawan and the installed browser drew the same six blocks. The browser without a window is recommended, and our own Sixel is the slowest part. Nothing is built. See TUI-LIVE.md.
- [x] Live HTML and SVG in the terminal (28 Dec 2026): `html-live` blocks run in the reply with ultralight-py, by keyboard alone or by mouse, also as large as the terminal, with Japanese and emoji. Each has a process of its own, which rests while it cannot be seen, ends 30 seconds later and then takes no memory. On by default, off in `/look`. Our Sixel pictures are made faster, and only lines that changed are sent. Tried on Windows and Ubuntu with the fake model server, and drawn in Windows Terminal itself. See TUI-LIVE.md.
- [x] GIFs and other pictures that move play in the terminal (28 Dec 2026): in visual replies and as large as the terminal, only while they can be seen, to stop and play by keyboard or by mouse, or all still in `/look`. Lines go from frame to frame without being wiped, so nothing flickers, in live HTML neither. Tried on Windows and Ubuntu with GIFs that the tests draw, and in Windows Terminal itself. See TUI.md.
- [x] The lists beside the chat in the terminal (28 Dec 2026): workspaces, search, "Folders" and "Recent", mounts, folders in folders, days and times, sub-agents on a dotted line, the user and the settings, and a second list at the right with the Library, images, sub-agents and tasks. Each part by keyboard alone and by mouse. Several users can stay signed in at one terminal. An error went with it: a session that was kept left an old cookie beside a new one.
- [x] Web search and opening pages (28 Dec 2026): off until it is turned on, a globe for each chat, DuckDuckGo, Exa or the user's own SearXNG, and a guard that lets nothing reach the home network. See WEB-TOOLS.md. **Only tried with the fake model; one real search and three real pages.**
- [x] The server has a title and a public title (28 Dec 2026), linked at first. Whoever is signed in sees the first in the tab of the browser, everybody else the second, there and above the sign-in.
- [x] Submenus in the command palette (28 Dec 2026): the way back stands above the box, an arrow marks what leads further, and switches can be set together before "Apply". The five commands for folding Forge blocks are one now, "Forge blocks: Change visibility".
- [x] A Forge preset from a picture can take over its prompt too (28 Dec 2026): a button below "Positive", as long as the settings are open.
- [x] The same three in the terminal (28 Dec 2026): web search with its settings, `/web` for one chat and the pages as links, the titles of the server, and the prompt of an imported picture. Only tried with a made-up search engine.
- [x] "The model can see this image" can be ticked while a picture is still being made (28 Dec 2026). The model gets it at its next step once it is finished: after a tool call in the same reply, or else with the next message. The eye at a finished picture does the same.
- [x] A picture can be deleted while a reply is being written (28 Dec 2026). It is gone at once, and its file goes when the reply is over.
- [x] Recommended sizes in a Forge preset, such as `544x868 HR`, `3:2` or `portrait` (28 Dec 2026). The model is told them. HR turns on the hires fix with what the preset has for it, which can now be set while it is off there. "Finish this one" uses that too. **Only tried with a fake Forge and the fake model.**
- [x] When the model wants to ask or write to another chat, the question shows the title of that chat as a link, not its id (28 Dec 2026).
- [x] What did not work leaves "Tasks" when it is taken away at the picture, deleted or run again, and each line can be dismissed there, or all (28 Dec 2026).
- [x] Auto-approve says why (28 Dec 2026): a call that stays with the user names the rule and shows the line it found, and the model writes a recommendation beside it, by itself or with a button. What it thought and answered can be read at each call. It may now decide about calls after reading the web and about making pictures, and a model can be allowed to decide about passwords and keys. **Only tried with the fake model.** See AUTO-APPROVE.md.
- [x] The settings tell the original Strata from "Strata Patched", the user's own build with more in its API, and say what each can do (28 Dec 2026).
- [x] A nickname for the model and "Give my name to the model" in the user's account (28 Dec 2026, migration 055). Off at first. The model then reads one sentence in "App basics", with the nickname, or without one the name.
- [x] The same in the terminal (29 Dec 2026): recommendations for risky calls, by itself or as an answer to choose, dismissing what did not work in "Tasks", the nickname, "The model can see" for a picture while it is made and after, recommended sizes in a Forge preset, and the title of the chat the model wants to ask. Two terminals that save who is signed in at the same moment no longer get in each other's way. Only tried with the fake model and a fake Forge.
- [x] "Name to show" beside the checkpoint of a Forge preset (29 Dec 2026): stands in for the name of the file at prompts and in the details of new pictures. The preset itself and the picture file keep the real name.
- [x] The send button in "What the model is told" has its icon from the start (29 Dec 2026), and the status at the bottom left says "Model server" with any program.
- [x] Pictures of a plugin stay in their card when a chat is exported and imported (29 Dec 2026). Before, they came out below it. Four versions of one prompt stand two by two.
- [x] When the model server is not connected, a line above the user says so (29 Dec 2026). For administrators it opens the settings of the model server. Nobody else learns its address, not from errors in chats either.
- [x] SECURITY.md: how to report a security hole, what counts as one and what is known. The README links to it and it is in the zip (29 Dec 2026).
- [x] `calharness start`, `serve` and `stop`, and a server without a window (29 Dec 2026). The terminal starts one by itself, which ends soon after the last terminal and page. `start.bat` is now `start-web.bat`, and `start-terminal.bat` is new. Each sets up what is missing.
- [x] An icon in the tray with Open in the browser, Open the terminal and Exit (29 Dec 2026). Tried on Windows. On Linux only against a stand-in for the desktop over a real D-Bus, not yet on KDE.
- [x] The icon shows the title of the server and every address it is open at (30 Dec 2026): this computer, the network, shared links, each with http or https. "Reload" restarts the server, and builds the page first where its source is there. It asks when a reply, a picture or a temporary chat would be lost.
- [x] The command moved to `bin/`, for PATH (30 Dec 2026), with the names that others use: `calharness` opens the terminal, `calharness --help` shows the help, `calharness serve` (also `start-server`) runs the server in a window that shows what it does, with the title of the server. T opens the terminal there in a new window, B the browser, and closing the window ends it. It fetches nothing for the terminal or the page. `calharness web` (also `start-web`) is the server without a window, with the page.
- [x] The code for the first account is only asked for when it is not known or not right (30 Dec 2026), on the page and in the terminal. The terminal also gets it from a server that runs already.
- [x] The Library can be sorted by date, newest or oldest first (29 Dec 2026). Folders go by the newest file in them. The own order stays as it was. The choice is kept in the browser. In the terminal: O, kept in its options.
- [x] A locked workspace leaves nothing in the browser (29 Dec 2026): only the password and the button of the user are on the page, no list, title or right side. The page loads itself anew, other tabs and live views in their own tab do the same at once, and drafts from before there was a password go over to the server.
- [x] The packages of the terminal are apart, in `requirements-tui.txt`, and installed when it is opened for the first time (29 Dec 2026). A web-only install is 112 MB, one with the terminal 200 MB.
- [x] On Linux and macOS the Cloudflare tunnel ends with CalHarness too when that crashes (29 Dec 2026). Tried on Linux with a stand-in for cloudflared, not on macOS.
- [x] A prompt with `\(` in a visual reply showed every `\n` as it was written (29 Dec 2026). Such strings are put right before they are read, in the page and the terminal (`repaired` in localImages.ts, `_repaired` in tui/openui.py, the same cases for both in `tests/openui_strings.json`). LaTeX and Windows paths stay as they are.
- [x] An option of a `PromptMixer` that is a size or shape, such as "Shape" with "Portrait — 9:16", sets the size of the picture and stays out of the prompt (29 Dec 2026), in the page and the terminal (`sizeOption` in ui.js, `size_option` in mixing.py, held together by a test). The terminal sends the words, and plugin.py finds the size.
- [x] The terminal caught up with the page (29 Dec 2026): a line when the model server is not connected, the Library by date, and the log of LM Studio is only offered where there is one. The list of a folder no longer jumps up when it opens, which could swallow a click.
- [x] The first start in the terminal goes through the same four steps as the page: you, models, look, ready (30 Dec 2026). A theme shows in the whole terminal while one goes through the list, and counts for the page too. Thoughts and tool calls stand two letters in from the text of the chat.
- [x] A hidden list of chats in the terminal comes with `Ctrl+B` as a whole and lies over the chat until something was chosen in it (30 Dec 2026). Before that it was a small menu. The bottom line names the key while the list is hidden.
- [x] Every text box in the terminal has the usual keys for typing: Ctrl+A for everything, undo and redo, by word, cut, copy and paste, clicks for a word or a line, and a menu at the right button (30 Dec 2026). Tried with keys as a test gives them. What each real terminal hands over is not tried.
- [x] Esc goes back and forth between the text box and the chat in the terminal, where the arrows scroll, Enter chooses the message one reads, and typing goes back into the box (30 Dec 2026). `Ctrl+Up` does it during a reply, which Esc stops. How others do it is in TUI.md.
- [x] Memories on four levels: workspace, mount, folder and chat (30 Dec 2026, migration 056). A chat gets its own and all above it, word for word up to 1,000 tokens (a setting), and headlines above that. Each workspace has a switch for each level, and off hides without deleting. The page "Memories" has an editor, and a box in which the user says something in their own words and the model picks the level. The box was tried with the real model, the rest with the fake one.
- [x] Presets of Forge can be turned off in a chat (30 Dec 2026), in its settings under Forge, on the page and in the terminal. The model is not told about them, the user can still pick each by hand. Only tried with the fake model and the fake Forge.
- [x] The tools of a new chat can be chosen before its first message (30 Dec 2026), under "Session" at the right. "Set up this chat" in the chat settings makes the chat at once for everything else, and what was typed stays in the box.
- [x] Preferred language (30 Dec 2026): one or two, for all that the model writes, by user and by chat, and models that always take the second. Tried on the real model
  with made-up texts, one to three times each: replies, descriptions and a title. **Its Welsh has mistakes and it did not turn to English by itself**, which is what the list of models is for.
  The other small tasks (recaps, suggestions, summaries of thoughts, compaction, goals, the judge, the memory box) got the words in tests with the fake model only.
- [x] The prompt of an attached picture (30 Dec 2026): a mark on the picture gives it to the model, off at first, and "Has its prompt" in the list of the Library. Read right from one real file of Forge Neo; what the model
  does with it was only tried with the fake one.
- [x] "Generated" (30 Dec 2026): the picture being made in a large frame, the queue as slim lines, "View all" at the top, and a queue of more than 60 no longer hides the rest. Suggested messages can be selected as text. Tried with the stand-in for Forge.
- [x] A mount, a folder or a chat can keep its memories to itself (30 Dec 2026, migration 057): "Inherit" and "Contribute" in its Properties, which chats have now too, and in the terminal. Only tried with the fake model.
- [x] Pictures of Forge go in a folder of their chat in the Library (30 Dec 2026, migration 058): the setting "Library folder", at first `Forge/{chat}-{slug}`, also with `{mount}` and `{folder}`. Earlier pictures stay where they are. Only tried with the stand-in for Forge.
- [x] The Library says what folders and files take on the drive (30 Dec 2026), beside the tokens, also in the terminal. Both are grey until the limits of the user, 5 and 10 GB and 2 and 10 million tokens at first,
  which are under Settings › Files and can be turned off. In “Generated” the buttons at the top stay while it scrolls.
- [x] "Lock" (30 Dec 2026, migration 059): in the menu of the user, by Alt+L and as a command. All tabs of the browser close until the password is given in one of them, also after a restart of CalHarness, and the
  server refuses everything meanwhile. Replies and pictures go on. Not in the terminal yet.
- [x] The list of chats can be pulled wider, and "Go into" shows a folder or a mount as its top level, with the way back above it (30 Dec 2026). New chats go there. Not in the terminal yet.
- [x] Pictures of Forge are waited for as long as they take (30 Dec 2026): it was one hour with the queue. "Give up on a picture after" in the settings of Forge sets a limit. Only tried with the stand-in for Forge.
- [x] The queue of pictures is ours (30 Dec 2026, migration 060): Forge gets the next picture only when the one before is done. In "Generated" waiting ones can be dragged by a handle or any part of the row, made the next one or put at the end, and held back. Each says when it
  will probably be done, from the last times of pictures with the same model, size, hires fix and detailers, without odd ones. The Library says how long a picture took. Only tried with the stand-in for Forge. Not in the terminal yet, except "Waiting, 2 before it".
- [x] Names with a hyphen in an OpenUI block (30 Dec 2026): `solo-bed = …` was read as a subtraction and the block broke. It is one name now, on the page and in the terminal.
- [x] The order of the queue of pictures and the pause stay over a restart (30 Dec 2026).
- [x] The mark of sub-agents in the list of chats has the indent of the titles, also in folders and mounts, and the sub-agents hang below it (30 Dec 2026).
- [x] "Select all" and "Select none" for a `PromptSet` and for the sets of a card, on the page and in the terminal (30 Dec 2026).
- [x] `stop.bat` and `stop.sh` stop the CalHarness of their own folder, and no other copy (30 Dec 2026).
- [x] The terminal is level with the page again (30 Dec 2026). `/memories` has all levels, their switches, the box "Tell me something to remember", moving, search and what the model gets. "Generated images" says when each picture is done, and what waits is moved, held back and taken out by key or by dragging. `Alt+L` locks this terminal. A new chat gets its tools (`/chat-tools`) and all its settings (`/chat-settings`) before its first message. A picture that was sent has the switch for its prompt.
  Only tried with the fake model and the stand-in for Forge, on Windows and in Ubuntu (WSL).
- [x] Updating (30 Dec 2026): the bell tells administrators of a newer release, "Update" in it and in About, "Update at the next start" (off), going back when the new version does not start, and two lines in `.env` to turn it off. Tried with a real copy of the program and a stand-in for GitHub, and on 31 Dec 2026 with the first real release.
- [x] Which updates count (31 Dec 2026): "Stable" or "Pre-release" in About and in the terminal, for administrators. Before, pre-releases were never found. The default is "Pre-release" until there is a stable release.
- [x] Reasoning effort (30 Dec 2026): levels from the model server where it tells them, else written down for each model in the admin center. Chosen beside the message box, by `/effort` and as a setting, usually high. Off, low, high and extra high also tried on the real patched Strata, with levels written down by hand. Not tried there: `reasoning_options` from the server, and LM Studio.
- [x] Capabilities of a model by hand (30 Dec 2026): in the admin center, under Models, whether it sees images, its context and its reasoning levels, over what the model server tells or leaves out. Only tried with stand-ins for Strata.
- [x] Forge: a button beside "Size" flips width and height, of the preset, the list or a typed size (30 Dec 2026). A switch in the terminal. Not for changing a picture that is there.
- [x] "Select new" beside "Select all" and "Select none" ticks what has no picture yet, none on the way and none that was stopped, on the page and in the terminal (30 Dec 2026).
- [x] What waits says "All done in about 25 minutes (14:35)", on the page and in the terminal (30 Dec 2026).
- [x] The page can be installed as an app (30 Dec 2026): it had no manifest and no PNG icons, so Chrome on Android had "Install app" greyed out. Chromium says it can be installed now. Not tried on a real phone.
- [x] Continue goes on where a reply stopped (30 Dec 2026): it now asks the server to write on inside the last message, and a stopped thought, also one that was edited, is continued and no longer thrown away. Tried on the real Strata. Not tried with LM Studio.
- [x] What a sub-agent asked another chat stands below that agent, a little to the right, in the sidebar and in the list of sub-agents, on the page and in the terminal (30 Dec 2026).
- [x] Sub-agents have a step limit of their own (100) and sum up when they reach it, and those started in one step work side by side, two at once. Both are settings under Limits (30 Dec 2026).
- [x] Sub-agents in the background: the user goes on talking, and the result comes between two steps, with the next message or in a turn of its own. An earlier agent can get another task (30 Dec 2026).
- [x] What the user writes during a reply reaches the model at its next step, and stands there in the reply. A setting sends it after the reply, as before (30 Dec 2026).
- [x] A `#` alone says in one line what each prefix names, and choosing one lists what it has, on the page and in the terminal (30 Dec 2026).
- [x] A middle click, or Ctrl and a click, opens a chat, a sub-agent or a found message in a new tab, and the menu of a chat has it too. A tab out of sight whose chat does nothing gives its connection back, since a browser allows only six (30 Dec 2026).
- [x] Commands in the background: a server or a long build runs on while the chat does. The user and the model can read the output so far and stop it, on the page and in the terminal, and the model is told when it ends (31 Dec 2026).
- [x] Plan first: beside "Ask me" and "Auto-approve", in the page, the terminal and the settings. The model only looks and writes a plan, tools that change something are refused, and nothing starts until the user accepts it. Also tried on the real Strata with made-up files. Not tried with a real tool server (31 Dec 2026).
- [x] Notes of a compaction can be deleted, also those inside a reply, and written anew. They say when a message they tell of was edited or deleted, and the model is told how an edited one reads now. Tried on the real Strata, where eight compactions in a row lost none of 64 facts (31 Dec 2026).
- [x] Notes between two tool calls come earlier, so that a long thought still fits. When the context runs full in the middle of a thought or an answer, the model makes notes and goes on where it was, at most twice in a reply. The second part was also tried on the real Strata with made-up data (31 Dec 2026).
