import { expect, test } from "vitest";
// The plugin is plain JavaScript, because the page loads it without a build.
import {
    aboutRuns,
    asksHr,
    byScale,
    combined,
    says,
    wished,
    cutRuns,
    changesBetween,
    editSize,
    filled,
    filledParts,
    muchAlike,
    hiresOver,
    isFresh,
    ownHires,
    isTags,
    kindOf,
    newWords,
    parse,
    parseEdit,
    piecesOf,
    sized,
    sizesFor,
    summary,
    typedSize,
    view,
    weigh,
    without,
    presetNamed,
    usualOf,
    qualityAsked,
    changed,
    runsOf,
    editsOf,
    readEdit
    // @ts-expect-error: a plugin is plain JavaScript without types.
} from "../../plugins/forge/ui.js";
import today from "../../tests/forge_today.json";
import shared from "../../tests/forge_sets.json";

const TAGS = "1girl, (red hair, long hair:1.2), <lora:ink:0.8>, night sky,\nmasterpiece";
const PROSE = "A woman in a red coat, seen from behind. She waits at a tram stop at 2.5 degrees.";

const texts = (t: string) =>
    piecesOf(t)
        .filter((p: any) => !p.gap)
        .map((p: any) => p.text);

test("pieces join to the same text", () => {
    for (const t of [
        TAGS,
        PROSE,
        "a cat BREAK a dog,BREAK",
        "BREAKFAST at home",
        "",
        "  ,, a \\(b, c\\) ",
        "(open, bracket",
        "one.\n\ntwo!"
    ]) {
        expect(
            piecesOf(t)
                .map((p: any) => p.text)
                .join("")
        ).toBe(t);
    }

    expect(texts(TAGS)).toEqual(["1girl", "(red hair, long hair:1.2)", "<lora:ink:0.8>", "night sky", "masterpiece"]);

    expect(texts(PROSE)).toEqual([
        "A woman in a red coat",
        "seen from behind",
        "She waits at a tram stop at 2.5 degrees"
    ]);

    expect([isTags(TAGS), isTags(PROSE)]).toEqual([true, false]);
});

test("weights and taking pieces out", () => {
    expect([
        weigh("cat", 0.1),
        weigh("(cat:1.1)", -0.1),
        weigh("(cat)", 0.1),
        weigh("(a, b:1.2)", 0.1),
        weigh("(cat:2)", 0.1)
    ]).toEqual(["(cat:1.1)", "cat", "(cat:1.2)", "(a, b:1.3)", "(cat:2)"]);

    const pieces = piecesOf("a, b, c");

    expect(
        [0, 2, 4].map((i) => pieces.filter((p: any) => !p.gap)[i / 2]).map((p) => without(pieces, pieces.indexOf(p)))
    ).toEqual(["b, c", "a, c", "a, b"]);
});

test("what changed", () => {
    const made = changesBetween("a woman, blonde hair, night, rain", "a woman, black hair, night, rain");

    expect([[...made!.added], made!.gone]).toEqual([["black hair"], ["blonde hair"]]);
    expect(changesBetween("a woman, blonde hair, night", "sunset over the sea, golden light, waves")).toBeNull();

    expect(
        changesBetween(
            "A tall woman with blonde hair stands in the rain",
            "A tall woman with black hair stands in the rain"
        )
    ).not.toBeNull();

    expect(filled("a {hair} cat, {x}", { hair: "red" })).toBe("a red cat, x");
});

test("what stands in a block", () => {
    expect(parse("a cat, <lora:ink:1>")).toBeNull();

    expect(
        parse(
            '<title>Fox</title>\n<positive>\na (fox:1.2), <lora:ink:0.8>\n</positive>\n<negative type="set">text</negative>\n<ideas>Snow | Rain</ideas>'
        )
    ).toEqual({
        title: "Fox",
        positive: "a (fox:1.2), <lora:ink:0.8>",
        negative: "text",
        type: "set",
        ideas: ["Snow", "Rain"]
    });

    expect(parse("<positive>x</positive><negative>y</negative>")).toMatchObject({ negative: "y", type: "append" });

    // While it is written.
    for (const [text, positive] of [
        ["<", ""],
        ["<pos", ""],
        ["<positive>\na f", "a f"],
        ["<positive>a fox</posi", "a fox"],
        ["<positive>a fox</positive>\n<neg", "a fox"]
    ]) {
        expect(parse(text)).toMatchObject({ positive, negative: null });
    }

    expect(view("forgeui", '<positive>say "hi"\nnow</positive>')).toContain(
        'ImagePrompt("Image prompt", "say \\"hi\\"\\nnow", null, [], "append")'
    );
});

