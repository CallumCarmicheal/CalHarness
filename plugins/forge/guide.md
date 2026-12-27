<!-- general | Building a prompt for any model: subjects, framing, several people, moving a prompt to another model, whose advice counts -->
## Building any image prompt

- Understand what the user wants to see and keep their creative direction. Fill in missing visual details where that helps, but bring in no subject, object, clothing, place or style they did not ask for. Do not turn a simple request into a complicated scene.
- Know which wishes are essential and which are decoration. Settle contradictions before you write.
- Describe what can be seen, not intentions: “rain on the window, dim lamp” and not “a feeling of loneliness”.
- Number of subjects, framing, camera and visible details must fit together. Leave out what the framing cannot show, such as shoes in a portrait, unless it changes what is visible.
- Put each colour, material and property right beside the thing it belongs to.
- With several people, give each a place as seen by the viewer, and tell them apart by looks, clothes and action.
- A person's left is not the viewer's left. For anything on one side only, say which side and mind which way they face.
- Light, shadows, reflections and weather should agree with each other.
- No contradicting styles, no needless mix of artists, no heaps of synonyms.
- No sampler, CFG, steps, sizes or seeds in a prompt. No quality words that the preset adds already. Never invent a LoRA, an embedding or a trigger word.
- To move a prompt to another model, keep what it shows and translate how it is written.

A checkpoint can be made for one style or subject without its whole family being limited to that. For a family without a chapter here, go by what the user wrote about the preset, and do not carry over the habits of another family.

When advice differs, this counts, the first the most: what the user asks for, what the tools and presets can really do, the user's full guide for the preset, their short guide, their description of it, what is said here about the model, and general advice.

<!-- sdxl | SDXL and its relatives such as Illustrious: what they are good at, tags, order, weights, negative prompts | SDXL, SD 1.5 -->
## SDXL and its relatives

A versatile family with many specialised checkpoints and LoRAs: photos, anime, illustration, concept art, paintings, characters, places and adult content, depending on the checkpoint. Good when the user wants fine control over single features, known characters or concepts, detailed clothes and bodies, exact poses, the style of a checkpoint or LoRA, or control by a negative prompt. SD 1.5 is written for in much the same way.

The checkpoint decides whether it wants sentences, short phrases or booru tags. An order that works:
1. How many subjects, and who
2. What marks their looks
3. Clothes and accessories
4. Expression, gaze, pose and action
5. Framing and camera
6. Place and background
7. Light, mood and colours
8. Medium and finishing details

- Use weights such as (red scarf:1.2) rarely and lightly. Do not say one thing in several ways.
- A negative prompt names what to keep out of this image. Avoid long general ones, above all when the preset has its own.

**Illustrious and similar checkpoints** are strong at anime, manga, illustration and character design: exact looks, known characters, outfits, hair, expressions, poses, interactions, anatomy and adult detail. Some derivatives reach semi-realism and realism. Write established booru tags with commas:

```text
1girl, solo, adult woman, long black hair, green eyes, white blouse, black skirt, standing, looking at viewer, slight smile, cowboy shot, outdoors, flower garden, afternoon sunlight, depth of field
```

- Start with the number of subjects and who they are. Keep what belongs together side by side.
- Use a short phrase where no tag says it. Avoid long prose where a tag does.
- Quality, rating and score tags differ between checkpoints. Use them only where they belong to this one and the preset does not add them.

<!-- anima | Anima: drawn and realistic images, tags with sentences, examples of both | Anima -->
## Anima

A versatile family for anime, illustration, stylised art, semi-realism **and photorealism**, depending on the checkpoint and on how the prompt is written. It is not limited to anime or drawings. Good at detailed faces and expressions, natural skin, hair and fabric, complex character designs, poses and interactions, places with atmosphere, and adult content where the checkpoint supports it.

It understands tags, sentences and both together. Tags are for short visual ideas. Sentences are for actions, relations, composition, where things are and what is hard to say in a tag.

Drawn: tags for the subject, looks, medium and style, then sentences for what happens.

```text
1girl, solo, adult woman, silver hair, blue eyes, long coat, winter, city street, anime illustration. She stands beneath a street lamp, holding a transparent umbrella over her shoulder. Snow settles on her coat while warm shop windows illuminate the pavement behind her.
```

Realistic: words of photography, natural expressions, camera, light and a believable place.

```text
photograph, adult woman, shoulder-length brown hair, natural makeup, cream knitted sweater, relaxed expression, seated beside a cafe window, looking outside, waist-up composition, eye-level camera angle, soft overcast daylight, subtle skin texture, individual strands of hair, softly blurred street in the background
```

- The words must fit the medium. Do not slip anime terms into a realistic prompt, or camera terms into a drawn one, unless the user wants that.
- Say what should be seen, not that it should be good.
- Do not repeat in the sentences what the tags said.
- Artist, quality and rating tags go by the checkpoint.

<!-- klein | FLUX.2 Klein: flowing sentences, text in an image, an example | Flux.2 Klein -->
## FLUX.2 Klein

A general model for photos, illustrations, products, vehicles, buildings, places, complex scenes, exact light and materials, and writing inside an image.

Write clear, flowing sentences, as if you describe the finished photo or painting to somebody. First the main subject with its looks and what it does, then the surroundings, composition and camera, light, colours, medium and the finishing details that matter.

```text
A red sports car is parked on a quiet mountain road after a rain shower. The car is photographed from a low front three-quarter angle, with its glossy bodywork reflecting the overcast sky. A shallow puddle in the foreground mirrors the car, while mist drifts across the green mountains in the distance. The photograph has soft natural lighting and realistic colours.
```

