# Editing pictures with Forge

"Make that car blue" should change the picture that is there, and not make another one from a new prompt. Asked for on 27 Dec 2026. This is the plan. Nothing of it is built yet, but the request below was tried by hand.
It comes from a brief the user had written, checked against the source of the user's Forge (Neo, commit `a926d8bc`), its API and our own code. Where the two differ, this file counts.

## What the user decided

- The edit keeps the **aspect ratio of the picture**. How large it gets is chosen with the **quality** that is there already.
- **The presets that are there are used**, with their checkpoint, CFG and the rest. A preset gets a switch **Supports edit**, and with it a text box for what the edit model needs, such as `<lora:AnimeEditV2:1>`.
- **The model writes only the instruction.** CalHarness puts the text of that box behind it, on a line of its own:

```
Change the exterior paint of the car to metallic blue.
Keep the original car model, wheels, background, lighting,
reflections and camera angle unchanged.
<lora:AnimeEditV2:1>
```

- Anima first. Qwen-Image-Edit, Klein and others later, without building it again.

## How it works in Forge

An edit model gets the old picture as a **reference**: its latent goes next to the noise in every step. The settings of Forge for this are per model, and off means that a picture is only a start for img2img.

| Model | Setting of Forge | Needs a LoRA | Size of the references |
|---|---|---|---|
| Anima | `anima_do_reference` | yes | **the same as the result**, or it fails |
| Flux.2 Klein | `klein_do_reference` | no | any |
| Qwen-Image-Edit | none: `qwen` and `edit` must be in the path of the file | no | any, Forge makes them 1 megapixel |
| Qwen-Image 2.1 | `qwen21_do_reference` | no | any, 1 megapixel |
| Krea 2 | `krea2_do_reference` | yes | not looked at |
| MOSS-Image | `moss_do_reference`, a choice of methods | yes | not looked at |
| Flux.1 Kontext | none | no | not looked at |

So a kind of model is **one row**: the setting, whether sizes must match, how many references. `kind` of the preset is there already. The rest is the same for all.

**One request, and it is the one we have.** The brief wanted `/sdapi/v1/img2img` with the first picture in `init_images` and the others in the script `ImageStitch Integrated`. But that script also works in `txt2img`, and then takes all of them, in order. That is better for us:

- the request, progress, stopping, seeds and results stay as they are, and there is one list of pictures in place of two;
- **nothing is left behind.** Forge keeps references between requests. ImageStitch clears its own when the next request has none. The picture of `img2img` stays in `ini_latent` when the prompt's cached reading is used again, such as for the same edit with another seed, and then gets into the next picture made with Anima;
- the size of the result does not depend on how `img2img` resizes.

**Tried on the real Forge (27 Dec 2026)** with Nova Asian AM and `AnimeEditV2`, 1024 × 768, one picture of a red car:

- `txt2img` with ImageStitch and `img2img` gave **the same picture, to the pixel**. An ordinary picture right after them was the same as before, to the pixel, and Forge's own settings were as they had been.
- A short "Change the color of the car to blue", 20 steps, no Shift set: half of the car stayed red. The instruction shown at the top, 30 steps, CFG 4, Shift 3: blue nearly all over in three of four tries (both seeds with ER SDE, one of two with Euler a), with small red remains such as a mirror.
  Road, mountains and camera stayed. More than one thing was changed between the two, so which of them helped is not known. The model should name the material and what stays, and "another seed" must be one press.
- About 30 s for 30 steps with a reference, against 11 s for 20 steps without. Not tried: several pictures, photos, other shapes, a running LLM beside it.

**The error with 208 and 168** in the brief: Anima lays references and noise on top of each other, so width and height must be equal. Forge makes references smaller by `reference_max_side` (1024 by default, by area and not by the longest side). We therefore send `reference_max_side: 0` and pictures that already have the size of the result.

**One at a time.** Anima's code only doubles a reference for a batch of one, so `batch_size` must be 1. Several versions go one after another (`n_iter`), which is our "Batches".

**What is sent**, on top of what the preset gives:

```json
{
  "prompt": "<instruction>\n<lora:AnimeEditV2:1>", "width": 1152, "height": 864, "batch_size": 1,
  "alwayson_scripts": {"ImageStitch Integrated": {"args": [true, ["<first picture>", "<second>"]]}, "Dynamic Prompts v2.17.1": {"args": [false]}},
  "override_settings": {"anima_do_reference": true, "reference_max_side": 0, "sd_model_checkpoint": "…", "forge_additional_modules": ["…"]},
  "override_settings_restore_afterwards": true
}
```