test("what a piece is", () => {
    const kinds = {
        "1girl": "subject",
        masterpiece: "quality",
        score_9: "quality",
        "@wlop": "artist",
        "hatsune miku \\(vocaloid\\)": "named",
        "(red:1.2)": "weighted",
        "<lora:x:1>": "extra",
        "{red|blue} hair": "wild",
        __hair__: "wild",
        "red hair": "plain",
        "a woman waits at the tram stop": "sentence"
    };

    expect(Object.fromEntries(Object.keys(kinds).map((k) => [k, kindOf(k)]))).toEqual(kinds);
    expect(texts("a cat BREAK a dog")).toEqual(["a cat", "BREAK", "a dog"]);
});

test("a preset in a line", () => {
    const general = { width: 1024, height: 1024, steps: 25, cfg: 6 };

    expect(summary(undefined, general)).toBe("1024 × 1024 · 25 steps · CFG 6");

    expect(
        summary(
            { checkpoint: "sub\\anima.safetensors [abc123]", width: 960, height: 1680, hires: true, cfg: 3, shift: 3 },
            general
        )
    ).toBe("anima · 960 × 1680 → 1920 × 3392 · 25 steps · CFG 3 · Shift 3");

    expect(summary({ checkpoint: "sub\\animaV10_INT8.safetensors", shown: "Anima" }, general)).toBe(
        "Anima · 1024 × 1024 · 25 steps · CFG 6"
    );
});

test("only the new words of a changed part are marked", () => {
    const fresh = (now: string, old: string[]) =>
        newWords(now, old)
            .filter((r: any) => r.fresh)
            .map((r: any) => r.text);

    const old = "a young woman with long wavy brown hair standing in a sunlit kitchen";
    const now = "a young woman with brown hair in a loose low bun standing in a sunlit kitchen";

    expect(fresh(now, ["soft light", old])).toEqual(["loose low bun"]);

    expect(
        newWords(now, [old])
            .map((r: any) => r.text)
            .join("")
    ).toBe(now);

    expect(fresh("night city", ["soft light"])).toEqual(["night city"]);

    expect(view("forgeui", "<id>fox-snow</id><title>Fox</title><positive>a fox</positive>")).toContain(
        '"append", "fox-snow"'
    );
});

test("words of a prompt say what they are about", () => {
    const about = (text: string) =>
        (aboutRuns(text) as { text: string; about?: string }[])
            .filter((r) => r.about)
            .map((r) => `${r.text}: ${r.about}`);

    expect(about("shallow depth of field")).toEqual(["shallow depth of field: camera"]);
    expect(about("cinematic lighting")).toEqual(["cinematic lighting: light"]);
    expect(about("red leather coat")).toEqual(["red leather coat: look"]);

    expect(about("a lone figure with a transparent umbrella")).toEqual([
        "lone figure: who",
        "transparent umbrella: look"
    ]);

    expect(about("neon signs reflecting on wet pavement")).toEqual([
        "neon signs: light",
        "reflecting: light",
        "wet pavement: place"
    ]);

    expect(about("something else entirely")).toEqual([]);

    for (const text of ["a rain-soaked cyberpunk alley at night", "", "x"]) {
        expect((aboutRuns(text) as { text: string }[]).map((r) => r.text).join("")).toBe(text);
    }
});