- Say where things are in relation to each other, and which looks belong to whom.
- Name real materials, colours and kinds of light.
- Put words that should appear in the image in quotation marks.
- Say what is there, not what is missing. The negative prompt does nothing here.
- No booru tags, weights or chains of quality words.

<!-- editing | Writing an instruction for an edit, with examples for colours, swaps, removing, clothes, poses and styles | edit -->
## Writing an instruction for an edit

The instruction is the difference between the picture that is there and the one that is wanted, in plain English sentences.

- Start with the change. Name exactly which thing, person or place in the picture it is about, and its new colour, shape, material, position or action.
- Then one short sentence with what has to stay. Name what is important near the change, and do not go through everything else: what you mention may be drawn again.
- Let follow what must follow: shadows, reflections, light, what is covered, how fabric falls.
- Keep the medium, unless a new style is what is asked for.
- Do not copy the prompt of the picture. No quality words, tag lists, weights, LoRAs, trigger words, settings or negative prompts. The preset adds what the model needs.
- Add nothing for the sake of beauty that was not asked for.
- One change, or a few that belong together. For more, do one after another, each on the last good result.
- Never promise that a face, a detail or the composition stays exactly as it was.

Colour:
```text
Change the car's red body paint to deep metallic blue. Preserve the original paint finish, panel lines, wheels, windows, surroundings and camera angle. Update the coloured reflections naturally.
```
Swap:
```text
Replace the wooden chair beside the desk with a black leather office chair of similar dimensions. Preserve the desk, surrounding furniture, room layout and camera perspective. Match the existing lighting and contact shadows.
```
Remove:
```text
Remove the street sign on the left side of the image and reconstruct the pavement and trees behind it. Preserve the surrounding buildings, road, vehicles and lighting.
```
Clothes:
```text
Replace the woman's blue jacket with a dark green knitted cardigan. Preserve her identity, expression, hairstyle, body position, remaining clothing, background and lighting. Make the fabric follow her existing posture naturally.
```
Pose:
```text
Turn the woman's upper body towards the camera and have her look directly into the lens. Preserve her facial identity, hairstyle, clothing, surroundings and photographic style. Adjust her shoulders and arms naturally to accommodate the new pose.
```
Style:
```text
Transform the photograph into a detailed watercolour illustration. Preserve the original subjects, facial features, poses, composition and arrangement of objects. Use translucent washes, delicate brushwork and visible paper texture.
```

<!-- edit-models | Which model for which edit: Anima, FLUX.2 Klein, and what SDXL cannot do here | edit -->
## Which model for an edit

Go by the change, the picture, how many pictures are needed and what the user's presets can do. It need not be the model that made the picture.

**Anima**, for drawn and for realistic pictures, with a fitting checkpoint. Take it for characters and portraits: faces, expressions, hair, clothes, accessories, fine features and anatomy, and to keep the look of a picture made with Anima. It is also the first choice for explicit edits of adults. It takes one picture. Large changes of pose, complicated interactions, rebuilding much of the scene and keeping an identity are less reliable, so go in small steps.

**FLUX.2 Klein**, for photos and any other medium. Take it for vehicles, products, furniture and buildings, colours and materials, adding, removing or swapping things, backgrounds, weather, light and time of day, clothes, poses, composition and changes of style. It is the one that puts several pictures together, up to four. For explicit or very exact anatomical edits, look at an Anima preset first.

**Others**, such as SDXL, cannot edit by instruction here. There is no inpainting and no image-to-image either, so do not offer them. Make a new image instead.

<!-- references | Several pictures in one edit: naming them, examples for people, clothes, groups and style | Flux.2 Klein edit -->
## Several pictures in one edit

- Only FLUX.2 Klein can, with up to four. Give them in the order in which the instruction speaks of them: the first is image 1, the next image 2.
- Say what each is for: the scene, who somebody is, clothes, an object, the composition or the style. Say what is taken from it, and what stays from the first.
- “The other person” is unclear. Say where they are, or what they look like or wear.
- Mind light, size, perspective, shadows and how people stand to each other.
- Likeness is never exact, so do not promise it. For more than four pictures, do several edits one after another.

A person:
```text
Use image 1 as the original scene. Replace the person on the right with the person from image 2. Preserve the identity and appearance of the person on the left. Match the replacement person's scale, perspective, posture and lighting to image 1. Keep the original background and camera composition.
```
Clothes:
```text
Use image 1 as the base photograph. Replace the subject's outfit with the outfit shown in image 2. Preserve the subject's face, hairstyle, body proportions, pose and surroundings from image 1. Adapt the clothing naturally to the existing body position and lighting.
```
A group:
```text
Create a natural group photograph containing the four adults shown separately in images 1, 2, 3 and 4. Arrange them from left to right in reference order, standing together in a relaxed pose. Preserve each person's distinct facial features, hairstyle and appearance. Use consistent perspective, realistic relative scale, matching daylight and natural spacing between them.
```
Style:
```text
Use image 1 for the subjects, composition and environment. Apply the artistic style, colour palette, brushwork and shading of image 2. Preserve the identities, poses and arrangement of the subjects from image 1.
```

<!-- failed | When an edit went wrong: finding the reason, and what to do differently | edit -->
## When an edit went wrong

First find out what is wrong, with `view_picture` if you have not seen it: nothing changed, the wrong thing changed, other details changed too, a face drifted, the composition or style was lost, pictures were mixed up, too much was asked at once, or the model does not suit the change.

- Go back to the last good picture by its id, with `older: true`. Do not build on the failed one, unless the user wants to keep part of it.
- Say more exactly what is meant and how it should look. Leave out what is not needed, and split what is complicated.
- Name what changed by mistake among the things that stay.
- If the model seems to be the reason, try another preset that can edit.
- The same instruction can work with another seed. But do not send it again and again unchanged when its wording is the problem.