- Checkpoint, modules, sampler, steps, CFG and Shift come from the preset. Its positive and negative prompt, hires fix, ADetailer and variation do **not** go along: quality tags are no instruction, and a second pass would repaint what should stay.
- The name of Dynamic Prompts has its version in it, so it is looked up in `/sdapi/v1/script-info`. It is turned off since it would read `{…}` in an instruction.

**Checked first, with a plain sentence when it is missing:** the setting of Forge (`/options`), ImageStitch (`/script-info`) and every `<lora:…>` of the box (`/loras`). Forge leaves out a LoRA it does not know without a word, and the result would then be some other picture. Never fall back to making a new one.

## How it fits into CalHarness

**Presets.** Group "Edit", colour of its own: `edit` (switch, "Supports edit"), and when it is on `edit_suffix` ("Add after the instruction", such as `<lora:AnimeEditV2:1>`), and empty by default `edit_steps` and `edit_cfg` ("As above"). For Anima the box shows the LoRA in grey as an example; it is filled in by the user.
Which preset an edit takes: that of the picture if it supports edit, else the last one used for an edit, else the first that does. If none does, the tool is not offered and the button says where to turn it on.

**Which picture.** Names, as everywhere: `#forge:red-car-1`, `.2` for one of several, `#lib:<id>`. Pictures the user attaches have none yet, so **`#img:3` comes first** (TODO 8k), which is the "small `#` on everything attached" that is planned anyway. The model reads the name before each picture already (`prompt._user_part`).
The server turns a name into a file (`tags.py`), and only for pictures of this chat on the way to this message, or in the Library of whoever wrote. Addresses, paths and data from the model are refused. Nothing named and only one picture in the last messages: that one. Otherwise the user picks, or the model is told to name it.

**The plugin kit** grows by one thing, for any plugin: `Start.pictures` (names) and `Job.pictures` (opened when the job starts). The request that is kept holds the names and addresses, never the picture itself. So "Run it again" works after a restart, and a picture that was deleted says so.

**The tool** `edit_image(instruction, pictures?, title?, same_seed?)`: `pictures` in order, the first is the one to change. "When the model wants to make an image" holds for it too, and the question shows the pictures, the instruction, the preset and the quality.
`generate_image` says today to write the whole prompt again for "make it night". That becomes: a change to a picture that is there is `edit_image`, a new picture or "try again" is `generate_image`. Chats without a preset that supports edit keep the old words.

**In the chat**, a card "Edit" beside the image prompt: small pictures of the sources, the instruction to change by hand, preset, quality with the size it makes, seed, batches, and the same buttons (Generate, and review, Review and Attach, as a reference). Its colour and heading differ from an image prompt.
A button **Edit** at each picture (chat, "Generated", large view, Library) opens the same card without asking the model.

**What came from what.** A result has `from`: the names and addresses of its pictures. It shows as "Edited from" with a small picture that leads there, and the large view shows the original while a button is held down. The Library keeps it in `made`, with the instruction in place of the prompt. A partial picture is marked as today. The original is never changed.

**Sizes.** The shape of the first picture. *Auto (Match Aspect Ratio)* is the default and makes about 1.05 megapixels, so a large photo needs no more memory than others. *Auto (Match Source)* keeps its size, up to 4096 at a side. The qualities of the size list are there too. Further pictures for Klein keep their size between 0.5 and 1.05 megapixels. Width and height in steps of 16, the picture cut by the few pixels that are over. Turned as its EXIF says. Since 27 Dec 2026 a size can be picked too, by the user or the model: then Klein fills the new space and Anima cuts the picture to that shape. For Anima the other pictures are fitted into the same size with a plain border, not stretched and not cut.

## Not taken from the brief

- Presets of their own for editing, denoising, templates and weights: the switch and the box do it.
- A layer of "backends" with discovery and validation classes: a row in a table and one function that builds the request.
- Hashes of pictures: our files never change, their name is random and kept.
- Jobs that go on after a restart of CalHarness: none do today. They go on when the page is closed, and "Run it again" has everything.
- SnapRef and `anima-ref-adapter-neo`: another way with an extension of its own, for several characters. Later, if the way above is not enough. Its settings (CFG 1, 6 steps, about 768) are not those of Anima Edit.

## What to expect of it