test("whole phrases have one colour", () => {
    const about = (text: string) =>
        (aboutRuns(text, true) as { text: string; about?: string }[])
            .filter((r) => r.about)
            .map((r) => `${r.text}: ${r.about}`);

    expect(about("a vintage 1960s white convertible sports car")).toEqual([
        "vintage 1960s white convertible sports car: who"
    ]);

    expect(about("palm trees silhouetted against a golden sunset")).toEqual([
        "palm trees: place",
        "silhouetted: light",
        "golden sunset: light"
    ]);

    expect(about("the sun low over the ocean casting a warm amber glow across the scene")).toEqual([
        "sun: light",
        "ocean: place",
        "warm amber glow: light"
    ]);

    expect(about("a woman wearing a long red dress")).toEqual(["woman: who", "wearing: look", "long red dress: look"]);
    expect(about("woman in rain")).toEqual(["woman: who", "rain: place"]);
    expect(about("long warm shadows")).toEqual(["long warm shadows: light"]);

    for (const text of ['a man "in" the deep blue sea at night', "", "x"]) {
        expect((aboutRuns(text, true) as { text: string }[]).map((r) => r.text).join("")).toBe(text);
    }

    expect(cutRuns([{ text: "golden sunset", about: "light" }, { text: " here" }], 7, 15)).toEqual([
        { text: "sunset", about: "light" },
        { text: " h" }
    ]);
});

test("sizes and their qualities", () => {
    const list = {
        kind: "SDXL",
        step: 64,
        qualities: [
            { label: "Draft", megapixels: 0.59 },
            { label: "Recommended", megapixels: 1.05, base: true },
            { label: "High", megapixels: 1.64 }
        ]
    };

    const [draft, usual, high] = list.qualities;

    expect([
        sized([1024, 1024], draft, list, true),
        sized([832, 1216], usual, list, true),
        sized([1024, 1024], high, list, true),
        sized([832, 1216], undefined, list, false)
    ]).toEqual([
        [768, 768],
        [832, 1216],
        [1280, 1280],
        [832, 1216]
    ]);

    expect([
        qualityAsked("high", list, "16:9"),
        qualityAsked("Recommended", list, ""),
        qualityAsked("High", list, "1280x720"),
        qualityAsked("", list, ""),
        qualityAsked("best", list, "")
    ]).toEqual([high, null, null, null, undefined]);

    expect(view("forgeui", "<positive>a</positive><quality>High</quality>")).toContain('"", "", "", "", "High")');

    expect(view("forgeedit", "<picture>#img:1</picture><edit>x</edit><quality>High</quality>")).toContain(
        '["img:1"], "", "", "High")'
    );

    expect(sized([1536, 1536], usual, list, false)).toEqual([1024, 1024]); // One of a preset goes by its area.
    expect([typedSize("960x1680"), typedSize("961 × 20"), typedSize("960")]).toEqual([[960, 1680], [960, 64], null]);

    const anima = { kind: "Anima" };
    const any = { name: "Any" };

    expect([
        sizesFor("Anima", [list, anima]),
        sizesFor("Flux.1", [list, anima]),
        sizesFor("Flux.1", [list, any]),
        sizesFor("", [])
    ]).toEqual([anima, list, any, undefined]);

    expect([
        hiresOver("", []),
        hiresOver("off", []),
        hiresOver("a", [{ id: "a", name: "A", hires_scale: 1.5 }])
    ]).toEqual([{}, { hires: false }, { hires: true, hires_scale: 1.5, hires_width: 0, hires_height: 0 }]);
});

test("HR behind a size turns on the hires fix", () => {
    expect(["544x868 HR", "3:2 hr", "HR", "portrait, hires fix", "832x1216HR"].map(asksHr)).toEqual(
        Array(5).fill(true)
    );

    expect(["544x868", "", "preset", undefined, "chr"].map(asksHr)).toEqual(Array(5).fill(false));
    expect(wished("544x868 HR", [1024, 1024], null)).toEqual([544, 872]);
    expect([wished("HR", [1024, 1024], null), wished("preset HR", [1024, 1024], null)]).toEqual([null, null]);
    expect([hiresOver("on", []), wished("nothing HR", [1024, 1024], null)]).toEqual([{ hires: true }, undefined]);
});

test("a hires fix typed at the prompt", () => {
    expect(
        ownHires({ hires_scale: "1,5", denoising: "3", hires_steps: "10.4", hires_cfg: "", upscaler: "Sharp" })
    ).toEqual({ hires_scale: 1.5, denoising: 1, hires_steps: 10, upscaler: "Sharp" });

    expect([hiresOver("own", [], {}), hiresOver("own", [], { hires_scale: "2" })]).toEqual([
        { hires: true },
        { hires: true, hires_scale: 2, hires_width: 0, hires_height: 0 }
    ]);
});

test("a block that slipped into the format of a tool call", () => {
    const slip =
        '<id>night-car</id>\n<title>Car at night</title>\n<parameter name="positive">a white car, rain</parameter>\n</function>\n</tool_call>';

    expect(parse(slip)).toMatchObject({
        id: "night-car",
        title: "Car at night",
        positive: "a white car, rain",
        negative: null
    });

    expect(parse("<parameter=positive>a car</parameter>\n<parameter=negative>blur\n</para")).toMatchObject({
        positive: "a car",
        negative: "blur"
    });

    for (let n = slip.indexOf("rain") + 4; n <= slip.length; n++) {
        expect(parse(slip.slice(0, n))?.positive).toBe("a white car, rain");
    } // Also while it is written.
});

test("an edit in its block", () => {
    const block =
        "<title>Blue car</title>\n<picture>#forge:Red-car-1.2, #img:3</picture>\n<edit>\nMake it blue.\n</edit>";

    expect(parseEdit(block)).toEqual({
        title: "Blue car",
        text: "Make it blue.",
        pictures: ["forge:red-car-1.2", "img:3"],
        preset: ""
    });

    expect(parseEdit(block.slice(0, 80))!.pictures).toEqual(["forge:red-car-1.2", "img:3"]);
    expect(parseEdit("just text")).toBeNull();

    expect(view("forgeedit", "<picture>#img:1</picture>")).toBe(
        'root = Card([p])\np = ImageEdit("Edit", "", ["img:1"], "")'
    );

    // The same as edit_size in plugin.py.
    expect([editSize(300, 200), editSize(300, 200, 0.5), editSize(200, 400), editSize(4000, 3000)]).toEqual([
        [1248, 832],
        [864, 576],
        [720, 1456],
        [1184, 880]
    ]);

    expect([editSize(300, 200, "source"), editSize(1160, 900, "source"), editSize(8000, 4000, "source")]).toEqual([
        [304, 208],
        [1168, 896],
        [4096, 2048]
    ]);
});

test("a preset by its name", () => {
    const presets = [
        { id: "a1", name: "Drawn" },
        { id: "b2", name: "Photo real" }
    ];

    expect(["a1", "photo REAL", " “Drawn” ", "Oil", "", undefined].map((said) => presetNamed(presets, said))).toEqual([
        "a1",
        "b2",
        "a1",
        null,
        null,
        null
    ]);

    expect(presetNamed(presets, "Photo")).toBe("b2");
    expect(presetNamed([...presets, { id: "c3", name: "Photo soft" }], "Photo")).toBeNull();
    // Turned off in the chat: the model cannot name it, but the user picked it when it comes by its id.
    const more = [...presets, { id: "c3", name: "Oil soft" }];
    const oil = { id: "d4", name: "Oil" };

    expect([presetNamed([...more, oil], "Oil", ["d4"]), presetNamed([...more, oil], "d4", ["d4"])]).toEqual([
        null,
        "d4"
    ]);

    expect(usualOf(more, ["a1"]).map((p: { id: string }) => p.id)).not.toContain("a1");

    expect(
        usualOf(
            more,
            more.map((p) => p.id)
        )
    ).toEqual(more); // All are off.

    // At the end of the block, and with a closing tag nobody asked for.
    const block = parse(
        "<id>girl-bedroom</id>\n<title>Bedroom</title>\n<positive>\nA bedroom\n</positive>\n<ideas>Candlelight | Rain</ideas>\n<preset>Klein 4B</preset>\n</forgeui>"
    )!;

    expect([block.positive, block.ideas, block.preset]).toEqual(["A bedroom", ["Candlelight", "Rain"], "Klein 4B"]);
});