From those who tried it: natural language works best, with a few tags if something does not take. 30 steps, CFG 4, Shift 3, ER SDE or Euler a. It understands less than Qwen-Image-Edit, large changes are harder, some seeds fail, and it is **weak at photos**. Two people into one picture may work or not. For photos, Klein or Qwen-Image-Edit are the likely next step; none of them is installed now.

## FLUX.2 Klein

The second row in `EDITS` of `plugins/forge/plugin.py`. Nothing else had to change for it, only what differs is written there:

| | Anima | FLUX.2 Klein 4B |
|---|---|---|
| Setting of Forge | `anima_do_reference` | `klein_do_reference` |
| Other pictures | the same size as the result, with a plain border | any size, each in its own shape |
| LoRA | needs an edit LoRA in the preset | none |
| Usual | 32 steps, CFG 4, Shift 3 | 4 steps, CFG 1, Euler, Beta, Shift 2 |
| Prompt | tags or sentences | flowing sentences, no quality words, no negative prompt |
| Good at | drawn pictures | photos and drawings, up to four pictures |

- It also goes through `txt2img` with ImageStitch, not `img2img` as in the brief. For Anima both gave the same picture to the pixel, and one given to `img2img` can get into pictures that are made later.
- **Both settings are sent with every request**, for new pictures too: false for both, or true for only the one that edits. So it does not matter what is switched on in Forge, and nothing of one model reaches the other. A Forge that does not know them is not told.
- Files: `flux-2-klein-4b-int8-convrot`, text encoder `qwen_3_4b_w4a8`, `flux2-vae`. The user picks them in a preset. Nothing is downloaded, and Forge looks after the memory itself.

**Tried on the real Forge (neo `a926d8bc`, 27 Dec 2026)**, through CalHarness, at 1152 × 896: a red car, then blue, then silver wheels, each 5 to 7 s with Klein. Two pictures into one took 11 s. Anima with its LoRA took 57 s, loading included.
After each of them, also after one that was stopped and made Forge itself fail, its own settings were as before. An ordinary picture made after the edits was the same to the pixel as the one before them.

## Sources

Forge's own code: `backend/diffusion_engine/{base,anima,flux2,qwen,qwen21}.py`, `backend/nn/anima.py`, `backend/misc/image_resize.py`, `extensions-builtin/sd_forge_image_stitch`, `modules/processing.py`, `modules/api/api.py`.
[Anima Edit in Forge Neo](https://note.com/hirorohi03/n/na72233a8d6a4?hl=en), [notes on version 2](https://prompthero.com/ai-models/anima-edit-2650553-download/anima-edit-v20-beta), [AnimaEdit with SnapRef](https://civarchive.com/models/3041608?modelVersionId=3457314), [anima-ref-adapter-neo](https://github.com/LeonWGal/anima-ref-adapter-neo). The page of the LoRA on Civitai could not be read, so its licence is not checked.

## Which picture the user means

After “Give her a scarf”, “Now make her jumper blue” is about the picture with the scarf. The model starts jobs without seeing their results. It took the first picture again, as it thought that the new one was out of reach. The tools in `plugins/forge/plugin.py` lead it to the right one:

- `edit_image` takes `["latest"]`, or `["ask"]` when the model is not sure: the user then picks from the pictures.
- An edit of a picture that was changed since is refused with the id of its newest version, or with `wait_for_picture` while that is still being made. `older: true` goes back on purpose.
- `generate_image` and `edit_image` say the id of the run they queued. `wait_for_picture` waits for the runs it is given, or else for the one queued last, whatever else is in the queue, and gives the ids of the pictures. `view_picture` shows up to four pictures to the model. `last_pictures` lists the newest runs with their instructions.
- Ids: `#forge:scarf-2.1` is the first picture of the second run. The page and the tools always write both numbers, so a further run changes nothing about what was named before. `#forge:scarf-2` is the run itself: while it is being made, or as a short form where it has one picture. Numbers are never given again, also after a picture was deleted. The table `picture_numbers` keeps the highest one of each name in a chat. Runs of the same prompt count as one set, so none of them is newer. A run that made several is refused as a source with the list of its pictures.
- `/forge:gen` and `/forge:edit` show the same cards without the model.

Tried on 27 Dec 2026 with Qwen3.8 27B and Flux.2 Klein 4B: a scarf for a fox, and right after it a summer meadow in place of the snow. The model called `wait_for_picture` and edited the picture with the scarf. That was before the descriptions were rewritten.