// The same cases as in tests/test_plugins.py, as both sides work it out.
test("the size the model asked for", () => {
    const list = {
        step: 64,
        sizes: [
            { label: "Square — 1:1", width: 1024, height: 1024 },
            { label: "Landscape — 16:9", width: 1344, height: 768 },
            { label: "Portrait — 2:3", width: 832, height: 1216 }
        ]
    };

    const at = (said: string, usual = [1024, 1024], most?: number) => wished(said, usual, list, most);

    expect([
        at("1280x1280"),
        at("1283 × 721 px"),
        at("widescreen"),
        at("16:9"),
        at("portrait"),
        at("Landscape"),
        at("3:2"),
        at("super-ultrawide")
    ]).toEqual([
        [1280, 1280],
        [1280, 720],
        [1344, 768],
        [1344, 768],
        [832, 1216],
        [1280, 832],
        [1280, 832],
        [1920, 512]
    ]);

    list.sizes.push({ label: "Phone wallpaper", width: 640, height: 1408 });

    expect(
        [
            "Landscape — 16:9",
            "landscape - 16:9, 1344 x 768",
            "Portrait – 2:3, 832 × 1216",
            "phone wallpaper",
            "Landscape - 3:2",
            "portrait 3:2",
            "tablet wallpaper"
        ].map((s) => at(s))
    ).toEqual([[1344, 768], [1344, 768], [832, 1216], [640, 1408], [1280, 832], [832, 1216], undefined]);

    expect([at(""), at("square"), at("portrait", [896, 1152])]).toEqual([null, null, null]);

    expect([at("huge"), at("4096x4096"), at("20x20"), at("0:3"), at("1280x1280", [1024, 1024], 1)]).toEqual([
        undefined,
        undefined,
        undefined,
        undefined,
        undefined
    ]);

    expect(byScale({ hires_width: 1536, hires_height: 1536 }, [1024, 1024])).toEqual({
        hires_width: 0,
        hires_height: 0,
        hires_scale: 1.5
    });

    expect(byScale({ hires_width: 2048 }, [1024, 1024]).hires_scale).toBe(2);
    expect(byScale({ hires_scale: 2 }, [1024, 1024])).toEqual({});
});

test("blocks from before there were sets", () => {
    for (const block of (today as any).blocks) {
        expect(view("forgeui", block.text)).toBe(block.view);
        expect(parse(block.text)).toEqual(block.parsed);
    }
});

// The same cases as in tests/test_forge_sets.py.
test("sets", () => {
    for (const [text, replace, add, gives, missing] of (shared as any).changed) {
        expect(changed(text, replace, add)).toEqual({ text: gives, missing });
    }

    for (const { main, sets, gives } of (shared as any).runs) {
        expect(runsOf(main, sets)).toEqual(gives);
    }

    const block = "<title>Car</title>\n<positive>\na blue car\n</positive>\n";

    expect(view("forgeui", `${block}<set>{}</set>\n<set>{"replace": {"blue": "red"}}</set>`)).toContain(
        String.raw`"", "", "", "", "", ["{}","{\"replace\": {\"blue\": \"red\"}}"])`
    );

    // One set is the same as none, and one that is still being written waits.
    expect(view("forgeui", `${block}<set>{"replace": {"blue": "red"}, "size": "3:2"}</set>`)).toBe(
        'root = Card([p])\np = ImagePrompt("Car", "a red car", null, [], "append", "", "", "", "3:2")'
    );

    expect(view("forgeui", `${block}<set>{"count": 3}</set>`)).toContain(String.raw`["{\"count\":3}"]`);
    expect(parse(`${block}<set>{}</set><set>{"replace": {"bl`)!.sets).toEqual(["{}"]);
    expect(parse(`${block}<set>{oops}</set>`)!.sets).toEqual(["{oops}"]);
});

test("several edits from one instruction", () => {
    for (const { main, sets, gives } of (shared as any).edits) {
        expect(
            editsOf(
                { ...main, positive: main.instruction },
                sets.map((s: any) => readEdit(JSON.stringify(s)))
            ).map(({ positive, ...r }: any) => ({ ...r, instruction: positive }))
        ).toEqual(gives);
    }

    const block = "<title>Paint</title><picture>#img:1</picture><edit>Make it red.</edit><preset>k</preset>";

    expect(view("forgeedit", `${block}<seed>5</seed><set>{}</set><set>{"pictures": ["#img:2"]}</set>`)).toBe(
        'root = Card([p])\np = ImageEdit("Paint", "Make it red.", ["img:1"], "k", "", "", "5", ["{}","{\\"pictures\\": [\\"#img:2\\"]}"])'
    );

    // One set is the same as none, but for its tries. One that is still being written waits.
    expect(view("forgeedit", `${block}<set>{"replace": {"red": "blue"}, "count": 2}</set>`)).toBe(
        'root = Card([p])\np = ImageEdit("Paint", "Make it blue.", ["img:1"], "k", "", "", "", ["{\\"count\\":2}"])'
    );

    expect(view("forgeedit", `${block}<set>{"replace": {"re`)).toBe(
        'root = Card([p])\np = ImageEdit("Paint", "Make it red.", ["img:1"], "k")'
    );
});

test("two sets become one", () => {
    const bike = { title: "Red bike", replace: { "blue car": "red bike" } };
    const night = { title: "Night", replace: { morning: "night" }, add: "stars", size: "3:2" };

    expect(combined(bike, night)).toEqual({
        title: "Red bike + Night",
        replace: { "blue car": "red bike", morning: "night" },
        add: "stars",
        size: "3:2"
    });

    expect(combined({ ...bike, add: "rain," }, night)!.add).toBe("rain, stars");
    expect(combined(bike, { title: "Truck", replace: { "blue car": "green truck" } })).toBeNull(); // The same words.
    expect(combined({ positive: "a" }, { positive: "b" })).toBeNull();

    expect(
        combined({ positive: "Make it red." }, { positive: "Put snow on it.", pictures: ["img:1"] }, true)
    ).toMatchObject({ positive: "Make it red.\nPut snow on it.", pictures: ["img:1"] });

    expect([says({ title: "As it is" }), says({ title: "x", seed: 0 })]).toEqual([false, true]);
});

test("a choice of a mixer always shows in the prompt", () => {
    const values = { "Hair color": ["black", "dark red"], light: ["golden hour", "neon"] };
    const pick = { "Hair color": "dark red", light: "neon" };

    for (const template of [
        "a woman, {Hair color} hair, {light}",
        "a woman, {hair_color} hair, {Light}",
        "a woman, {{hair-color}} hair, {{ light }}",
        "a woman, {hair} hair, {lighting}",
        "a woman, {black|dark red} hair, {golden hour|neon}",
        "a woman, {tone} hair, {light}",
        "a woman, [Hair color] hair, $light",
        "a woman, black hair, golden hour",
        "a woman, {hair color} hair"
    ]) {
        expect(filled(template, pick, values)).toBe("a woman, dark red hair, neon");
    }

    expect(filled("{hair}, {hair}", { hair: "red" })).toBe("red, red");
    expect(filled("a {b}", { x: "{b}", b: "$x" })).toBe("a $x, {b}"); // What was picked is not read again.
    expect(filled("a redwood", { hair: "blue" }, { hair: ["red", "blue"] })).toBe("a redwood, blue");

    expect(filled("(1girl:1.2), {pose} <lora:ink:0.8>", { pose: "sitting" })).toBe(
        "(1girl:1.2), sitting <lora:ink:0.8>"
    );

    // As a model wrote it: other names for the places than for the options.
    const names = ["Subject", "Paint", "Fine details", "People", "Lighting", "Camera angle", "Final touch"];
    const picks = Object.fromEntries(names.map((n) => [n, `<${n}>`]));

    expect(filled("a red {hero}, {paint} paint, {detail}, {crowd}, {lights}, {angle}, {extra}, photo", picks)).toBe(
        "a red <Subject>, <Paint> paint, <Fine details>, <People>, <Lighting>, <Camera angle>, <Final touch>, photo"
    );

    expect(filled("a {car}, {mood}, {a|b}", { car: "coupe" })).toBe("a coupe, mood, {a|b}"); // Nothing fills these.

    expect(filledParts("a {b}, {b} c", { b: "x, y" })).toEqual([
        { text: "a " },
        { text: "x, y", name: "b" },
        { text: ", " },
        { text: "x, y", name: "b" },
        { text: " c" }
    ]);
});

test("one of several prompts is only compared with what is much alike", () => {
    expect(muchAlike("a red car at night, wet street, neon", "a red car at night, dry street, neon")).toBe(true);

    expect(
        muchAlike(
            "a cool candy-apple red sports car parked on a wet city street at dusk, neon shop signs",
            "a red sports car, dark mountain road at night, headlight beams, starry sky, low angle"
        )
    ).toBe(false);
});

test("what has no picture yet", () => {
    const failed = { status: "error", images: [] };

    expect([[], [failed]].map(isFresh)).toEqual([true, true]);

    expect(
        [
            [{ status: "running", images: [] }],
            [{ status: "done", images: ["a"] }, failed],
            [{ ...failed, stopped: true }],
            [{ ...failed, partial: true, images: ["a"] }]
        ].map(isFresh)
    ).toEqual([false, false, false, false]);
});
