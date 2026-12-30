// Components for writing image prompts together with the model. Loaded by the page while the plugin is on, see docs/PLUGINS.md.

const WORDS = /\s+/;

const TAG =
    /<(id|title|positive|negative|ideas|preset|seed|size|quality|pictures?|edit|set)\b([^>]*)>([\s\S]*?)(?:<\/\1\s*>|(?=<(?:id|title|positive|negative|ideas|preset|seed|size|quality|pictures?|edit|set)\b)|$)/gi;

const TYPES = { append: "after the preset's", prepend: "before the preset's", set: "instead of the preset's" };

/** Some models slip into their format for tool calls: `<parameter name="positive">` or `<parameter=positive>`, with `</function>` at the end. plugin.py does the same. */
export const tidied = (text) =>
    text
        .replace(
            /<parameter(?:\s+name)?\s*=\s*["']?(id|title|positive|negative|ideas|preset|seed|size|quality|pictures?|edit|set)["']?\s*>/gi,
            "<$1>"
        )
        .replace(/<\/parameter\s*>|<\/?(?:function|tool_call)\b[^>]*>|<\/?(?:parameter|function|tool_)[^>]*$/gi, "");

/** What stands in a forgeui block, or null without tags. plugin.py reads it the same way. It can be cut off while it is written. */
export function parse(written) {
    const text = tidied(written);

    const found = {};
    const sets = [];

    for (const [whole, name, more, body] of text.matchAll(TAG)) {
        if (name.toLowerCase() !== "set") {
            found[name.toLowerCase()] ??= { more, body: body.replace(/<\/?[a-z]*$/i, "").trim() };
        } else if (body.trim() && (/<\/set\s*>$/i.test(whole) || readSet(body))) {
            sets.push(body.trim());
        } // One that is still being written waits.
    }

    if (!Object.keys(found).length && !/^\s*<[a-z]*$/i.test(text)) {
        return null;
    }

    return {
        title: found.title?.body || "Image prompt",
        positive: found.positive?.body ?? "",
        negative: found.negative?.body || null,
        type: found.negative?.more.match(/type\s*=\s*["']?\s*(append|prepend|set)/i)?.[1].toLowerCase() ?? "append",
        ideas:
            found.ideas?.body
                .split(/[|\n]/)
                .map((i) => i.replace(/^[-*\s]+/, "").trim())
                .filter(Boolean)
                .slice(0, 6) ?? [],
        ...(found.id?.body ? { id: found.id.body } : {}),
        // From the tool in plugin.py, which has started the image with them.
        ...(found.preset?.body ? { preset: found.preset.body } : {}),
        ...(/^\d+$/.test(found.seed?.body ?? "") ? { seed: found.seed.body } : {}),
        ...(found.size?.body ? { size: found.size.body } : {}),
        ...(found.quality?.body ? { quality: found.quality.body } : {}),
        ...(sets.length ? { sets } : {})
    };
}

// --- several pictures from one prompt. plugin.py works it out in the same way, with the same cases in the tests ---

const ARTICLE = /^(?:an?|the) +(?=\S)/i;
const LETTER = "[\\p{L}\\p{N}_]";

const asPattern = (text) => text.replace(/[.*+?^${}()|[\]\\/]/g, "\\$&");

const tidyJoin = (...texts) =>
    texts
        .map((t) =>
            t
                .trim()
                .replace(/^,+|,+$/g, "")
                .trim()
        )
        .filter(Boolean)
        .join(", ");

/** What stands in one set, or null when it cannot be read. */
export function readSet(body) {
    let raw;

    try {
        raw = JSON.parse(body);
    } catch {
        return null;
    }

    if (typeof raw !== "object" || !raw || Array.isArray(raw)) {
        return null;
    }

    const out = {};

    for (const key of ["title", "positive", "negative", "add", "size", "quality", "preset"]) {
        if (typeof raw[key] === "string" && raw[key].trim()) {
            out[key] = raw[key].trim();
        }
    }

    for (const key of ["seed", "count"]) {
        if (
            /^\d{1,10}$/.test(String(raw[key] ?? "")) &&
            Number(raw[key]) >= (key === "count" ? 1 : 0) &&
            Number(raw[key]) < 2 ** 32
        ) {
            out[key] = Number(raw[key]);
        }
    }

    if (typeof raw.replace === "object" && raw.replace && !Array.isArray(raw.replace)) {
        const pairs = Object.entries(raw.replace)
            .map(([old, to]) => [old.trim(), String(to ?? "").trim()])
            .filter(([old]) => old);

        if (pairs.length) {
            out.replace = Object.fromEntries(pairs);
        }
    }

    return out;
}

/** Where a text stands: a whole word where there is one. What is taken out goes with its comma. */
function placeOf(old, to, text) {
    const whole = `${new RegExp(`^${LETTER}`, "u").test(old) ? `(?<!${LETTER})` : ""}${asPattern(old)}${new RegExp(`${LETTER}$`, "u").test(old) ? `(?!${LETTER})` : ""}`;
    const pattern = new RegExp(whole, "u").test(text) ? whole : asPattern(old);

    return to || /^[\s,]/.test(old) ? pattern : pattern + (old.endsWith(",") ? "\\s*" : "(?:\\s*,)?\\s*");
}

/** The prompt with other words in it, and which of the old ones it does not have. */
export function changed(text, replace = {}, add = "") {
    const pairs = new Map(Object.entries(replace));
    const plain = (t) => t.replace(ARTICLE, "");

    for (const [old, to] of Object.entries(replace)) {
        if (ARTICLE.test(old) && ARTICLE.test(to) && !pairs.has(plain(old))) {
            pairs.set(plain(old), plain(to));
        }
    }

    const there = [...pairs].filter(([old]) => text.includes(old)).sort((a, b) => b[0].length - a[0].length);
    const has = (old) => there.some(([o]) => o === old);

    const missing = Object.entries(replace)
        .filter(([old, to]) => !has(old) && !(ARTICLE.test(old) && ARTICLE.test(to) && has(plain(old))))
        .map(([old]) => old);

    let out = text;

    if (there.length) {
        out = text.replace(
            new RegExp(there.map(([old, to]) => `(${placeOf(old, to, text)})`).join("|"), "gu"),
            (...m) => there[m.slice(1, there.length + 1).findIndex((g) => g !== undefined)][1]
        );

        if (there.some(([, to]) => !to)) {
            out = out.replace(/[\s,]+$/, "");
        }
    }

    if (add.trim()) {
        out = /[.!?]\s*$/.test(out) ? `${out.trim()} ${add.trim()}` : tidyJoin(out, add);
    }

    return { text: out, missing };
}

function namedAfter(s) {
    const said = [
        ...Object.entries(s.replace ?? {}).map(([old, to]) => to.trim() || `without ${old.trim()}`),
        ...["add", "size", "quality", "preset"].filter((k) => s[k] && plainly(s[k]) !== "preset").map((k) => s[k]),
        ...(s.seed === undefined ? [] : [`seed ${s.seed}`])
    ];

    const text = said.join(", ") || (s.positive ? "Own prompt" : "As it is");

    return text.slice(0, 1).toUpperCase() + text.slice(1, 60).replace(/[ ,]+$/, "");
}

/** Every set as a picture of its own, with all it needs: what it does not say is as in the main prompt. */
export function runsOf(main, sets) {
    const titles = new Set();

    return sets.map((s) => {
        const run = {};

        for (const key of ["negative", "size", "quality", "preset", "seed", "count"]) {
            if (s[key] !== undefined || main[key] !== undefined) {
                run[key] = s[key] ?? main[key];
            }
        }

        for (const key of ["size", "quality"]) {
            if (plainly(run[key]) === "preset") {
                run[key] = "";
            }
        }

        const { text, missing } = changed(s.positive || main.positive || "", s.replace, s.add);
        const name = (s.title || namedAfter(s)).slice(0, 60);
        let title = name;

        for (let n = 2; titles.has(title.toLowerCase()); n++) {
            title = `${name} ${n}`;
        }

        titles.add(title.toLowerCase());
        return { ...run, positive: text, missing, title };
    });
}

/** A set of an edit. Its instruction is kept as `positive`, so that everything for sets works for it too. */
export function readEdit(body) {
    const set = readSet(body);

    if (!set) {
        return null;
    }

    const { instruction, pictures } = JSON.parse(body);

    const tags = tagsIn(
        [pictures]
            .flat()
            .filter((p) => typeof p === "string")
            .join(" ")
    );

    delete set.positive;
    return {
        ...set,
        ...(typeof instruction === "string" && instruction.trim() ? { positive: instruction.trim() } : {}),
        ...(tags.length ? { pictures: tags } : {})
    };
}

/** The same for edits: words are replaced in the instruction, and a set can have pictures of its own. */
export function editsOf(main, sets) {
    const named = (s) => {
        const own = namedAfter(s);

        const said =
            (s.positive ?? "")
                .split(WORDS)
                .filter(Boolean)
                .slice(0, 6)
                .join(" ")
                .replace(/[.,]+$/, "") || (own === "As it is" ? "" : own);

        return [said, ...(s.pictures ?? []).map((p) => `#${p}`)].filter(Boolean).join(", ") || "As it is";
    };

    return runsOf(
        main,
        sets.map((s) => ({ ...s, title: s.title || named(s) }))
    ).map((r, n) => ({ ...r, pictures: sets[n].pictures ?? main.pictures ?? [] }));
}

/** Two sets in one, such as a red bike and at night. Null when that makes no sense: both change the same words, or both have a whole prompt. Two instructions follow each other. */
export function combined(one, other, edit = false) {
    if (
        Object.keys(one.replace ?? {}).some((old) => other.replace?.[old] !== undefined) ||
        (!edit && one.positive && other.positive)
    ) {
        return null;
    }

    const out = { ...one, ...other, title: `${(one.title ?? "").slice(0, 28)} + ${(other.title ?? "").slice(0, 28)}` };

    const both = (key, join) => {
        if (one[key] && other[key]) {
            out[key] = join(one[key], other[key]);
        }
    };

    if (one.replace && other.replace) {
        out.replace = { ...one.replace, ...other.replace };
    }

    both("add", tidyJoin);
    both("negative", tidyJoin);
    both("positive", (a, b) => (a === b ? a : `${a}\n${b}`));
    return out;
}

/** What a set changes, without its name. */
export const says = (set) =>
    Object.keys(set).some((key) => key !== "title" && set[key] !== undefined && set[key] !== "");

const tagsIn = (text) =>
    [...text.matchAll(/#?([a-z][\w-]*:[\p{L}\p{N}][\p{L}\p{N}_-]*(?:\.\d+)?)/giu)].map((m) => m[1].toLowerCase());

/** What stands in a forgeedit block: which pictures, the first is the one to change, and what to change. */
export function parseEdit(written) {
    const text = tidied(written);
    const found = {};
    const sets = [];

    for (const [whole, name, , body] of text.matchAll(TAG)) {
        if (name.toLowerCase() !== "set") {
            found[name.toLowerCase().replace("pictures", "picture")] ??= body.replace(/<\/?[a-z]*$/i, "").trim();
        } else if (body.trim() && (/<\/set\s*>$/i.test(whole) || readEdit(body))) {
            sets.push(body.trim());
        }
    }

    if (!Object.keys(found).length && !/^\s*<[a-z]*$/i.test(text)) {
        return null;
    }

    const pictures = tagsIn(found.picture ?? "");

    return {
        title: found.title || "Edit",
        text: found.edit ?? "",
        pictures,
        preset: found.preset ?? "",
        ...(found.size ? { size: found.size } : {}),
        ...(found.quality ? { quality: found.quality } : {}),
        ...(/^\d+$/.test(found.seed ?? "") ? { seed: found.seed } : {}),
        ...(sets.length ? { sets } : {})
    };
}

/** The block as components, for the page. Null leaves it as code. */
export function view(label, text) {
    if (label === "forgeedit") {
        let e = parseEdit(text);
        const alone = e?.sets?.length === 1 && readEdit(e.sets[0]);

        if (alone) {
            // One set is the same as none.
            const { missing, title, count, seed, positive, ...run } = editsOf({ ...e, positive: e.text }, [alone])[0];

            if (!missing.length) {
                e = {
                    ...e,
                    ...run,
                    text: positive,
                    ...(seed === undefined ? {} : { seed: String(seed) }),
                    sets: count > 1 ? [JSON.stringify({ count })] : undefined
                };
            }
        }

        if (e?.seed || e?.sets) {
            return `root = Card([p])\np = ImageEdit(${[e.title, e.text, e.pictures, e.preset, e.size ?? "", e.quality ?? "", e.seed ?? "", e.sets ?? []].map((x) => JSON.stringify(x)).join(", ")})`;
        }

        return (
            e &&
            `root = Card([p])\np = ImageEdit(${[e.title, e.text, e.pictures, e.preset, ...(e.size || e.quality ? [e.size ?? "", ...(e.quality ? [e.quality] : [])] : [])].map((x) => JSON.stringify(x)).join(", ")})`
        );
    }

    let p = parse(text);

    if (!p) {
        return null;
    }

    const alone = p.sets?.length === 1 && readSet(p.sets[0]);

    if (alone) {
        // One set is the same as none.
        const { missing, title, count, seed, ...run } = runsOf(p, [alone])[0];

        if (!missing.length) {
            p = {
                ...p,
                ...run,
                ...(seed === undefined ? {} : { seed: String(seed) }),
                sets: count > 1 ? [JSON.stringify({ count })] : undefined
            };
        }
    }

    if (p.sets) {
        return `root = Card([p])\np = ImagePrompt(${[p.title, p.positive, p.negative, p.ideas, p.type, p.id ?? "", p.preset ?? "", p.seed ?? "", p.size ?? "", p.quality ?? "", p.sets].map((x) => JSON.stringify(x)).join(", ")})`;
    }

    return `root = Card([p])\np = ImagePrompt(${[p.title, p.positive, p.negative, p.ideas, p.type, ...(p.id || p.preset || p.seed || p.size || p.quality ? [p.id ?? "", p.preset ?? "", p.seed ?? "", ...(p.size || p.quality ? [p.size ?? ""] : []), ...(p.quality ? [p.quality] : [])] : [])].map((x) => JSON.stringify(x)).join(", ")})`;
}

const QUALITY =
    /^(masterpiece|(best|amazing|great|high|good|normal|low|worst|bad) quality|(very )?aesthetic|absurdres|highres|lowres|newest|recent|score_\d\w*|year \d{4}|(rating:)?(safe|general|sensitive|nsfw|questionable|explicit))$/i;

const WHAT = {
    extra: "LoRA or another network",
    wild: "Filled in by chance",
    weighted: "Weighted",
    quality: "Quality",
    subject: "Who is in it",
    artist: "Artist or style",
    named: "Character or series",
    break: "Starts a new part of the prompt"
};

// What ordinary words are about. Not complete: it only gives a prompt some colour, so that its parts are found faster.
const ABOUT = {
    camera: "(shallow |deep )?depth of field|(extreme )?close[- ]?ups?|(wide|low|high|dutch|eye)[- ](angle|level)( (shot|view|lens))?|bird's[- ]eye view|(full|upper|lower)[- ]body|cowboy shot|(medium|long|wide|full|aerial|macro) shot|(shot |seen |viewed )?from (above|below|behind|the side)|three-quarter (angle|view)|top-down( (view|shot))?|(seen|viewed) from( \\w+)?|point of view|pov|looking (at (the )?(viewer|camera)|away|back|up|down)|bokeh|\\d+ ?mm( lens)?|f\\/\\d(\\.\\d)?|lens( flare)?|film grain|(blurry|blurred) (background|foreground)|(soft|sharp|selective) focus|in focus|composition|framing|motion blur|long exposure|macro|panorama|fisheye|symmetrical|centered",
    style: "photo(graph|graphy|realistic|realism)?s?|realistic|realism|hyperrealistic|anime|manga|cartoon|comic|(oil|digital|watercolou?r|matte) paintings?|paintings?|painterly|watercolou?r|illustrations?|sketch|line ?art|concept art|3d render|render(ed)?|pixel art|cinematic|film still|vintage|retro|cyberpunk|steampunk|surreal|minimalist|impressionist|art nouveau|art deco|ukiyo-e|monochrome|black and white|noir|(highly |intricately |finely )?detailed|intricate|vibrant colou?rs|muted (colou?rs|tones)|pastel( colou?rs)?|colou?r palette|nostalgi[ac]|timeless|moody|dreamy|serene|quiet|calm|atmospheric",
    light: "(\\w+ )?lighting|(sun|moon|candle|street|back|rim|lamp|fire|star|day|spot|flood|head|city )lights?|(back|side|sun|moon|dim|warm|candle)lit|(\\w+ )?lights?|light rays|(volumetric|god) rays|sunbeams?|sunrise|sunset|dawn|dusk|twilight|(golden|blue) hour|neon( signs?| lights?| glow)?|glow(ing)?|shadows?|chiaroscuro|reflect(ions?|ing|ed|s)?|caustics|shimmer(ing)?|sparkl(es?|ing)|silhouett(es?|ed)|(soft )?haze|hazy|sun|dark(ness)?|bright|lamps?|lanterns?|candles?",
    who: "((young|old|elderly|lone|adult|middle-aged|little|beautiful|handsome) )*(girls?|boys?|wom[ae]n|m[ae]n|persons?|people|figures?|child(ren)?|lady|ladies|couple|crowd|warriors?|knights?|wizards?|witch(es)?|princess|queen|king|soldiers?|robots?|androids?|dragons?|angels?|demons?|cats?|dogs?|fox(es)?|wol(f|ves)|horses?|birds?|fish|cars?|convertible|trucks?|motorcycles?|bicycles?|bus(es)?|planes?|ships?|boats?|trains?)",
    look: "((\\w+|\\w+-\\w+) )?(hair|eyes|bangs|braids?|ponytail|twintails|bun|skin|freckles|beard|lips|makeup|smile|expression|dress|skirt|shirt|t-shirt|blouse|sweater|hoodie|jacket|coat|cloak|cape|kimono|yukata|uniform|suit|armou?r|jeans|trousers|pants|shorts|socks|stockings|boots|shoes|gloves|scarf|hat|cap|hood|helmet|crown|glasses|sunglasses|necklace|earrings|jewell?ery|ribbon|umbrella|wings|horns|tail)|smiling|laughing|blush(ing)?|wearing|sitting|standing|walking|running|lying|kneeling|leaning|holding",
    place: "(in|out)doors|((\\w+|\\w+-\\w+) )?(background|streets?|alleys?|roads?|city|cityscape|skyline|town|village|house|room|bedroom|kitchen|cafe|café|bar|shop|office|library|castle|temple|shrine|church|ruins|bridge|station|forest|woods|trees?|jungle|garden|flowers?|park|fields?|meadow|grass|mountains?|hills?|cliffs?|desert|beach|coast(line)?|shore|horizon|ocean|sea|lake|river|waterfall|water|underwater|island|cave|sky|clouds?|stars|space|planet|pavement|asphalt|window|wall|stairs|rooftop|landscape|scenery)|underwater|night|day|daytime|morning|evening|winter|summer|spring|autumn|rain(y|ing)?|rain-soaked|snow(y|ing|fall)?|fog(gy)?|mist(y)?|storm(y)?|wind(y)?|sunny|cloudy|overcast|coral|bubbles"
};

const SAID = {
    camera: "Camera and framing",
    style: "Style",
    light: "Light",
    who: "Who or what is in it",
    look: "Looks, clothes and pose",
    place: "Place, time and weather"
};

const NAMES = Object.keys(ABOUT);
const FIND = new RegExp(NAMES.map((n) => `(?<${n}>(?<![\\w-])(?:${ABOUT[n]})(?![\\w-]))`).join("|"), "gi");

/** What stands between two phrases. */
const BETWEEN =
    /^(an?|the|of|in|on|at|with|without|against|and|or|but|over|under|to|across|into|through|by|from|for|as|is|are|was|were|has|have|her|his|its|their|my|your|she|he|it|they|that|which|who|while|near|behind|beside|between|around|above|below|along|towards?|up|down|out|off|holds?|wears?|waits?|stands?|sits?|walks?|looks?|\w+ing)$/i;

/** Every known word takes the describing words before it along: "a white convertible sports car" is about the car, not half of it about nothing. */
function phraseRuns(piece, found) {
    const runs = [];
    let last = 0;

    for (const { at: start, text: whole, about } of found) {
        // The list lets any word stand before some, so it can be "the" in "the ocean".
        const small = /^(place|light|look)$/.test(about) ? whole.match(/^(\S+)\s+(?=\S)/) : null;
        const skip = small && BETWEEN.test(small[1]) ? small[0].length : 0;

        const f = { at: start + skip, text: whole.slice(skip), about };
        let at = f.at;

        while (!skip) {
            const before = piece.slice(last, at).match(/([^\s"]+)\s+$/);

            if (!before || BETWEEN.test(before[1])) {
                break;
            }

            at -= before[0].length;
        }

        // Two known words with nothing between them are one phrase, about what the last one says. Only who is in it stays apart.
        const one = runs.at(-1);
        const gap = one && piece.slice(one.at + one.text.length, at);

        if (
            one &&
            !gap.trim() &&
            (one.about !== "who" || f.about === "who") &&
            !/ing$/i.test(one.text) &&
            !/ed$/i.test(f.text)
        ) {
            one.text = piece.slice(one.at, f.at + f.text.length);
            one.about = f.about;
        } else {
            runs.push({ at, text: piece.slice(at, f.at + f.text.length), about: f.about });
        }

        last = f.at + f.text.length;
    }

    return runs;
}

/** A piece in runs, each with what it is about. A short one is about one thing: what its last known word says, as in "red leather coat". */
export function aboutRuns(piece, phrases = false) {
    let found = [...piece.matchAll(FIND)].map((m) => ({
        at: m.index,
        text: m[0],
        about: NAMES.find((n) => m.groups[n] !== undefined)
    }));

    if (!found.length) {
        return [{ text: piece }];
    }

    const words = piece.split(WORDS);

    if (words.length <= 3 && !(phrases && words.slice(1).some((w) => BETWEEN.test(w)))) {
        return [{ text: piece, about: found.at(-1).about }];
    }

    if (phrases) {
        found = phraseRuns(piece, found);
    }

    const out = [];
    let from = 0;

    for (const { at, text, about } of found) {
        if (at > from) {
            out.push({ text: piece.slice(from, at) });
        }

        out.push({ text, about });
        from = at + text.length;
    }

    if (from < piece.length) {
        out.push({ text: piece.slice(from) });
    }

    return out;
}

export function kindOf(core) {
    if (core.startsWith("<")) {
        return "extra";
    }

    if (/__[\w/-]+__|\{[^{}]*\|[^{}]*\}/.test(core)) {
        return "wild";
    }

    if (/^[([].*[)\]]$/s.test(core)) {
        return "weighted";
    }

    if (QUALITY.test(core)) {
        return "quality";
    }

    if (/^(\d\+?(girl|boy|other)s?|solo)$/i.test(core)) {
        return "subject";
    }

    if (/^(@|by |artist:)/i.test(core)) {
        return "artist";
    }

    if (/\\\(/.test(core)) {
        return "named";
    }

    return core.split(WORDS).length > 5 ? "sentence" : "plain";
}

const round64 = (n) => Math.floor(n / 64 + 0.5) * 64;

/** A preset with what is usual for its type of model, and without fields that type does not have. plugin.py does the same. */
export function settled(preset, spec) {
    if (!preset || !spec) {
        return preset;
    }

    const kind = preset.kind ?? "";
    const other = new Set(spec.fields.filter((f) => f.only?.kind && !f.only.kind.includes(kind)).map((f) => f.key));

    return Object.fromEntries(
        Object.entries({ ...spec.usual?.kind?.[kind], ...preset }).filter(([key]) => !other.has(key))
    );
}

/** The list of sizes for a type of model, or else the first one. */
export const sizesFor = (kind, lists) =>
    (lists ?? []).find((l) => l.kind && l.kind === kind) ?? (lists ?? []).find((l) => !l.kind) ?? lists?.[0];

/** A size for a quality. A listed one is made for the quality marked as `base`, so the others go from there and keep its shape. Any other size goes by its area. */
export function sized([w, h], quality, list, listed) {
    if (!quality?.megapixels || (listed && quality.base)) {
        return [w, h];
    }

    const base = listed && list?.qualities?.find((q) => q.base)?.megapixels;
    const step = list?.step ?? 64;

    const by = Math.sqrt(quality.megapixels / (base || (w * h) / 1e6));

    return [w, h].map((side) => Math.min(4096, Math.max(64, Math.round((side * by) / step) * step)));
}

const plainly = (said) =>
    String(said ?? "")
        .toLowerCase()
        .replace(/-/g, " ")
        .replace(/^["'\s]+|["'\s]+$/g, "")
        .replace(/\s+/g, " ");

/** A size by its name in the list, however the dash is written, and also with the size behind it as the list shows it. */
const called = (name) =>
    String(name ?? "")
        .toLowerCase()
        .replace(/[-–—,"']/g, " ")
        .trim()
        .replace(/\s+/g, " ")
        .replace(/(\S) \d{2,5} ?[x×] ?\d{2,5}$/, "$1");

const EXACT = /^(\d{2,5})\s*(?:x|×|\*|by)\s*(\d{2,5})(?: ?(?:px|pixels))?$/;

const HR = /^([\s\S]*?)[\s,+]*(?<![a-z])(?:hr|hi[ -]?res(?: fix)?)$/i;
const unquoted = (said) => String(said ?? "").replace(/^["'\s]+|["'\s]+$/g, "");

/** Whether a size wants the hires fix as well, such as "544x868 HR". "HR" alone is the size of the preset with it. plugin.py does the same. */
export const asksHr = (size) => HR.test(unquoted(size));

const withoutHr = (size) => unquoted(size).match(HR)?.[1].trim() ?? String(size ?? "");

/** The quality the model asked for. The usual one and one next to an exact size are null, one that is not there undefined. `in_quality` in plugin.py does the same. */
export function qualityAsked(said, list, size) {
    const text = plainly(said);
    const found = (list?.qualities ?? []).find((q) => q.label && q.megapixels && plainly(q.label) === text);

    return !text ? null : !found ? undefined : found.base || EXACT.test(plainly(withoutHr(size))) ? null : found;
}

const SOURCE = "source";

/** The size of a changed picture: the shape of the old one, at about 1.05 megapixels or as the quality says. With "source" it stays as large as it is. plugin.py does the same. */
export function editSize(w, h, megapixels) {
    const by = Math.min(
        megapixels === SOURCE ? 1 : Math.sqrt((megapixels || 1.05) / ((w * h) / 1e6)),
        4096 / Math.max(w, h)
    );

    return [w, h].map((side) => Math.min(4096, Math.max(64, Math.floor((side * by) / 16 + 0.5) * 16)));
}

/** Those to take one from when nobody named one: without what is turned off in this chat, or all when each is. plugin.py does the same. */
export const usualOf = (presets, off = []) => {
    const left = presets.filter((p) => !off.includes(p.id));

    return left.length ? left : presets;
};

/** The id of the preset a block names. The model writes its name, the tools of the plugin its id. One that is turned off in this chat only counts by its id: the user picked it when they were asked. */
export const presetNamed = (presets, said, off = []) => {
    const plain = (text) =>
        String(text ?? "")
            .trim()
            .replace(/^["'“”]+|["'“”]+$/g, "")
            .toLowerCase();

    const wanted = plain(said);

    if (!wanted) {
        return null;
    }

    const exact = presets.find((p) => p.id === String(said).trim()) ?? presets.find((p) => plain(p.name) === wanted);

    if (exact && exact.id !== String(said).trim() && off.includes(exact.id)) {
        return null;
    }

    // “Klein 4B” is enough for “Flux: Klein 4B”, as long as no other one fits too.
    const near = presets.filter(
        (p) =>
            !off.includes(p.id) && plain(p.name) && (plain(p.name).includes(wanted) || wanted.includes(plain(p.name)))
    );

    return exact?.id ?? (near.length === 1 ? near[0].id : null);
};

/** Whether nothing came of it yet: no picture, none on the way, and none that was stopped. One that failed without a picture is still to be made. plugin.py and the terminal do the same. */
export const isFresh = (results) =>
    !results.some((e) => e.status !== "error" || e.stopped || e.partial || e.images?.length > 0);

/** Whether a preset can change a picture that is there. */
export const canEdit = (preset) => preset?.edit === true;

const SHAPES = {
    square: "1:1",
    portrait: "2:3",
    landscape: "3:2",
    vertical: "9:16",
    widescreen: "16:9",
    wide: "16:9",
    ultrawide: "21:9",
    "super ultrawide": "32:9"
};

/** The size the model asked for: "1280x1280", a name in the list, "3:2" or a shape. Null is that of the preset, undefined is not possible. `wished` in plugin.py does the same. */
export function wished(asked, [w, h], list, most = 4.2) {
    const said = withoutHr(asked);
    const text = plainly(said);

    if (!text || text === "preset") {
        return null;
    }

    const exact = text.match(EXACT);
    const named = !exact && (list?.sizes ?? []).find((s) => s.width && s.height && called(s.label) === called(said));

    let size;

    if (exact) {
        size = [exact[1], exact[2]].map((n) => Math.floor(Number(n) / 8 + 0.5) * 8);
    } else if (named) {
        size = [named.width, named.height];
    } else {
        if (
            (text === "square" && Math.abs(w - h) <= 0.05 * h) ||
            (text === "portrait" && h > 1.05 * w) ||
            (text === "landscape" && w > 1.05 * h)
        ) {
            return null;
        }

        const ratio = (SHAPES[text] ?? text).match(
            /(?<![\d.])(\d{1,2}(?:\.\d+)?)\s*[:/]\s*(\d{1,2}(?:\.\d+)?)(?![\d.])/
        );

        let x = Number(ratio?.[1]);
        let y = Number(ratio?.[2]);

        if (!x || !y) {
            return undefined;
        }

        if ((/portrait|vertical/.test(text) && x > y) || (text.includes("landscape") && x < y)) {
            [x, y] = [y, x];
        } // “Portrait 3:2” means 2:3.

        const found = (list?.sizes ?? []).find((s) => {
            const m = String(s.label ?? "").match(/(\d+(?:\.\d+)?):(\d+(?:\.\d+)?)/);

            return s.width && s.height && m && Number(m[1]) * y === Number(m[2]) * x;
        });

        const step = list?.step || 64;

        size = found
            ? [found.width, found.height]
            : [x / y, y / x].map((by) => Math.max(64, Math.floor(Math.sqrt(w * h * by) / step + 0.5) * step));
    }

    return size.every((n) => n >= 64 && n <= 4096) && size[0] * size[1] <= most * 1e6 ? size : undefined;
}

/** A fixed size for the hires fix was meant for the size of the preset. For another one it is as many times larger. plugin.py does the same. */
export function byScale(preset, [w, h]) {
    const x = preset?.hires_width || 0;
    const y = preset?.hires_height || 0;

    if (!x && !y) {
        return {};
    }

    const times = x && y ? Math.sqrt((x * y) / (w * h)) : x ? x / w : y / h;

    return {
        hires_width: 0,
        hires_height: 0,
        hires_scale: Math.min(4, Math.max(1, Math.floor(times * 100 + 0.5) / 100))
    };
}

/** "960x1680", as somebody types it. */
export function typedSize(text) {
    const m = String(text ?? "").match(/^\s*(\d{2,4})\s*[x×*, ]\s*(\d{2,4})\s*$/i);

    return m && [m[1], m[2]].map((n) => Math.min(4096, Math.max(64, Math.round(Number(n) / 8) * 8)));
}

/** What can be typed for a hires fix at a prompt: its key, name, limits, and whether it is a whole number. plugin.py has the same limits. */
export const HIRES = [
    ["hires_scale", "Upscale by", 1, 4],
    ["denoising", "Denoising", 0, 1],
    ["hires_steps", "Hires steps", 0, 150, true],
    ["hires_cfg", "Hires CFG", 1, 30]
];

/** The typed texts as numbers within their limits. What is empty stays as in the preset. */
export function ownHires(typed) {
    const out = {};

    for (const [key, , least, most, whole] of HIRES) {
        const text = String(typed?.[key] ?? "")
            .trim()
            .replace(",", ".");

        const n = Number(text);

        if (text && !Number.isNaN(n)) {
            out[key] = Math.min(most, Math.max(least, whole ? Math.round(n) : n));
        }
    }

    if (typed?.upscaler) {
        out.upscaler = typed.upscaler;
    }

    return out;
}

/** What a quick hires fix changes in a preset. plugin.py does the same. */
export function hiresOver(pick, list, typed) {
    if (pick === "on" || pick === "off") {
        return { hires: pick === "on" };
    }

    if (pick === "own") {
        const own = ownHires(typed);

        return { ...own, hires: true, ...(own.hires_scale ? { hires_width: 0, hires_height: 0 } : {}) };
    }

    const own = (list ?? []).find((h) => h.id === pick);

    if (!own) {
        return {};
    }

    const { id, name, ...rest } = own;

    return { ...rest, hires: true, hires_width: 0, hires_height: 0 };
}

/** What a preset comes to, each with the part of the preset it belongs to. */
export function facts(preset, general) {
    const get = (key) => preset?.[key] ?? general[key];
    const w = get("width");
    const h = get("height");
    const out = [];

    if (preset?.checkpoint) {
        out.push([
            "model",
            preset.shown?.trim() ||
                preset.checkpoint
                    .replace(/\s*\[\w+\]$/, "")
                    .split(/[\\/]/)
                    .pop()
                    .replace(/\.(safetensors|ckpt|gguf|sft)$/i, "")
        ]);
    }

    let size = `${w} × ${h}`;

    if (preset?.hires) {
        const x = preset.hires_width || 0;
        const y = preset.hires_height || 0;
        const by = preset.hires_scale ?? 2;

        size += ` → ${x || y ? `${round64(x || (y * w) / h)} × ${round64(y || (x * h) / w)}` : `${round64(w * by)} × ${round64(h * by)}`}`;
    }

    out.push(
        [preset?.hires ? "hires" : "image", size],
        ["image", `${get("steps")} steps`],
        ["image", `CFG ${get("cfg")}`]
    );

    if (preset?.shift !== undefined) {
        out.push(["image", `${preset.kind === "Flux.1" ? "Distilled CFG" : "Shift"} ${preset.shift}`]);
    }

    if (preset?.frames > 1) {
        out.push(["image", `${preset.frames} frames`]);
    }

    if (preset?.variation > 0) {
        out.push(["vary", `Variation ${preset.variation}`]);
    }

    const found = preset?.adetailer ? (preset.detectors ?? []).filter((d) => d.model && !d.off).length : 0;

    if (found) {
        out.push(["detail", found > 1 ? `ADetailer × ${found}` : "ADetailer"]);
    }

    if (preset?.count > 1 || preset?.batch > 1) {
        out.push([
            "image",
            preset.count > 1 && preset.batch > 1
                ? `${preset.count} × ${preset.batch} pictures`
                : `${preset.count > 1 ? preset.count : preset.batch} pictures`
        ]);
    }

    return out;
}

/** The name of a prompt in this chat, which all its versions have. */
export const idOf = (props) =>
    String(props.id ?? "")
        .trim()
        .toLowerCase()
        .replace(/[\s_]+/g, "-");

export const summary = (preset, general) =>
    facts(preset, general)
        .map(([, text]) => text)
        .join(" · ");

/** Splits a prompt into the pieces one can act on, with everything between them kept, so that joining them gives the same text.
 *  Tags are parted by commas. Sentences are parted at their ends too. Brackets, as in (red hair, long:1.2), stay whole. */
export function piecesOf(text) {
    const out = [];

    let depth = 0;
    let from = 0;

    const cut = (to) => {
        const part = text.slice(from, to);
        const core = part.trim();

        if (!core) {
            if (part) {
                out.push({ text: part, gap: true });
            }
        } else {
            const at = part.indexOf(core);

            if (at) {
                out.push({ text: part.slice(0, at), gap: true });
            }

            out.push({ text: core, kind: kindOf(core) });

            if (at + core.length < part.length) {
                out.push({ text: part.slice(at + core.length), gap: true });
            }
        }

        from = to;
    };

    for (let i = 0; i < text.length; i++) {
        const c = text[i];

        if (c === "\\") {
            i++;
        } else if (
            !depth &&
            text.startsWith("BREAK", i) &&
            !/\w/.test(text[i - 1] ?? " ") &&
            !/\w/.test(text[i + 5] ?? " ")
        ) {
            cut(i);
            out.push({ text: "BREAK", kind: "break" });
            from = i + 5;
            i += 4;
        } else if ("([<".includes(c)) {
            depth++;
        } else if (")]>".includes(c)) {
            depth = Math.max(0, depth - 1);
        } else if (!depth && (c === "," || c === "\n" || (/[.;!?]/.test(c) && /\s/.test(text[i + 1] ?? " ")))) {
            cut(i);
            from = i + 1;
            out.push({ text: c, gap: true });
        }
    }

    cut(text.length);
    return out;
}

/** Comma-separated tags, or ordinary sentences? */
export function isTags(text) {
    if (/[.!?](\s|$)/.test(text)) {
        return false;
    }

    const parts = piecesOf(text).filter((p) => !p.gap);

    return parts.length > 3 && parts.reduce((n, p) => n + p.text.split(WORDS).length, 0) / parts.length <= 4;
}

const same = (text) =>
    text
        .replace(/^\((.*):[\d.]+\)$/s, "$1")
        .replace(/[()[\]]/g, "")
        .toLowerCase()
        .replace(/\s+/g, " ")
        .trim();

/** What is new in a prompt and what is gone, or null if the two have little in common. `always`: they are known to be versions of one prompt. */
export function changesBetween(before, now, always = false) {
    const words = (t) =>
        new Set(
            piecesOf(t)
                .filter((p) => !p.gap)
                .map((p) => p.text)
        );

    const old = words(before);
    const next = words(now);

    if (before === now || !old.size || !next.size) {
        return null;
    }

    const alike = (a, b) => {
        const x = new Set(same(a).split(" "));
        const y = new Set(same(b).split(" "));

        return [...x].filter((w) => y.has(w)).length / Math.max(x.size, y.size);
    };

    const added = [...next].filter((p) => !old.has(p));
    const gone = [...old].filter((p) => !next.has(p));

    // A long sentence with one word changed is still the same prompt.
    const kept = [...next].filter((p) => old.has(p) || [...old].some((o) => alike(o, p) >= 0.5)).length;

    return !always && kept / next.size < 0.4 ? null : { added: new Set(added), gone };
}

/** Whether at least half of the words of both are the same, so that showing what changed says something. */
export function muchAlike(before, now) {
    const [old, next] = [before, now].map((t) => new Set(t.split(WORDS).map(bare).filter(Boolean)));

    return [...next].filter((w) => old.has(w)).length >= Math.max(old.size, next.size) / 2;
}

const bare = (word) => word.toLowerCase().replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");

/** A piece in runs of words, each new or known from the piece among `others` that is most alike. All is new when none is. */
export function newWords(piece, others) {
    const own = piece.split(/(\s+)/);
    const names = new Set(own.map(bare).filter(Boolean));

    let best = null;
    let most = 0.3;

    for (const other of others) {
        const words = new Set(other.split(WORDS).map(bare).filter(Boolean));
        const share = [...names].filter((w) => words.has(w)).length / Math.max(names.size, words.size);

        if (share >= most) {
            [best, most] = [words, share];
        }
    }

    const runs = [];

    for (const part of own) {
        const fresh = bare(part) ? !best?.has(bare(part)) : null; // Spaces go with what stands before them.

        if (runs.length && (fresh === null || fresh === runs.at(-1).fresh)) {
            runs.at(-1).text += part;
        } else {
            runs.push({ text: part, fresh: fresh ?? false });
        }
    }

    // The space after new words is not new.
    return runs.flatMap((r) => {
        const end = r.fresh ? r.text.match(/\s+$/)?.[0] : "";

        return end
            ? [
                  { text: r.text.slice(0, -end.length), fresh: true },
                  { text: end, fresh: false }
              ]
            : [r];
    });
}

/** (tag:1.1), as Stable Diffusion reads it. */
export function weigh(piece, by) {
    const found =
        piece.match(/^\((.*):([\d.]+)\)$/s) ??
        (/^\([^()]*\)$/s.test(piece) ? [0, piece.slice(1, -1), 1.1] : [0, piece, 1]);

    const weight = Math.round(Math.min(2, Math.max(0.1, Number(found[2]) + by)) * 10) / 10;

    return weight === 1 ? found[1] : `(${found[1]}:${weight})`;
}

/** Takes a piece out, with the comma that belonged to it. */
export function without(pieces, at) {
    const rest = pieces.slice();

    let from = at;
    let count = 1;

    while (rest[from + count]?.gap && !rest[from + count].text.includes("\n") && count < 3) {
        count++;
    }

    if (from + count >= rest.length) {
        while (rest[from - 1]?.gap && !rest[from - 1].text.includes("\n")) {
            from--;
            count++;
        }
    }

    rest.splice(from, count);
    return rest.map((p) => p.text).join("");
}

/** The part of some runs from one place to another. */
export function cutRuns(runs, from, to) {
    let at = 0;

    return runs.flatMap((r) => {
        const text = r.text.slice(Math.max(0, from - at), Math.max(0, to - at));

        at += r.text.length;
        return text ? [{ ...r, text }] : [];
    });
}

const nameOnly = (name) => name.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, "");

const asWords = (text) =>
    new RegExp(`(?<![\\p{L}\\p{N}])${text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?![\\p{L}\\p{N}])`, "iu");

const SIZE_NAME =
    /^(?:image|picture|photo|frame|canvas|output|aspect)?\s*(?:size|shape|format|aspect|ratio|orientation|resolution|dimensions?)(?:\s*ratio)?$/;

const PIXELS = /\d{3,5}\s*[x×*]\s*\d{3,5}/i;
const isSizeName = (name) => SIZE_NAME.test(name.toLowerCase().replace(/[_-]/g, " ").trim());

/** The option of a PromptMixer that is the size of the picture, such as "Shape" with "Portrait — 9:16", or null, and the template without its place.
 *  "Face shape" or a time such as "10:30" is none. mixing.py of the terminal does the same. */
export function sizeOption(template, values) {
    const means = (v) => PIXELS.test(v) || /(?<![\d.])\d{1,2}(?:\.\d+)?\s*[:/]\s*\d/.test(v) || plainly(v) in SHAPES;
    const name = Object.keys(values).find((n) => isSizeName(n) && values[n].length && values[n].every(means)) ?? null;

    if (name === null) {
        return [null, template];
    }

    const others = Object.keys(values).filter((n) => n !== name);

    const mine = (place) =>
        nameOnly(place) === nameOnly(name) ||
        (isSizeName(place) && !others.some((n) => nameOnly(n) === nameOnly(place))) ||
        place.split("|").some((p) => values[name].some((v) => nameOnly(v) === nameOnly(p)));

    // With the comma before it, or the one after it at the beginning.
    const place = /,?\s*(?:\{\{([^{}]+)\}\}|\{([^{}]+)\})/g;
    const rest = template.replace(place, (whole, a, b) => (mine((a ?? b).trim()) ? "" : whole));

    return [name, rest.replace(/^[\s,]+/, "")];
}

/** What such an option says, for `wished`. */
export const sizeSaid = (value) => value.match(PIXELS)?.[0] ?? value;

/** The template of a PromptMixer with what was picked. `values` has all of each option. Models do not always name a place just as its option, or leave it out.
 *  A choice always has to show in the prompt, so each option finds its place by name, by its values, as the only one left, or goes to the end. */
export const filled = (template, picks, values) =>
    filledParts(template, picks, values)
        .map((p) => p.text)
        .join("");

/** The same in parts, `name` with those that an option filled. */
export function filledParts(template, picks, values = {}) {
    const place = /\{\{([^{}]+)\}\}|\{([^{}]+)\}/g;
    const names = Object.keys(picks);
    const left = new Set(names);
    const given = new Map();

    const places = [...new Set([...template.matchAll(place)].map((m) => (m[1] ?? m[2]).trim()))];
    const byName = (p, n) => nameOnly(p) === nameOnly(n);

    const give = (fits) => {
        for (const p of places) {
            const name = given.has(p) ? undefined : names.find((n) => (left.has(n) || fits === byName) && fits(p, n));

            if (name !== undefined) {
                given.set(p, name);
                left.delete(name);
            }
        }
    };

    give(byName);
    give((p, n) => p.split("|").some((v) => (values[n] ?? []).some((x) => nameOnly(x) === nameOnly(v)))); // {red|blue}

    give((p, n) =>
        [
            [p, n],
            [n, p]
        ].some(([a, b]) => nameOnly(a).length > 2 && nameOnly(b).startsWith(nameOnly(a)))
    ); // {light} for "lighting"

    // {angle} for "Camera angle", {lights} for "Lighting": one word of each begins alike.
    const words = (name) =>
        name
            .toLowerCase()
            .split(/[^\p{L}\p{N}]+/u)
            .filter((w) => w.length > 2);

    const kin = (a, b) => {
        let n = 0;

        while (n < a.length && a[n] === b[n]) {
            n++;
        }

        return n >= Math.min(4, a.length, b.length) && n >= Math.min(a.length, b.length) - 2;
    };

    give((p, n) => words(p).some((a) => words(n).some((b) => kin(a, b))));

    // The rest have other names altogether, such as {hero} for "Subject". They come in the same order in both.
    if (left.size) {
        give((p) => !p.includes("|"));
    }

    // The values are put in last, so that nothing in them is taken for a place.
    const spots = [];
    const keep = (name) => `\u0001${spots.push({ text: picks[name], name }) - 1}\u0001`;

    let text = template.replace(place, (whole, a, b) => {
        const name = given.get((a ?? b).trim());

        return name === undefined ? ((a ?? b).includes("|") ? whole : (a ?? b)) : keep(name);
    }); // A place that nothing fills is a word, as Forge would read the braces too.

    for (const name of left) {
        const written = [`[${name}]`, `<${name}>`, `$${name}`].find((w) =>
            text.toLowerCase().includes(w.toLowerCase())
        );

        // Or the template is a whole prompt, with one of the values in it already.
        const there = written
            ? null
            : [...(values[name] ?? [])]
                  .sort((a, b) => b.length - a.length)
                  .map((v) => v && asWords(v).exec(text))
                  .find(Boolean);

        const at = written ? text.toLowerCase().indexOf(written.toLowerCase()) : there ? there.index : -1;

        if (at >= 0) {
            text = text.slice(0, at) + keep(name) + text.slice(at + (written ?? there[0]).length);
        } else {
            text = `${text.replace(/[\s,]+$/, "")}, ${keep(name)}`;
        }
    }

    return text
        .split("\u0001")
        .map((part, n) => (n % 2 ? spots[part] : { text: part }))
        .filter((p) => p.text);
}

export default function components({
    React,
    h,
    z,
    define,
    Icon,
    IconButton,
    CopyButton,
    Made,
    useBlock,
    useSaved,
    useFolded,
    useMenu
}) {
    const { useState, useMemo, useRef, useEffect } = React;

    /** The prompt with its pieces to click. Commas are faint, and what a piece does gives it its colour. Sentences are left as text. */
    const COLOURS = { "Whole phrases": "phrase", Green: "green", None: "none" }; // Else word by word.

    function Viewer({ text, colours, added, gone = [], picked, onPick, label, fills, onFill }) {
        const pieces = useMemo(() => piecesOf(text), [text]);

        const how = COLOURS[colours] ?? "word";
        const byMeaning = how === "word" || how === "phrase";

        const told = (runs) =>
            runs.map((r, n) =>
                r.about ? h("span", { key: n, className: `is-${r.about}`, title: SAID[r.about] }, r.text) : r.text
            );

        let place = 0; // Where the next piece begins in the text.

        /** What is new cuts through a phrase without changing its colour. */
        const drawn = (p) => {
            const from = place;
            const to = (place += p.text.length);

            if (fills) {
                const cuts = [
                    ...new Set([from, to, ...fills.flatMap((f) => [f.from, f.to]).filter((x) => x > from && x < to)])
                ].sort((a, b) => a - b);

                const runs =
                    byMeaning && (p.kind === "plain" || p.kind === "sentence")
                        ? aboutRuns(p.text, how === "phrase")
                        : [{ text: p.text }];

                return cuts.slice(1).map((end, n) => {
                    const start = cuts[n];
                    const fill = fills.find((f) => f.from <= start && f.to >= end);

                    return fill
                        ? h(
                              "mark",
                              {
                                  key: n,
                                  className: `forge-tone-${fill.tone}${start === fill.from ? " first" : ""}${end === fill.to ? " last" : ""}${fill.hot ? " hot" : ""}`,
                                  title: `${fill.name}\nClick for its choices`,
                                  onClick: () => onFill(fill.of)
                              },
                              p.text.slice(start - from, end - from)
                          )
                        : h(React.Fragment, { key: n }, told(cutRuns(runs, start - from, end - from)));
                });
            }

            const runs =
                byMeaning && (p.kind === "plain" || p.kind === "sentence")
                    ? aboutRuns(p.text, how === "phrase")
                    : [{ text: p.text }];

            if (!added?.has(p.text)) {
                return told(runs);
            }

            let at = 0;

            return newWords(p.text, gone).map((r, n) => {
                const part = told(cutRuns(runs, at, (at += r.text.length)));

                return r.fresh
                    ? h("ins", { key: n, title: "New since the last version" }, part)
                    : h(React.Fragment, { key: n }, part);
            });
        };

        return h(
            "p",
            { className: `forge-text ${isTags(text) ? "tags" : "prose"} by-${how}`, "aria-label": label },
            pieces.map((p, i) =>
                p.gap
                    ? h("span", { key: i, className: "gap" }, fills ? drawn(p) : p.text)
                    : h(
                          "span",
                          {
                              // Not a button element, because those do not wrap like text.
                              key: i,
                              className:
                                  how === "green" && p.text.includes("(") && p.text.includes(")")
                                      ? `${p.kind} bracket`
                                      : p.kind,
                              title: WHAT[p.kind] ?? (onPick ? "Click to change this part" : undefined),
                              ...(onPick
                                  ? {
                                        role: "button",
                                        tabIndex: 0,
                                        "aria-pressed": picked === i,
                                        onClick: () => onPick(picked === i ? null : i),
                                        onKeyDown: (e) => {
                                            if (e.key === "Enter" || e.key === " ") {
                                                e.preventDefault();
                                                onPick(picked === i ? null : i);
                                            }
                                        }
                                    }
                                  : {})
                          },
                          drawn(p)
                      )
            )
        );
    }

    const MAX_SEED = 4294967295;
    const LAST = "forge.preset"; // The one picked last in this browser goes on for the next prompts.

    const LAST_EDIT = "forge.edit"; // The same for edits.

    const recall = (key) => {
        try {
            return localStorage.getItem(key);
        } catch {
            return null;
        }
    };

    const remember = (key, id) => {
        try {
            localStorage.setItem(key, id);
        } catch {
            /* Then only here. */
        }
    };

    /** The seed of a card. Empty is another one each time, and the one of the last picture can be kept. */
    const Seed = ({ title, why, empty, value, last, whyKeep = "", disabled, onChange }) =>
        h(
            "span",
            { className: "forge-seed" },
            h(
                "label",
                { title: why },
                "Seed",
                h("input", {
                    type: "text",
                    inputMode: "numeric",
                    "aria-label": `Seed for ${title}`,
                    placeholder: empty,
                    value,
                    disabled,
                    onChange: (e) => {
                        const typed = e.target.value.replace(/\D/g, "").slice(0, 10);

                        onChange(typed && String(Math.min(Number(typed), MAX_SEED)));
                    }
                })
            ),
            value !== ""
                ? h(IconButton, {
                      icon: "close",
                      size: 13,
                      label: "Back to a random seed",
                      onClick: () => onChange("")
                  })
                : last !== undefined &&
                      h(IconButton, {
                          icon: "lock",
                          size: 13,
                          label: `Keep the last seed (${last})${whyKeep}`,
                          "aria-label": "Keep the last seed",
                          onClick: () => onChange(String(last))
                      })
        );

    const PresetPick = ({ title, presets, none, value, disabled, onChange }) =>
        h(
            "select",
            {
                "aria-label": `Preset for ${title}`,
                title: "Preset",
                value,
                disabled,
                onChange: (e) => onChange(e.target.value)
            },
            presets.map((p) => h("option", { key: p.id, value: p.id }, p.name)),
            none && h("option", { value: "" }, none)
        );

    /** The name of a card, which folds it like the button before it. */
    const FoldTitle = ({ title, folded, onFold, children }) =>
        h(
            React.Fragment,
            null,
            h(IconButton, {
                icon: folded ? "right" : "down",
                size: 15,
                label: `${folded ? "Unfold" : "Fold"} ${title}`,
                "aria-expanded": !folded,
                onClick: () => onFold(!folded)
            }),
            h("h4", { className: "forge-fold", onClick: () => onFold(!folded) }, title, children)
        );

    /** The words a set wants to change that are not in the text it starts from. */
    const Missing = ({ texts, from }) =>
        texts.length > 0 &&
        h(
            "p",
            { className: "hint", role: "status" },
            `${texts.map((t) => `“${t.slice(0, 80)}”`).join(" and ")} ${texts.length > 1 ? "do" : "does"} not stand in the ${from}, so nothing was changed for it.`
        );

    /** The names Forge has, asked for once they are needed. Without them, those in the settings. */
    function useUpscalers(block, wanted) {
        const [found, setFound] = useState([]);

        useEffect(() => {
            let here = true;

            if (wanted) {
                void block.choices().then((lists) => here && setFound(lists.upscalers ?? []));
            }

            return () => {
                here = false;
            };
        }, [wanted]);

        return found.length
            ? found
            : [...(block.settings.presets ?? []), ...(block.settings.quick_hires ?? [])].flatMap(
                  (p) => p.upscaler || []
              );
    }

    const MOST = 4; // More pictures than that only confuse the models there are.

    /** The buttons that start something, the main one last. */
    const Go = ({ actions, off, go }) =>
        h(
            "span",
            { className: "forge-go" },
            [...actions.slice(1), ...actions.slice(0, 1)].map((a) =>
                a.attach === "reference"
                    ? h(IconButton, {
                          key: a.id,
                          icon: "hash",
                          size: 15,
                          label: `${a.label}\n${a.hint}`,
                          "aria-label": a.label,
                          className: "forge-refer",
                          disabled: off,
                          onClick: () => void go(a.id)
                      })
                    : h(
                          "button",
                          {
                              key: a.id,
                              type: "button",
                              className: a === actions[0] ? "primary" : "",
                              title: a.hint,
                              disabled: off,
                              onClick: () => void go(a.id)
                          },
                          a.label
                      )
            )
        );

    /** Changes a picture that is there, by an instruction. The size comes from the picture. */
    function Edit({ props, within, onGrow }) {
        const now = useRef({});

        const title = props.title || "Edit";
        const written = props.text ?? "";
        const block = useBlock("forge");

        const [own, setOwn] = useSaved(`${title}: instruction`, null);
        const text = own ?? written;

        const [shut, setFolded] = useFolded("forge", title);
        const folded = !within && shut; // Inside a card with sets, that one folds.

        const [picks, setPicks] = useSaved(`${title}: pictures`, {});

        const [ownTags, setOwnTags] = useSaved(`${title}: which`, null);
        const [adding, setAdding] = useState(false);
        const [uploading, setUploading] = useState(false);

        const tags = ownTags ?? props.pictures ?? [];

        const [saved, setSaved] = useSaved(`${title}: preset`, null);
        const [picked, setQuality] = useSaved(`${title}: quality`, "asked");
        const [size_, setSize] = useSaved(`${title}: size`, "asked");

        const [seed, setSeed] = useSaved(`${title}: seed`, props.seed ?? "");

        const [count, setCount] = useSaved(
            `${title}: batches`,
            props.count > 1 ? String(Math.min(props.count, 16)) : ""
        );

        const [sent, setSent] = useState(false);
        const [real, setReal] = useState(null);

        const found = tags
            .map((tag) => ({ tag, ...block.picture(tag) }))
            .map((p) => ({
                ...p,
                one: p.images?.find((i) => i.tag === picks[p.tag]) ?? (p.images?.length === 1 ? p.images[0] : undefined)
            }));

        const spec = block.fields.find((f) => f.key === "presets");
        const all = (block.settings.presets ?? []).map((p) => settled(p, spec));
        const able = all.filter(canEdit);
        const hidden = block.settings.presets_off ?? [];
        const usual = usualOf(able, hidden);

        const results = block.results(title);
        const used = results.at(-1)?.data?.Preset;
        const by = (name) => able.find((p) => p.name === name)?.id;

        const last = recall(LAST_EDIT);
        const wanted = presetNamed(able, props.preset, hidden);

        const pick =
            [saved, wanted, by(used)].find((id) => id && able.some((p) => p.id === id)) ??
            [block.settings.default_edit, by(found[0]?.data?.Preset), last].find(
                (id) => id && usual.some((p) => p.id === id)
            ) ??
            usual[0]?.id ??
            "";

        const preset = able.find((p) => p.id === pick);
        const list = sizesFor(preset?.kind, block.settings.sizes);

        const qualities = (list?.qualities ?? []).filter((q) => q.label && q.megapixels);
        const sizes = (list?.sizes ?? []).filter((s) => s.label && s.width && s.height);

        const said = plainly(props.quality);

        const quality =
            picked !== "asked"
                ? picked
                : said === SOURCE
                  ? `auto:${SOURCE}`
                  : (qualities.find((q) => plainly(q.label) === said)?.label ?? "");

        const better =
            quality === `auto:${SOURCE}` ? { megapixels: SOURCE } : qualities.find((q) => q.label === quality);

        // Another shape than that of the picture, by the model or by hand.
        const wish = real ? wished(props.size, editSize(...real), list, block.settings.megapixels || undefined) : null;
        const listed = sizes.find((s) => s.label === size_);

        const other = size_ === "asked" ? wish : listed ? [listed.width, listed.height] : null;
        const inList = other && sizes.some((s) => s.width === other[0] && s.height === other[1]);

        const exact = size_ === "asked" && picked === "asked" && EXACT.test(plainly(withoutHr(props.size)));

        const reshaped = (q) =>
            sized(other, q?.megapixels === SOURCE || exact ? undefined : q, list, inList).map((n) =>
                Math.max(64, Math.floor(n / 16 + 0.5) * 16)
            );

        const sizeWith = (megapixels, q) => (other ? reshaped(q) : editSize(...real, megapixels)).join(" × ");

        const size = real && (other ? reshaped(better) : editSize(...real, better?.megapixels));
        const suffix = preset?.edit_suffix?.trim();

        const steps = preset?.edit_steps ?? preset?.steps ?? block.settings.steps;
        const cfg = preset?.edit_cfg ?? preset?.cfg ?? block.settings.cfg;

        const lacks = !preset || !text.trim() || !found.length || found.some((p) => !p.one);
        const off = block.live || sent || lacks;

        const lastSeed = results.filter((e) => e.status === "done" && e.data?.Seed !== undefined).at(-1)?.data.Seed;

        const go = async (action, together) => {
            setSent(true);
            const scene = found[0].tag.match(/^forge:(.+?)-\d+(?:\.\d+)?$/)?.[1];

            await block.run(action, {
                text,
                title,
                source: title,
                pictures: found.map((p) => p.one.tag),
                data: {
                    preset: pick,
                    ...(scene ? { id: scene } : {}),
                    ...(together?.press ? { press: together.press } : {}),
                    ...(seed !== "" ? { seed: Number(seed) } : together ? { seed: together.seed } : {}),
                    ...(count === "" ? {} : { count: Number(count) }),
                    ...(other ? { width: size[0], height: size[1] } : better ? { megapixels: better.megapixels } : {})
                }
            });

            setSent(false);
        };

        // Another shape is only known once the picture is there to be measured.
        (
            within?.tell ??
            ((t) => {
                now.current = t;
            })
        )({
            go,
            preset: pick,
            ready: !lacks && (!!real || (!props.size && size_ === "asked")),
            text,
            tags: found.map((p) => p.one?.tag ?? p.tag),
            picked: {
                ...(saved && preset ? { preset: preset.name } : {}),
                ...(size_ === "asked" ? {} : { size: listed ? `${listed.width}x${listed.height}` : "" }),
                ...(picked === "asked" ? {} : { quality: picked === `auto:${SOURCE}` ? SOURCE : picked }),
                ...(seed === (props.seed ?? "") || seed === "" ? {} : { seed: Number(seed) })
            }
        });

        const others = adding ? block.pictures().filter((p) => !found.some((f) => f.one?.tag === p.tag)) : [];

        const bring = async (files) => {
            setUploading(true);

            try {
                const added = [];

                for (const file of [...files].slice(0, MOST - found.length)) {
                    added.push(await block.add(file));
                }

                setOwnTags([...tags, ...added]);
                setAdding(false);
            } catch (error) {
                block.notify(error.message);
            }

            setUploading(false);
        };

        const swap = (n, to) => {
            const next = [...tags];

            [next[n], next[to]] = [next[to], next[n]];
            setOwnTags(next);
        };

        const made = !within && h(Made, { key: "made", plugin: "forge", source: title, folded });

        return h(
            "section",
            {
                className: `forge-prompt forge-edit${within ? " within" : ""}`,
                "aria-label": title,
                "data-card": title,
                hidden: within?.hidden
            },
            h(
                "header",
                null,
                within
                    ? h("h4", null, within.title)
                    : h(FoldTitle, { title, folded, onFold: setFolded }, title !== "Edit" && h("small", null, "Edit")),
                !folded &&
                    ((own !== null && own !== written && written) ||
                        (ownTags && props.pictures?.length && ownTags.join() !== props.pictures.join())) &&
                    h(IconButton, {
                        icon: "undo",
                        size: 15,
                        label: "Undo my changes",
                        onClick: () => {
                            setOwn(null);
                            setOwnTags(null);
                        }
                    }),
                !folded &&
                    onGrow &&
                    !block.live &&
                    found.length > 0 &&
                    h(IconButton, {
                        icon: "plus",
                        size: 15,
                        label: "Several edits of this picture\nEach with an instruction, a size or a preset of its own",
                        "aria-label": "Several edits of this picture",
                        onClick: () => onGrow({ text, pictures: now.current.tags, ...now.current.picked })
                    }),
                within?.remove &&
                    h(IconButton, { icon: "trash", size: 15, label: "Take this set out", onClick: within.remove }),
                h(CopyButton, { label: "Copy the instruction", text: () => text })
            ),
            within && h(Missing, { texts: within.missing, from: "instruction" }),
            !folded &&
                h(
                    React.Fragment,
                    null,
                    h(
                        "div",
                        { className: "forge-change" },
                        h(
                            "div",
                            { className: "forge-from" },
                            !found.length && !block.live && h("p", { className: "hint" }, "No picture is named here."),
                            found.map((p, n) =>
                                h(
                                    "figure",
                                    { key: `${p.tag} ${n}` },
                                    p.one
                                        ? h("img", {
                                              src: p.one.url,
                                              alt:
                                                  found.length > 1
                                                      ? `Image ${n + 1}: ${p.label}`
                                                      : `To change: ${p.label}`,
                                              onLoad: (e) => {
                                                  if (!n) {
                                                      setReal([e.target.naturalWidth, e.target.naturalHeight]);
                                                  }
                                              }
                                          })
                                        : p.images?.length > 1
                                          ? h(
                                                "div",
                                                {
                                                    className: "forge-which",
                                                    role: "radiogroup",
                                                    "aria-label": `Which picture of #${p.tag}`
                                                },
                                                h("span", null, "Which one?"),
                                                p.images.map((i) =>
                                                    h(
                                                        "button",
                                                        {
                                                            key: i.tag,
                                                            type: "button",
                                                            role: "radio",
                                                            "aria-checked": false,
                                                            "aria-label": `#${i.tag}`,
                                                            onClick: () => setPicks({ ...picks, [p.tag]: i.tag })
                                                        },
                                                        h("img", { src: i.url, alt: "" })
                                                    )
                                                )
                                            )
                                          : !block.live &&
                                            h(
                                                "p",
                                                { className: "hint" },
                                                p.status === "running"
                                                    ? "This picture is still being made."
                                                    : `There is no picture #${p.tag} in this chat.`
                                            ),
                                    h(
                                        "figcaption",
                                        null,
                                        found.length > 1 && h("b", null, `Image ${n + 1} `),
                                        `#${p.one?.tag ?? p.tag}`,
                                        p.one &&
                                            p.images.length > 1 &&
                                            h(
                                                "button",
                                                {
                                                    type: "button",
                                                    className: "link",
                                                    onClick: () => {
                                                        const { [p.tag]: _, ...rest } = picks;

                                                        setPicks(rest);
                                                    }
                                                },
                                                "Another one"
                                            ),
                                        n === 0 && found.length > 1 && h("small", null, "This one is changed")
                                    ),
                                    !block.live &&
                                        h(
                                            "div",
                                            { className: "forge-order" },
                                            n > 0 &&
                                                h(IconButton, {
                                                    icon: "left",
                                                    size: 14,
                                                    label:
                                                        n === 1
                                                            ? `Make #${p.tag} the one to change`
                                                            : `Move #${p.tag} forward`,
                                                    onClick: () => swap(n, n - 1)
                                                }),
                                            n < found.length - 1 &&
                                                h(IconButton, {
                                                    icon: "right",
                                                    size: 14,
                                                    label: `Move #${p.tag} back`,
                                                    onClick: () => swap(n, n + 1)
                                                }),
                                            h(IconButton, {
                                                icon: "close",
                                                size: 14,
                                                label: `Take out #${p.tag}`,
                                                onClick: () => setOwnTags(tags.filter((_, i) => i !== n))
                                            })
                                        )
                                )
                            ),
                            !block.live &&
                                found.length < MOST &&
                                h(
                                    "button",
                                    {
                                        type: "button",
                                        className: "forge-add",
                                        "aria-expanded": adding,
                                        title: "Another picture, from this chat or from your computer, to take something from. Call them image 1, image 2 in the instruction.",
                                        onClick: () => setAdding(!adding)
                                    },
                                    h(Icon, { name: "plus", size: 16 }),
                                    found.length ? "Add a picture" : "Choose a picture"
                                )
                        ),
                        adding &&
                            !block.live &&
                            found.length < MOST &&
                            h(
                                "div",
                                { className: "forge-choose", role: "group", "aria-label": "Pictures of this chat" },
                                h(
                                    "label",
                                    {
                                        className: "forge-add",
                                        title: "It is added to this chat, with an id of its own"
                                    },
                                    h(Icon, { name: "picture", size: 16 }),
                                    uploading ? "Adding…" : "Upload",
                                    h("input", {
                                        type: "file",
                                        accept: "image/*",
                                        multiple: true,
                                        "aria-label": "Upload a picture",
                                        disabled: uploading,
                                        onChange: (e) => {
                                            const files = [...e.target.files];

                                            e.target.value = "";

                                            if (files.length) {
                                                void bring(files);
                                            }
                                        }
                                    })
                                ),
                                others.map((p) =>
                                    h(
                                        "button",
                                        {
                                            key: p.tag,
                                            type: "button",
                                            title: `${p.label}\n#${p.tag}`,
                                            "aria-label": `Add #${p.tag}`,
                                            onClick: () => {
                                                setOwnTags([...tags, p.tag]);
                                                setAdding(false);
                                            }
                                        },
                                        h("img", { src: p.url, alt: "", loading: "lazy" })
                                    )
                                )
                            ),
                        h(
                            "label",
                            { className: "forge-say" },
                            h("span", null, "What to change"),
                            h("textarea", {
                                rows: 3,
                                value: text,
                                disabled: block.live,
                                "aria-label": `Instruction for ${title}`,
                                placeholder:
                                    "Change the car's red paint to deep metallic blue.\nKeep everything else as it is.",
                                onChange: (e) => setOwn(e.target.value)
                            }),
                            suffix
                                ? h(
                                      "small",
                                      { title: "From the preset. It goes on a line of its own after the instruction." },
                                      suffix
                                  )
                                : preset?.kind === "Anima" &&
                                      h(
                                          "small",
                                          null,
                                          "Anima usually needs an edit LoRA. Enter it in the preset, under Edit."
                                      )
                        )
                    ),
                    able.length > 0 &&
                        props.preset &&
                        !wanted &&
                        !block.live &&
                        h(
                            "p",
                            { className: "hint", role: "status" },
                            presetNamed(able, props.preset)
                                ? turnedOff(props.preset, preset)
                                : `There is no preset “${String(props.preset).slice(0, 80)}” that can edit, so this takes “${preset?.name}”.`
                        ),
                    able.length === 0
                        ? h(
                              "p",
                              { className: "hint", role: "status" },
                              "No preset can edit yet. Turn on “Supports edit” in a preset for Anima or Flux.2 Klein, in the settings of Forge."
                          )
                        : h(
                              React.Fragment,
                              null,
                              h(
                                  "div",
                                  { className: "forge-fields" },
                                  sizes.length > 0 &&
                                      h(
                                          "label",
                                          {
                                              title: "In place of the shape of the picture. Flux.2 Klein fills the new space. Anima cuts the picture to the shape."
                                          },
                                          "Size",
                                          h(
                                              "select",
                                              {
                                                  "aria-label": `Size for ${title}`,
                                                  value: listed || (size_ === "asked" && wish) ? size_ : "",
                                                  disabled: block.live,
                                                  onChange: (e) => setSize(e.target.value)
                                              },
                                              wish &&
                                                  h(
                                                      "option",
                                                      { value: "asked" },
                                                      `As the model chose, ${wish.join(" × ")}`
                                                  ),
                                              h("option", { value: "" }, "As the picture"),
                                              sizes.map((s) =>
                                                  h(
                                                      "option",
                                                      { key: s.id, value: s.label },
                                                      `${s.label}, ${s.width} × ${s.height}`
                                                  )
                                              )
                                          )
                                      ),
                                  h(
                                      "label",
                                      {
                                          title: "The shape stays that of the picture. Match Aspect Ratio makes it about 1.05 megapixels, Match Source keeps its size. More pixels take longer and need more memory."
                                      },
                                      "Quality",
                                      h(
                                          "select",
                                          {
                                              "aria-label": `Quality for ${title}`,
                                              value: better && !(other && better.megapixels === SOURCE) ? quality : "",
                                              disabled: block.live,
                                              onChange: (e) => setQuality(e.target.value)
                                          },
                                          h(
                                              "option",
                                              { value: "" },
                                              other
                                                  ? `Auto, ${sizeWith()}`
                                                  : `Auto (Match Aspect Ratio)${real ? `, ${sizeWith()}` : ""}`
                                          ),
                                          !other &&
                                              h(
                                                  "option",
                                                  { value: `auto:${SOURCE}` },
                                                  `Auto (Match Source)${real ? `, ${sizeWith(SOURCE)}` : ""}`
                                              ),
                                          qualities.map((q) =>
                                              h(
                                                  "option",
                                                  { key: q.id, value: q.label },
                                                  `${q.label}${real ? `, ${sizeWith(q.megapixels, q)}` : ""}`
                                              )
                                          )
                                      )
                                  ),
                                  h(Seed, {
                                      title,
                                      why: "Another seed gives another try at the same change.",
                                      empty: "random",
                                      value: seed,
                                      last: lastSeed,
                                      disabled: block.live,
                                      onChange: setSeed
                                  }),
                                  h(
                                      "label",
                                      { title: "Several tries, one after another, each with another seed" },
                                      "Batches",
                                      h("input", {
                                          type: "text",
                                          inputMode: "numeric",
                                          "aria-label": `Batches for ${title}`,
                                          placeholder: "1",
                                          value: count,
                                          disabled: block.live,
                                          onChange: (e) => {
                                              const typed = Number(e.target.value.replace(/\D/g, "").slice(0, 2));

                                              setCount(typed ? String(Math.min(typed, 16)) : "");
                                          }
                                      })
                                  )
                              ),
                              h(
                                  "footer",
                                  null,
                                  h(PresetPick, {
                                      title,
                                      presets: able,
                                      value: pick,
                                      disabled: block.live,
                                      onChange: (id) => {
                                          setSaved(id);
                                          remember(LAST_EDIT, id);
                                      }
                                  }),
                                  within
                                      ? h(
                                            "button",
                                            { type: "button", disabled: off, onClick: () => void go("edit") },
                                            "Only this one"
                                        )
                                      : h(Go, { actions: block.actions.filter((a) => a.for === "ImageEdit"), off, go })
                              ),
                              h(
                                  "p",
                                  { className: "forge-state" },
                                  h(
                                      "span",
                                      { className: "model" },
                                      facts(preset, block.settings).find(([of]) => of === "model")?.[1] ?? preset.kind
                                  ),
                                  size && h("span", { className: "image" }, size.join(" × ")),
                                  h("span", { className: "image" }, `${steps} steps`),
                                  h("span", { className: "image" }, `CFG ${cfg}`)
                              )
                          )
                ),
            made
        );
    }

    const turnedOff = (said, preset) =>
        `The model asked for the preset “${String(said).slice(0, 80)}”, which is turned off in this chat, so this takes ${preset?.name ? `“${preset.name}”` : "none"}.`;

    /** The id of the preset that a card uses. */
    const pickFor = (block, title, saved, wanted) => {
        const presets = block.settings.presets ?? [];
        const off = block.settings.presets_off ?? [];
        const usual = usualOf(presets, off);
        const among = (list) => (id) => id !== null && (id === "" || list.some((p) => p.id === id));

        // A card shows what it was made with, whatever is picked further down later.
        const used = block.results(title).at(-1)?.data?.Preset;
        const own = presets.find((p) => p.name === used)?.id ?? null;

        return (
            [saved, presetNamed(presets, wanted, off), own].find(among(presets)) ??
            [block.settings.default_preset || null, recall(LAST)].find(among(usual)) ??
            usual[0]?.id ??
            ""
        );
    };

    /** For the prompts of one PromptSet: they are drawn small, and what they share is above them. */
    const Among = React.createContext(null);

    /** The presets, the buttons that start Forge, and what came of it.
     *  `shared` has the settings of several cards by their names, each with its value and what sets it. `among` draws it small, below one prompt of several. */
    function Start({
        id,
        text,
        negative,
        type,
        title,
        edited,
        folded,
        wanted,
        firstSeed,
        asked,
        askedAbove, // By the user in the mixer, and not by the model.
        askedQuality,
        firstCount,
        within,
        tell,
        shared,
        among
    }) {
        const block = useBlock("forge");
        const menu = useMenu();
        const [opened, setOpened] = useState(false);

        const presets = block.settings.presets ?? [];

        const useOwn = (name, initial) => {
            const own = useSaved(`${title}: ${name}`, initial);

            return shared?.set[name] ?? own;
        };

        const [saved, setSaved] = useOwn("preset", null);
        const named = presetNamed(presets, wanted, block.settings.presets_off);
        const pick = pickFor(block, title, saved, wanted);

        const preset = settled(
            presets.find((p) => p.id === pick),
            block.fields.find((f) => f.key === "presets")
        );

        // By their names, so that they stay when a preset for another type of model is picked.
        const [size, setSize] = useOwn("size", "asked");
        const [quality, setQuality] = useOwn("quality", "asked");

        const [ownSize, setOwnSize] = useOwn("own size", "");
        const [flip, setFlip] = useOwn("flipped", false);
        const flipped = flip === true && size !== "own"; // What was typed is changed itself.
        const [pickedHires, setHires] = useOwn("hires", "asked");
        const hr = asksHr(asked);
        const hires = pickedHires !== "asked" ? pickedHires : hr ? "on" : "";

        const [typedHires, setTypedHires] = useOwn("own hires", {});
        const upscalers = useUpscalers(block, hires === "own");

        const list = sizesFor(preset?.kind, block.settings.sizes);
        const sizes = (list?.sizes ?? []).filter((s) => s.label && s.width && s.height);

        const qualities = (list?.qualities ?? []).filter((q) => q.label && q.megapixels);

        const listed = sizes.find((s) => s.label === size);
        const usualSize = [preset?.width ?? block.settings.width, preset?.height ?? block.settings.height];

        const wish = wished(asked, usualSize, list, block.settings.megapixels || undefined);

        const unflipped =
            size === "asked"
                ? (wish ?? usualSize)
                : listed
                  ? [listed.width, listed.height]
                  : (size === "own" && typedSize(ownSize)) || usualSize;

        const inList = !!listed || sizes.some((s) => s.width === unflipped[0] && s.height === unflipped[1]); // Then it is made for the usual quality.
        const start = flipped ? unflipped.toReversed() : unflipped;

        /** The size behind an option. The one that is picked shows it as it will be made. */
        const shown = (value, pixels) => (flipped && value === size ? pixels.toReversed() : pixels).join(" × ");

        const most = (block.settings.megapixels || 4.2) * 1e6;
        const wantedQuality = qualityAsked(askedQuality, list, size === "asked" ? asked : "");
        const [bw, bh] = sized(start, wantedQuality, list, inList);
        const noQuality = wantedQuality === undefined || (wantedQuality && bw * bh > most);

        const better =
            (quality === "asked" ? !noQuality && wantedQuality : qualities.find((q) => q.label === quality)) ||
            (inList && qualities.find((q) => q.base)) ||
            undefined;

        const [width, height] = sized(start, better, list, inList);

        const over = {
            ...(width !== usualSize[0] || height !== usualSize[1]
                ? { width, height, ...byScale(preset, usualSize) }
                : {}),
            ...hiresOver(hires, block.settings.quick_hires, typedHires)
        };

        const shapes = [...new Set(sizes.map((s) => s.label.split(/\s[—–-]\s/)[0]))];

        const swap = h(
            "button",
            {
                type: "button",
                className: "icon-button",
                "aria-label": `Flip ${title}`,
                "aria-pressed": flipped,
                "data-tip": `Flip to ${start.toReversed().join(" × ")}`,
                disabled: block.live || start[0] === start[1],
                onClick: () => (size === "own" ? setOwnSize(start.toReversed().join("x")) : setFlip(!flipped))
            },
            h(Icon, { name: "swap", size: 14 })
        );

        const choose = (label, value, set, about, options) =>
            h(
                "label",
                { title: about },
                label,
                h(
                    "select",
                    {
                        "aria-label": `${label} for ${title}`,
                        value,
                        disabled: block.live,
                        onChange: (e) => set(e.target.value)
                    },
                    options
                )
            );

        const deaf = negative && (preset?.cfg ?? block.settings.cfg) <= 1;
        const [seed, setSeed] = useOwn("seed", firstSeed ?? "");

        const [count, setCount] = useOwn("batches", firstCount ? String(firstCount) : "");
        const [batch, setBatch] = useOwn("batch size", firstCount ? "1" : "");

        const many = (label, short, value, set, usual, most, about) =>
            h(
                "label",
                { title: about },
                short,
                h("input", {
                    type: "text",
                    inputMode: "numeric",
                    "aria-label": `${label} for ${title}`,
                    placeholder: String(usual ?? 1),
                    value,
                    disabled: block.live,
                    onChange: (e) => {
                        const typed = Number(e.target.value.replace(/\D/g, "").slice(0, 2));

                        set(typed ? String(Math.min(typed, most)) : "");
                    }
                })
            );

        const [vary, setVary] = useOwn("variation", "");
        const varies = vary === "" || Number.isNaN(Number(vary)) ? {} : { variation: Math.min(1, Number(vary)) };

        const last = block
            .results(title)
            .filter((e) => e.status === "done" && e.data?.Seed !== undefined)
            .at(-1)?.data.Seed;

        const [sent, setSent] = useState(false);

        /** `together`: one of several that are started at once, with the seed for those that have none. */
        const go = async (action, together = {}) => {
            setSent(true);

            await block.run(action, {
                text,
                title,
                source: title,
                data: {
                    ...(together.press ? { press: together.press } : {}),
                    ...(together.seed !== undefined && preset?.seed === undefined ? { seed: together.seed } : {}),
                    ...(id ? { id } : {}),
                    negative,
                    type: type ?? "append",
                    edited,
                    preset: pick,
                    ...(seed === "" ? {} : { seed: Number(seed) }),
                    ...(count === "" ? {} : { count: Number(count) }),
                    ...(batch === "" ? {} : { batch: Number(batch) }),
                    ...varies,
                    ...(over.width ? { width, height } : {}),
                    ...("hires" in over ? { hires: hires === "own" ? ownHires(typedHires) : hires } : {})
                }
            });

            setSent(false);
        };

        const told = {
            go,
            preset: pick,
            ready: !!text.trim(),
            text,
            edited,
            negative,
            start,
            quality: better?.label ?? "",
            // What was chosen by hand here, in the words of a set.
            picked: {
                ...(saved && preset?.name ? { preset: preset.name } : {}),
                ...(size === "asked" ? {} : { size: size === "" ? "preset" : start.join("x") }),
                ...(quality === "asked" ? {} : { quality: quality || "preset" }),
                ...(seed === (firstSeed ?? "") || seed === "" ? {} : { seed: Number(seed) })
            }
        };

        (within?.tell ?? tell)?.(told);
        among?.tell(title, told);
        const made = !within && !shared && h(Made, { key: "made", plugin: "forge", source: title, folded });

        if (folded) {
            return h(React.Fragment, null, made);
        } // The same one as below, so that it notices.

        const off = block.live || sent || !text.trim();
        const actions = block.actions.filter((a) => !a.for);

        const fields = h(
            React.Fragment,
            null,
            h(
                "div",
                { className: "forge-fields" },
                sizes.length > 0 &&
                    choose(
                        "Size",
                        listed || size === "own" || (size === "asked" && wish) ? size : "",
                        (to) => {
                            setSize(to);
                            setFlip(false);

                            if (!to) {
                                setQuality("");
                            }
                        }, // Then all is as in the preset again.
                        "In place of the size of the preset, before the hires fix. The list is in the settings.",
                        [
                            wish &&
                                h(
                                    "option",
                                    { key: "asked", value: "asked" },
                                    `${askedAbove ? "As chosen above" : "As the model chose"}, ${shown("asked", wish)}`
                                ),
                            h("option", { key: "", value: "" }, `As the preset, ${shown(wish ? "" : size, usualSize)}`),
                            shapes.map((shape) => {
                                const of = sizes
                                    .filter((s) => s.label.split(/\s[—–-]\s/)[0] === shape)
                                    .map((s) =>
                                        h(
                                            "option",
                                            { key: s.id, value: s.label },
                                            `${s.label}, ${shown(s.label, sized([s.width, s.height], better, list, true))}`
                                        )
                                    );

                                return of.length > 1 ? h("optgroup", { key: shape, label: shape }, of) : of;
                            }),
                            h("option", { key: "own", value: "own" }, "Another size…")
                        ]
                    ),
                !sizes.length && h("span", { className: "forge-plain" }, `Size ${start.join(" × ")}`),
                swap,
                size === "own" &&
                    h("input", {
                        type: "text",
                        className: "forge-size",
                        "aria-label": `Width and height for ${title}`,
                        placeholder: "960x1680",
                        value: ownSize,
                        disabled: block.live,
                        onChange: (e) => setOwnSize(e.target.value.slice(0, 14))
                    }),
                qualities.length > 0 &&
                    choose(
                        "Quality",
                        better?.label ?? "",
                        setQuality,
                        "Multiplies the size and keeps its shape. More pixels take longer and need more memory.",
                        [
                            !(inList && qualities.some((q) => q.base)) &&
                                h("option", { key: "", value: "" }, "As it is"),
                            qualities.map((q) => {
                                const to = sized(start, q, list, inList);
                                const by = Math.round((to[0] / start[0]) * 100) / 100;

                                return h(
                                    "option",
                                    { key: q.id, value: q.label },
                                    `${q.label}, ${by === 1 ? "" : `${by}×, `}${to.join(" × ")}`
                                );
                            })
                        ]
                    ),
                choose(
                    "Hires",
                    pickedHires === "asked" && hr ? "asked" : "hires" in over ? hires : "",
                    setHires,
                    "Makes the picture larger in a second pass. In place of what the preset says.",
                    [
                        hr && h("option", { key: "asked", value: "asked" }, "As the model chose, on"),
                        h("option", { key: "", value: "" }, `As the preset, ${preset?.hires ? "on" : "off"}`),
                        !preset?.hires && h("option", { key: "on", value: "on" }, "On"),
                        h("option", { key: "off", value: "off" }, "Off"),
                        (block.settings.quick_hires ?? []).map((q) => h("option", { key: q.id, value: q.id }, q.name)),
                        h("option", { key: "own", value: "own" }, "Custom…")
                    ]
                )
            ),
            hires === "own" &&
                h(
                    "div",
                    { className: "forge-fields", role: "group", "aria-label": `Custom hires for ${title}` },
                    HIRES.map(([key, name]) =>
                        h(
                            "label",
                            { key, title: "Empty is as in the preset" },
                            name,
                            h("input", {
                                type: "text",
                                inputMode: "decimal",
                                "aria-label": `${name} for ${title}`,
                                value: typedHires[key] ?? "",
                                disabled: block.live,
                                placeholder: String(
                                    preset?.[key] ??
                                        {
                                            hires_scale:
                                                preset?.hires && (preset.hires_width || preset.hires_height)
                                                    ? "fixed"
                                                    : 2,
                                            denoising: 0.6,
                                            hires_steps: "same",
                                            hires_cfg: "same"
                                        }[key]
                                ),
                                onChange: (e) =>
                                    setTypedHires({
                                        ...typedHires,
                                        [key]: e.target.value
                                            .replace(",", ".")
                                            .replace(/[^\d.]/g, "")
                                            .slice(0, 5)
                                    })
                            })
                        )
                    ),
                    choose(
                        "Upscaler",
                        typedHires.upscaler ?? "",
                        (upscaler) => setTypedHires({ ...typedHires, upscaler }),
                        "Empty is as in the preset",
                        [
                            h("option", { key: "", value: "" }, `As the preset, ${preset?.upscaler || "Latent"}`),
                            [...new Set([...upscalers, ...(typedHires.upscaler ? [typedHires.upscaler] : [])])].map(
                                (u) => h("option", { key: u, value: u }, u)
                            )
                        ]
                    )
                ),
            h(
                "div",
                { className: "forge-fields" },
                h(Seed, {
                    title,
                    why: "The same seed gives the same picture again, so you see what a change does.",
                    empty: String(preset?.seed ?? "random"),
                    value: seed,
                    last,
                    whyKeep: ", so the picture stays alike while you change the prompt or the preset",
                    disabled: block.live,
                    onChange: setSeed
                }),
                h(
                    "label",
                    {
                        title: "Mixes in the noise of a second seed, from 0 to 1. For models that give much the same picture for every seed."
                    },
                    "Variation",
                    h("input", {
                        type: "text",
                        inputMode: "decimal",
                        "aria-label": `Variation for ${title}`,
                        placeholder: String(preset?.variation ?? 0),
                        value: vary,
                        disabled: block.live,
                        onChange: (e) => {
                            const typed = e.target.value
                                .replace(",", ".")
                                .replace(/[^\d.]/g, "")
                                .slice(0, 4);

                            setVary(Number(typed) > 1 ? "1" : typed);
                        }
                    })
                ),
                many(
                    "Batches",
                    "Batches",
                    count,
                    setCount,
                    preset?.count,
                    16,
                    "One after another, each with another seed"
                ),
                !(preset?.frames > 1) &&
                    many(
                        "Batch size",
                        "Batch size",
                        batch,
                        setBatch,
                        preset?.batch,
                        8,
                        "Made at once, each with the next seed. Takes more memory."
                    )
            )
        );

        const ofPreset =
            presets.length > 0 &&
            h(PresetPick, {
                title,
                presets,
                none: "No preset",
                value: pick,
                disabled: block.live,
                onChange: (id) => {
                    setSaved(id);
                    remember(LAST, id);
                }
            });

        const differs = among?.own.includes(title);
        const [first, ...rest] = actions.filter((a) => a.attach !== "reference");
        const refer = actions.filter((a) => a.attach === "reference");

        const small =
            among &&
            h(
                "footer",
                { className: "forge-small" },
                h(IconButton, {
                    icon: "sliders",
                    size: 15,
                    label: `${opened ? "Hide the settings of" : "Settings only for"} ${title}`,
                    "aria-expanded": opened,
                    className: differs ? "forge-differs" : undefined,
                    disabled: block.live,
                    onClick: () => setOpened(!opened)
                }),
                opened && ofPreset,
                h(
                    "span",
                    { className: "forge-go" },
                    refer.map((a) =>
                        h(IconButton, {
                            key: a.id,
                            icon: "hash",
                            size: 15,
                            label: `${a.label}\n${a.hint}`,
                            "aria-label": a.label,
                            disabled: off,
                            onClick: () => void go(a.id)
                        })
                    ),
                    rest.length > 0 &&
                        h(IconButton, {
                            icon: "more",
                            size: 15,
                            label: "Other ways to make it",
                            "aria-haspopup": "menu",
                            disabled: off,
                            onClick: (e) =>
                                menu(
                                    e,
                                    rest.map((a) => ({
                                        label: a.label,
                                        icon: "picture",
                                        onSelect: () => void go(a.id)
                                    })),
                                    "Other ways to make it"
                                )
                        }),
                    first &&
                        h(
                            "button",
                            { type: "button", title: first.hint, disabled: off, onClick: () => void go(first.id) },
                            first.label
                        )
                )
            );

        return h(
            React.Fragment,
            null,
            (!among || opened) && fields,
            small ||
                h(
                    "footer",
                    null,
                    ofPreset,
                    within
                        ? h(
                              "button",
                              {
                                  type: "button",
                                  disabled: block.live || sent || !text.trim(),
                                  onClick: () => void go("generate")
                              },
                              "Only this one"
                          )
                        : h(Go, {
                              actions: shared ? shared.actions(actions) : actions,
                              off: off || shared?.off,
                              go: shared?.go ?? go
                          })
                ),
            noQuality &&
                quality === "asked" &&
                !block.live &&
                h(
                    "p",
                    { className: "hint", role: "status" },
                    `The model asked for the quality “${String(askedQuality).slice(0, 40)}”, which is not possible here, so this takes the usual one.`
                ),
            asked &&
                wish === undefined &&
                !block.live &&
                h(
                    "p",
                    { className: "hint", role: "status" },
                    `${askedAbove ? "The choice is" : "The model asked for"} the size “${String(asked).slice(0, 40)}”, which is not possible here, so this takes that of the preset.`
                ),
            wanted &&
                !named &&
                !(saved !== null && presetNamed(presets, wanted)) && // Picked by hand since.
                !block.live &&
                h(
                    "p",
                    { className: "hint", role: "status" },
                    presetNamed(presets, wanted)
                        ? turnedOff(wanted, preset)
                        : `There is no preset “${String(wanted).slice(0, 80)}”, so this takes ${preset ? `“${preset.name}”` : "none"}.`
                ),
            (!among || opened || differs) &&
                h(
                    "p",
                    { className: "forge-state" },
                    facts(
                        {
                            ...preset,
                            ...(count === "" ? {} : { count: Number(count) }),
                            ...(batch === "" ? {} : { batch: Number(batch) }),
                            ...varies,
                            ...over
                        },
                        block.settings
                    ).map(([of, text]) => h("span", { key: text, className: of }, text)),
                    deaf && h("em", null, "At CFG 1, what to keep out does nothing")
                ),
            made
        );
    }

    function Prompt({ props, within, onGrow }) {
        const now = useRef({});

        const title = props.title || "Image prompt";
        const written = props.positive ?? "";
        const wroteNegative = props.negative ?? "";

        const block = useBlock("forge");
        const id = idOf(props);
        const around = React.useContext(Among);
        const among = within ? null : around;

        const [own, setOwn] = useSaved(`${title}: prompt`, null);
        const [ownNegative, setOwnNegative] = useSaved(`${title}: negative`, null);
        const wroteType = TYPES[props.type] ? props.type : "append";
        const [ownType, setOwnType] = useSaved(`${title}: type`, null);

        const text = own ?? written;
        const negative = ownNegative ?? wroteNegative;
        const type = ownType ?? wroteType;

        const edited = text !== written || negative !== wroteNegative || type !== wroteType;

        const [shut, setFolded] = useFolded("forge", title);
        const folded = !within && shut; // Inside a card with sets, that one folds.

        const [writing, setWriting] = useState(false);
        const [picked, setPicked] = useState(null);
        const [wishes, setWishes] = useState([]);
        const [wish, setWish] = useState("");
        const [showOld, setShowOld] = useState(true);

        const input = useRef(null);
        const area = useRef(null);

        const before = useMemo(() => {
            if (within) {
                return within.main;
            }

            if (block.live) {
                return null;
            }

            const all = block.earlier("ImagePrompt").map((e) => ({
                id: idOf(e.props),
                title: e.props.title || "Image prompt",
                text: e.saved[`${e.props.title || "Image prompt"}: prompt`] ?? e.props.positive ?? ""
            }));

            // One of several is something new, unless it says which one it was. Then most of its words still have to be there.
            if (among) {
                return (
                    all.find((e) => (id ? e.id === id : e.title === title) && muchAlike(e.text, written))?.text ?? null
                );
            }

            if (id) {
                return all.find((e) => e.id === id)?.text ?? null;
            } // A new id is a new prompt, however alike they are.

            return (
                (
                    all.find((e) => e.title === title && changesBetween(e.text, written)) ??
                    all.find((e) => changesBetween(e.text, written))
                )?.text ?? null
            );
        }, [block.live, id, title, written, within?.main, !!among]);

        const changes = before && showOld ? changesBetween(before, text, !!id && !within) : null;

        const left = changes
            ? changes.gone.flatMap((g) =>
                  newWords(g, [...changes.added])
                      .filter((r) => r.fresh)
                      .map((r) => r.text)
              )
            : [];

        const pieces = useMemo(() => piecesOf(text), [text]);
        const piece = picked === null ? null : pieces[picked];
        const change = (next) => setOwn(next === written ? null : next);
        const swap = (next) => change(pieces.map((p, i) => (i === picked ? next : p.text)).join(""));

        useEffect(() => {
            if (writing && area.current) {
                area.current.style.height = "auto";
                area.current.style.height = `${area.current.scrollHeight + 2}px`;
            }
        }, [writing, text]);

        const refine = () => {
            const asked = [...wishes, wish.trim()].filter(Boolean);

            if (!asked.length) {
                return input.current?.focus();
            }

            void block.send(
                `Change the image prompt “${title}”${id ? ` (${id})` : ""}: ${asked.join("; ")}.`,
                `${edited ? "I changed this prompt myself. Start from it as it is now" : "Start from this version of the prompt, which can be older than the last one"}:\n${text}${negative ? `\n\nKept out of the image:\n${negative}` : ""}`,
                { title, text, source: title }
            );

            setWishes([]);
            setWish("");
        };

        return h(
            "section",
            {
                className: `forge-prompt${within ? " within" : ""}${among?.off.includes(title) ? " left-out" : ""}`,
                "aria-label": title,
                "data-card": title,
                hidden: within?.hidden
            },
            h(
                "header",
                null,
                among &&
                    h("input", {
                        type: "checkbox",
                        "aria-label": `Make ${title} too`,
                        title: "Whether it is made with the others",
                        checked: !among.off.includes(title),
                        disabled: block.live,
                        onChange: () => among.tick(title)
                    }),
                within
                    ? h("h4", null, within.title)
                    : h(
                          FoldTitle,
                          { title, folded, onFold: setFolded },
                          id &&
                              h(
                                  "small",
                                  {
                                      title: "Under this name the model finds this prompt again, also much later in the chat"
                                  },
                                  id
                              )
                      ),
                !folded &&
                    edited &&
                    h(IconButton, {
                        icon: "undo",
                        size: 15,
                        label: "Undo my changes",
                        onClick: () => {
                            setOwn(null);
                            setOwnNegative(null);
                            setOwnType(null);
                            setPicked(null);
                        }
                    }),
                !folded &&
                    before &&
                    !writing &&
                    h(IconButton, {
                        icon: "layers",
                        size: 15,
                        label: showOld ? "Hide what changed" : "Show what changed",
                        "aria-pressed": showOld,
                        onClick: () => setShowOld(!showOld)
                    }),
                !folded &&
                    h(IconButton, {
                        icon: writing ? "check" : "edit",
                        size: 15,
                        label: writing ? "Done" : "Edit the text",
                        onClick: () => {
                            setWriting(!writing);
                            setPicked(null);
                        }
                    }),
                !folded &&
                    onGrow &&
                    !block.live &&
                    text.trim() &&
                    h(IconButton, {
                        icon: "plus",
                        size: 15,
                        label: "Several pictures from this prompt\nEach differs in a few words, a size or a preset",
                        "aria-label": "Several pictures from this prompt",
                        onClick: () => onGrow({ positive: text, negative, type, ...now.current.picked })
                    }),
                within?.remove &&
                    h(IconButton, { icon: "trash", size: 15, label: "Take this set out", onClick: within.remove }),
                h(CopyButton, { label: "Copy the prompt", text: () => text })
            ),
            within && h(Missing, { texts: within.missing, from: "prompt" }),
            !folded &&
                (writing
                    ? h(
                          "div",
                          { className: "forge-write" },
                          h("textarea", {
                              ref: area,
                              value: text,
                              "aria-label": "Prompt",
                              autoFocus: true,
                              spellCheck: false,
                              onChange: (e) => change(e.target.value)
                          }),
                          h(
                              "label",
                              null,
                              "Keep out of the image",
                              h("textarea", {
                                  rows: 2,
                                  value: negative,
                                  spellCheck: false,
                                  onChange: (e) =>
                                      setOwnNegative(e.target.value === wroteNegative ? null : e.target.value)
                              })
                          ),
                          h(
                              "label",
                              { className: "forge-type" },
                              "This goes",
                              h(
                                  "select",
                                  {
                                      value: type,
                                      onChange: (e) => setOwnType(e.target.value === wroteType ? null : e.target.value)
                                  },
                                  Object.entries(TYPES).map(([id, name]) => h("option", { key: id, value: id }, name))
                              )
                          )
                      )
                    : h(
                          React.Fragment,
                          null,
                          h(
                              "div",
                              { className: "forge-texts" },
                              h(
                                  "div",
                                  { className: "forge-body" },
                                  h("span", { "aria-hidden": true }, "Prompt"),
                                  h(Viewer, {
                                      colours: block.settings.colours,
                                      text,
                                      added: changes?.added,
                                      gone: changes?.gone,
                                      picked,
                                      onPick: block.live ? undefined : setPicked,
                                      label: "Prompt"
                                  })
                              ),
                              negative &&
                                  h(
                                      "div",
                                      { className: "forge-negative" },
                                      h(
                                          "span",
                                          { title: `Goes ${TYPES[type]} own` },
                                          type === "set" ? "Only kept out" : "Kept out"
                                      ),
                                      h(Viewer, {
                                          colours: block.settings.colours,
                                          text: negative,
                                          label: "Kept out of the image"
                                      })
                                  )
                          ),
                          piece &&
                              !piece.gap &&
                              h(
                                  "div",
                                  { className: "forge-tools", role: "toolbar", "aria-label": `Change ${piece.text}` },
                                  h("span", { className: "hint" }, "Selected part:"),
                                  h(IconButton, {
                                      icon: "plus",
                                      size: 15,
                                      label: "Stronger",
                                      onClick: () => swap(weigh(piece.text, 0.1))
                                  }),
                                  h(IconButton, {
                                      icon: "minus",
                                      size: 15,
                                      label: "Weaker",
                                      onClick: () => swap(weigh(piece.text, -0.1))
                                  }),
                                  h(IconButton, {
                                      icon: "trash",
                                      size: 15,
                                      label: "Remove",
                                      onClick: () => {
                                          change(without(pieces, picked));
                                          setPicked(null);
                                      }
                                  }),
                                  h(IconButton, {
                                      icon: "edit",
                                      size: 15,
                                      label: "Change to…",
                                      onClick: () => {
                                          setWish(`change “${piece.text}” to `);
                                          setPicked(null);
                                          input.current?.focus();
                                      }
                                  })
                              ),
                          changes &&
                              (changes.added.size > 0 || left.length > 0) &&
                              h(
                                  "p",
                                  { className: "forge-gone" },
                                  h("span", null, within ? "Against the main prompt: " : "Since the last version: "),
                                  changes.added.size > 0 && [h("ins", { key: "new" }, "new"), left.length > 0 && ", "],
                                  left.length > 0 && h("span", null, "taken out "),
                                  [...new Set(left)].map((t, i) => [i > 0 && ", ", h("del", { key: i }, t)])
                              )
                      )),
            !folded &&
                h(
                    "form",
                    {
                        className: "forge-refine",
                        onSubmit: (e) => {
                            e.preventDefault();
                            refine();
                        }
                    },
                    (props.ideas ?? [])
                        .filter((x) => typeof x === "string")
                        .map((idea) =>
                            h(
                                "button",
                                {
                                    key: idea,
                                    type: "button",
                                    className: "forge-chip",
                                    "aria-pressed": wishes.includes(idea),
                                    disabled: block.live,
                                    onClick: () =>
                                        setWishes(
                                            wishes.includes(idea) ? wishes.filter((w) => w !== idea) : [...wishes, idea]
                                        )
                                },
                                idea
                            )
                        ),
                    h(
                        "span",
                        { className: "forge-wish" },
                        h("input", {
                            ref: input,
                            value: wish,
                            "aria-label": `What to change in ${title}`,
                            placeholder: wishes.length ? "And…" : "Change something…",
                            disabled: block.live,
                            onChange: (e) => setWish(e.target.value)
                        }),
                        (wishes.length > 0 || wish.trim()) &&
                            h(IconButton, { type: "submit", icon: "send", size: 15, label: "Ask" })
                    )
                ),
            h(Start, {
                id,
                text,
                negative,
                type,
                title,
                edited,
                folded,
                wanted: props.preset,
                firstSeed: props.seed,
                asked: props.size,
                askedQuality: props.quality,
                firstCount: props.count,
                within,
                among,
                tell: (t) => {
                    now.current = t;
                }
            })
        );
    }

    /** What a card keeps about how its picture is made, by the names it is kept under. */
    const KEPT = {
        preset: null,
        size: "asked",
        quality: "asked",
        "own size": "",
        flipped: false,
        hires: "asked",
        "own hires": {},
        seed: "",
        batches: "",
        "batch size": "",
        variation: ""
    };

    /** The settings that several prompts share. They are kept with each card as if they were set there, so there is no second place for them.
     *  What most of the cards have is shown and changed here. The others keep theirs. Needs a new key when the prompts are others, as it has hooks for each. */
    /** Ticks all of them, none, or the `fresh` ones, so that one can be picked without unticking all others. */
    function Ticks({ names, fresh, off, setOff, disabled }) {
        const left = names.filter((n) => off.includes(n)).length;
        const done = names.every((n) => fresh.includes(n) !== off.includes(n));

        return h(
            "span",
            { className: "forge-ticks" },
            h(
                "button",
                {
                    type: "button",
                    className: "link",
                    disabled: disabled || !left,
                    onClick: () => setOff(off.filter((n) => !names.includes(n)))
                },
                "Select all"
            ),
            h(
                "button",
                {
                    type: "button",
                    className: "link",
                    disabled: disabled || left === names.length,
                    onClick: () => setOff([...new Set([...off, ...names])])
                },
                "Select none"
            ),
            h(
                "button",
                {
                    type: "button",
                    className: "link",
                    title: fresh.length
                        ? "Those without a picture, and with none on the way"
                        : "All of them have a picture, or one on the way",
                    disabled: disabled || !fresh.length || done,
                    onClick: () =>
                        setOff([...off.filter((n) => !names.includes(n)), ...names.filter((n) => !fresh.includes(n))])
                },
                "Select new"
            )
        );
    }

    function Together({ prompts, off, setOff, started, go, onOwn }) {
        const block = useBlock("forge");
        const now = useRef({});

        const each = prompts.map((p) => {
            const set = {};

            for (const [name, initial] of Object.entries(KEPT)) {
                // The same names in the same order each time, as React needs it.
                // oxlint-disable-next-line react-hooks/rules-of-hooks
                set[name] = useSaved(`${p.title}: ${name}`, name === "seed" ? (p.seed ?? "") : initial);
            }

            const values = {
                ...Object.fromEntries(Object.entries(set).map(([name, [value]]) => [name, value])),
                preset: pickFor(block, p.title, set.preset[0], p.preset)
            };

            const asks = {
                size: values.size === "asked" ? (p.size ?? "") : null,
                quality: values.quality === "asked" ? (p.quality ?? "") : null,
                hires: values.hires === "asked" ? asksHr(p.size) : null
            };

            return { p, set, values, sign: JSON.stringify([values, asks]) };
        });

        const like = (e) => each.filter((o) => o.sign === e.sign);
        const base = each.reduce((most, e) => (like(e).length > like(most).length ? e : most), each[0]);
        const group = like(base);

        const own = each.filter((e) => !group.includes(e));
        const names = own.map((e) => e.p.title);
        const ticked = prompts.filter((p) => !off.includes(p.title));
        const many = prompts.length;

        useEffect(() => onOwn(names), [names.join("\n")]);
        const failed = ticked.filter((p) => block.results(p.title).at(-1)?.status === "error");

        const set = Object.fromEntries(
            Object.keys(KEPT).map((name) => [
                name,
                [base.values[name], (value) => group.forEach((e) => e.set[name][1](value))]
            ])
        );

        const same = () =>
            own.forEach((e) => {
                const { start, quality } = now.current;
                const to = { ...base.values };

                if (to.size === "asked" && (e.p.size ?? "") !== (base.p.size ?? "")) {
                    Object.assign(to, base.p.size ? { size: "own", "own size": start.join("x") } : { size: "" });
                }

                if (to.quality === "asked" && (e.p.quality ?? "") !== (base.p.quality ?? "")) {
                    to.quality = quality;
                }

                if (to.hires === "asked" && asksHr(e.p.size) !== asksHr(base.p.size)) {
                    to.hires = asksHr(base.p.size) ? "on" : "";
                }

                for (const name of Object.keys(KEPT)) {
                    e.set[name][1](to[name]);
                }
            });

        return h(
            "section",
            { className: "forge-prompt forge-together", "aria-label": "For all prompts" },
            h(
                "header",
                null,
                h("h4", null, `${many} prompts`, h("small", null, "Settings for all of them")),
                many > 1 &&
                    h(Ticks, {
                        names: prompts.map((p) => p.title),
                        fresh: prompts.filter((p) => isFresh(block.results(p.title))).map((p) => p.title),
                        off,
                        setOff,
                        disabled: block.live
                    })
            ),
            h(Start, {
                text: "-",
                title: "all prompts",
                asked: base.p.size,
                askedQuality: base.p.quality,
                tell: (t) => {
                    now.current = t;
                },
                shared: {
                    set,
                    off: started || !ticked.length,
                    go: (action) => go(action, ticked),
                    actions: (all) =>
                        all
                            .filter((a) => a.attach !== "reference")
                            .map((a, n) =>
                                n
                                    ? a
                                    : {
                                          ...a,
                                          label: `Generate ${ticked.length === many ? `all ${many}` : `${ticked.length} of ${many}`}`
                                      }
                            )
                }
            }),
            own.length > 0 &&
                !block.live &&
                h(
                    "p",
                    { className: "hint" },
                    `${names.join(", ")} ${own.length === 1 ? "has settings of its own." : "have settings of their own."} `,
                    h("button", { type: "button", className: "link", onClick: same }, "Same for all")
                ),
            failed.length > 0 &&
                failed.length < ticked.length &&
                h(
                    "p",
                    { className: "hint" },
                    h(
                        "button",
                        {
                            type: "button",
                            className: "link",
                            disabled: block.live || started,
                            onClick: () => void go("generate", failed)
                        },
                        failed.length === 1 ? "Only the one that failed" : `Only the ${failed.length} that failed`
                    )
                )
        );
    }

    const chanceSeed = () => Math.floor(Math.random() * 4294967294);

    /** One line to say what should be different from the open set. The model writes the new one beside the chat, so nothing of it stands in there. */
    function Smart({ block, at, edit, sets, asIs, onSets, onClose }) {
        const [wish, setWish] = useState("");
        const [work, setWork] = useState(null);
        const [problem, setProblem] = useState("");
        const field = useRef(null);
        const running = useRef(null);
        const here = useRef(onSets);

        here.current = onSets;

        useEffect(() => {
            if (!work) {
                field.current?.focus({ preventScroll: true });
            }
        }, [work, at.title]);

        useEffect(() => () => running.current?.abort(), []);

        const go = async () => {
            if (!wish.trim() || work) {
                return;
            }

            const stop = (running.current = new AbortController());
            const from = asIs(at);

            setWork(at.title);
            setProblem("");

            try {
                const found = await block.think({ edit, wish: wish.trim(), open: at.title, sets: sets() }, stop.signal);

                here.current(
                    from,
                    found.sets.map((s) => ({ ...s, title: s.title || wish.trim().slice(0, 60) }))
                );

                setWish("");
            } catch (error) {
                if (!stop.signal.aborted) {
                    setProblem(error.message);
                }
            }

            setWork(null);
        };

        return h(
            "form",
            {
                className: "forge-ask",
                onSubmit: (e) => {
                    e.preventDefault();
                    void go();
                },
                onKeyDown: (e) => {
                    if (e.key === "Escape") {
                        e.preventDefault();
                        e.stopPropagation();

                        if (work) {
                            running.current.abort();
                        } else {
                            onClose();
                        }
                    }
                }
            },
            h(
                "span",
                { className: "forge-wish" },
                h("input", {
                    ref: field,
                    value: wish,
                    maxLength: 4000,
                    readOnly: !!work,
                    "aria-label": "What should be different",
                    placeholder: `What should be different from “${at.title}”? Such as: a yellow bike instead`,
                    onChange: (e) => setWish(e.target.value)
                }),
                work
                    ? h(IconButton, {
                          key: "stop",
                          icon: "stop",
                          size: 15,
                          label: "Stop",
                          onClick: () => running.current.abort()
                      })
                    : h(IconButton, {
                          key: "send",
                          type: "submit",
                          icon: "send",
                          size: 15,
                          label: "Write it",
                          disabled: !wish.trim()
                      })
            ),
            work &&
                h(
                    "p",
                    { className: "hint", role: "status" },
                    h("span", { className: "shimmer" }, `Writing a new one from “${work}”…`)
                ),
            problem && h("p", { className: "hint failed", role: "alert" }, problem)
        );
    }

    /** Every one of some sets with every one of others. */
    function Combine({ all, open, edit, onSets, onClose }) {
        // Those that change the same words as the open one are probably one list, and the rest the other.
        const [side, setSide] = useState(() =>
            Object.fromEntries(
                all.map(({ title, set }) => [title, title === open.title || combined(open, set, edit) === null ? 1 : 2])
            )
        );

        const of = (n) => all.filter((s) => side[s.title] === n).map((s) => s.set);
        const pairs = of(1).flatMap((a) => of(2).map((b) => combined(a, b, edit)));
        const made = pairs.filter(Boolean).slice(0, 24);

        const row = (n, label) =>
            h(
                "div",
                { className: "forge-option", role: "group", "aria-label": label },
                h("span", null, label),
                h(
                    "div",
                    null,
                    all.map(({ title }) =>
                        h(
                            "button",
                            {
                                key: title,
                                type: "button",
                                className: "forge-chip",
                                "aria-pressed": side[title] === n,
                                onClick: () => setSide({ ...side, [title]: side[title] === n ? 0 : n })
                            },
                            title
                        )
                    )
                )
            );

        return h(
            "div",
            {
                className: "forge-ask forge-combine",
                role: "group",
                "aria-label": "Combine sets",
                onKeyDown: (e) => {
                    if (e.key === "Escape") {
                        e.preventDefault();
                        e.stopPropagation();
                        onClose();
                    }
                }
            },
            row(1, "Each of"),
            row(2, "with each of"),
            pairs.length > made.length &&
                h(
                    "p",
                    { className: "hint", role: "status" },
                    pairs.some((p) => !p)
                        ? `${pairs.filter((p) => !p).length} left out, as both sets change the same words${edit ? "" : " or have a whole prompt"}.`
                        : "At most 24 at once."
                ),
            h(
                "footer",
                null,
                h("button", { type: "button", className: "link", onClick: onClose }, "Cancel"),
                h(
                    "button",
                    {
                        type: "button",
                        disabled: !made.length,
                        onClick: () =>
                            onSets(
                                made,
                                all.filter((s) => side[s.title]).map((s) => s.title)
                            )
                    },
                    made.length === 1 ? "Add 1 set" : `Add ${made.length} sets`
                )
            )
        );
    }

    /** A name for sets that are kept in the settings. */
    function Keep({ block, sets, left, saved, edit, onClose }) {
        const [name, setName] = useState("");
        const [problem, setProblem] = useState("");
        const field = useRef(null);
        const kind = edit ? "Edits" : "Prompts";

        const there = saved.find((s) => s.name === name.trim() && s.for === kind);

        useEffect(() => field.current?.focus({ preventScroll: true }), []);

        const go = () => {
            if (!name.trim() || !sets.length) {
                return;
            }

            const one = {
                id: there?.id ?? `s${Date.now().toString(36)}`,
                name: name.trim(),
                for: kind,
                sets: sets.map((s) => JSON.stringify(s)).join("\n")
            };

            block.save({ saved_sets: there ? saved.map((s) => (s === there ? one : s)) : [...saved, one] }).then(
                () => {
                    block.notify(`Saved as “${one.name}”.`);
                    onClose();
                },
                (e) => setProblem(e.message)
            );
        };

        return h(
            "form",
            {
                className: "forge-ask",
                onSubmit: (e) => {
                    e.preventDefault();
                    go();
                },
                onKeyDown: (e) => {
                    if (e.key === "Escape") {
                        e.preventDefault();
                        e.stopPropagation();
                        onClose();
                    }
                }
            },
            h(
                "span",
                { className: "forge-wish" },
                h("input", {
                    ref: field,
                    value: name,
                    maxLength: 60,
                    "aria-label": "Name of these sets",
                    placeholder: `A name for ${sets.length === 1 ? "this set" : `these ${sets.length} sets`}, such as: Weathers`,
                    onChange: (e) => setName(e.target.value)
                }),
                h(IconButton, {
                    type: "submit",
                    icon: "save",
                    size: 15,
                    label: there ? "Replace the saved ones" : "Save",
                    disabled: !name.trim() || !sets.length
                })
            ),
            (there || left > 0) &&
                h(
                    "p",
                    { className: "hint", role: "status" },
                    [
                        there && `This replaces “${there.name}”.`,
                        left > 0 &&
                            `${left} left out, as ${left === 1 ? "it has a whole prompt" : "they have whole prompts"} of ${left === 1 ? "its" : "their"} own.`
                    ]
                        .filter(Boolean)
                        .join(" ")
                ),
            problem && h("p", { className: "hint failed", role: "alert" }, problem)
        );
    }

    /** One prompt, or with `edit` one instruction, with its sets: a tab for each, buttons that start them together, and the pictures side by side. */
    function Sets({ props, sets, edit = false, onBack }) {
        const [readOne, runsFor, verb] = edit ? [readEdit, editsOf, "Edit"] : [readSet, runsOf, "Generate"];

        const title = props.title || (edit ? "Edit" : "Image prompt");
        const block = useBlock("forge");
        const id = idOf(props);

        const [folded, setFolded] = useFolded("forge", title, () => every.map((r) => r.source));
        const [open, setOpen] = useSaved(`${title}: open`, "");
        const [off, setOff] = useSaved(`${title}: left out`, []);
        const [added, setAdded] = useSaved(`${title}: added`, []);
        const [gone, setGone] = useSaved(`${title}: taken out`, []);

        const menu = useMenu();
        const tabs = useRef(null);
        const newest = useRef([]);
        const [tool, setTool] = useState(""); // Which line is open below the tabs.

        newest.current = added; // A new one can come much later, see Smart.

        const [sent, setSent] = useState(false);
        const told = useRef({});

        const read = [...sets.map(readOne), ...added].filter(Boolean);
        const unread = block.live ? 0 : sets.length + added.length - read.length;

        const main = {
            ...(edit ? { pictures: props.pictures ?? [] } : {}),
            positive: (edit ? props.text : props.positive) ?? "",
            negative: props.negative ?? "",
            size: props.size ?? "",
            quality: props.quality ?? "",
            preset: props.preset ?? "",
            ...(props.seed ? { seed: props.seed } : {})
        };

        const every = runsFor(main, read).map((r, n) => ({ ...r, n, source: `${title}, ${r.title}` }));
        const left = every.filter((r) => !gone.includes(r.title));
        const runs = left.length ? left : every;

        const at = runs.find((r) => r.title === open) ?? runs[0];
        const ticked = runs.filter((r) => !off.includes(r.title));
        const last = (r) => block.results(r.source).at(-1)?.status;

        const failed = runs.filter((r) => last(r) === "error");

        const go = async (action, which = ticked) => {
            const ready = which.map((r) => told.current[r.title]).filter((t) => t?.ready);
            const not = which.filter((r) => !told.current[r.title]?.ready);

            if (edit && not.length) {
                block.notify(
                    `Not ready, so left out: ${not.map((r) => r.title).join(", ")}. Look whether the picture is there and what to change is said.`
                );
            }

            const order = [...new Set(ready.map((t) => t.preset))];

            if (!ready.length) {
                return;
            }

            setSent(true);

            const together = {
                seed: chanceSeed(),
                ...(ready.length > 1
                    ? { press: { id: `${Date.now().toString(36)}-${chanceSeed().toString(36)}`, of: ready.length } }
                    : {})
            };

            // Forge loads a model only once when those with the same preset follow each other.
            for (const one of order.flatMap((preset) => ready.filter((t) => t.preset === preset))) {
                await one.go(action, together);
            }

            setSent(false);
        };

        /** A set as it stands in the card now, with what was changed in it by hand. */
        const asIs = (r) => {
            const now = told.current[r.title];
            const { title: _, ...set } = read[r.n];

            return {
                ...set,
                ...(edit
                    ? { pictures: now?.tags ?? r.pictures }
                    : now && now.negative !== r.negative
                      ? { negative: now.negative }
                      : {}),
                ...(now?.edited || (edit && now && now.text !== r.positive)
                    ? { positive: now.text, replace: undefined, add: undefined }
                    : {}),
                ...now?.picked
            };
        };

        /** At the end, and the first of them is opened. */
        const append = (sets) => {
            const before = [...read.slice(0, read.length - added.length), ...newest.current];
            const all = runsFor(main, [...before, ...sets]);

            setAdded([...newest.current, ...sets]);
            setOpen(all[before.length].title);
        };

        const copy = (r) => append([{ ...asIs(r), title: `${r.title.slice(0, 50)}, changed` }]);

        const takeOut = (r) => {
            const next = runs[runs.indexOf(r) + 1] ?? runs[runs.indexOf(r) - 1];

            if (!next) {
                return;
            }

            setGone([...gone, r.title]);

            if (r === at) {
                setOpen(next.title);
            }
        };

        const onTab = (r) => [
            { label: "Another one, starting from this", icon: "plus", onSelect: () => copy(r) },
            {
                label: "Say what should be different…",
                icon: "bulb",
                onSelect: () => {
                    setOpen(r.title);
                    setTool("smart");
                }
            },
            {
                label: "Make only this one",
                icon: "check",
                disabled: ticked.length === 1 && ticked[0] === r,
                onSelect: () => setOff(runs.filter((o) => o !== r).map((o) => o.title))
            },
            "line",
            { label: "Take it out", icon: "trash", danger: true, disabled: runs.length < 2, onSelect: () => takeOut(r) }
        ];

        const asSets = () =>
            runs
                .map((r) => {
                    const { pictures, ...set } = asIs(r);
                    const own = edit && pictures?.join() !== main.pictures.join() ? { pictures } : {};

                    return { title: r.title, set: JSON.parse(JSON.stringify({ ...set, ...own, title: r.title })) };
                })
                .filter((s) => says(s.set));

        /** To keep: without what belongs to this chat, and only what works with another prompt. */
        const toKeep = () => {
            const all = asSets().filter((s) => !off.includes(s.title));

            if (edit) {
                return {
                    sets: all
                        .map(({ title, set: { pictures, replace, add, positive, ...set } }) => {
                            const text = told.current[title]?.text ?? positive;

                            return { ...set, ...(text && text !== main.positive ? { instruction: text } : {}) };
                        })
                        .filter(says),
                    left: 0
                };
            }

            const sets = all.map((s) => s.set).filter((s) => !s.positive);

            return { sets, left: all.length - sets.length };
        };

        const kept = (block.settings.saved_sets ?? [])
            .map((s) => ({
                ...s,
                read: String(s.sets ?? "")
                    .split("\n")
                    .map(readOne)
                    .filter(Boolean)
            }))
            .filter((s) => s.read.length && (s.for === "Edits") === edit);

        const onMore = (e) =>
            menu(
                e,
                [
                    ...(kept.length
                        ? [
                              { heading: "Saved sets" },
                              ...kept.map((s) => ({
                                  label: s.name,
                                  icon: "layers",
                                  detail: s.read
                                      .map((r) => r.title)
                                      .filter(Boolean)
                                      .join(", ")
                                      .slice(0, 80),
                                  onSelect: () => append(s.read)
                              })),
                              "line"
                          ]
                        : []),
                    {
                        label: "Combine sets…",
                        icon: "beside",
                        disabled: asSets().length < 2,
                        onSelect: () => setTool("combine")
                    },
                    ...(block.save
                        ? [
                              {
                                  label: "Save these sets…",
                                  icon: "save",
                                  disabled: !toKeep().sets.length,
                                  onSelect: () => setTool("keep")
                              }
                          ]
                        : [])
                ],
                "More for sets"
            );

        // Among other prompts, "Generate all" makes its ticked ones too.
        React.useContext(Among)?.tell(title, {
            go: (action) => go(action),
            preset: told.current[at?.title]?.preset,
            ready: ticked.length > 0
        });

        const actions = block.actions
            .filter((a) => (edit ? a.for === "ImageEdit" : !a.for))
            .map((a, n) =>
                n
                    ? a
                    : {
                          ...a,
                          label:
                              ticked.length === runs.length
                                  ? `${verb} all ${runs.length}`
                                  : `${verb} ${ticked.length} of ${runs.length}`
                      }
            );

        return h(
            "section",
            {
                className: `forge-prompt forge-sets${edit ? " forge-edit" : ""}`,
                "aria-label": title,
                "data-card": title
            },
            h(
                "header",
                null,
                h(IconButton, {
                    icon: folded ? "right" : "down",
                    size: 15,
                    label: `${folded ? "Unfold" : "Fold"} ${title}`,
                    "aria-expanded": !folded,
                    onClick: () => setFolded(!folded)
                }),
                h(
                    "h4",
                    { className: "forge-fold", onClick: () => setFolded(!folded) },
                    title,
                    edit
                        ? title !== "Edit" && h("small", null, "Edit")
                        : id &&
                              h(
                                  "small",
                                  {
                                      title: "Under this name the model finds this prompt again, also much later in the chat"
                                  },
                                  id
                              )
                ),
                h(CopyButton, { label: `Copy the main ${edit ? "instruction" : "prompt"}`, text: () => main.positive })
            ),
            !folded &&
                h(
                    "div",
                    { ref: tabs, className: "forge-tabs", role: "group", "aria-label": `Sets of ${title}` },
                    runs.map((r) =>
                        h(
                            "span",
                            {
                                key: r.title,
                                className: `forge-tab ${last(r) ?? ""}${r === at ? " open" : ""}`,
                                title: block.live
                                    ? undefined
                                    : matchMedia("(pointer: coarse)").matches
                                      ? "Hold for more"
                                      : "Right-click for more",
                                onContextMenu: block.live ? undefined : (e) => menu(e, onTab(r))
                            },
                            h("input", {
                                type: "checkbox",
                                "aria-label": `Make ${r.title} too`,
                                title: "Whether it is made with the others",
                                checked: !off.includes(r.title),
                                disabled: block.live,
                                onChange: () =>
                                    setOff(off.includes(r.title) ? off.filter((t) => t !== r.title) : [...off, r.title])
                            }),
                            h(
                                "button",
                                {
                                    type: "button",
                                    "aria-pressed": r === at,
                                    onClick: () => setOpen(r.title),
                                    onKeyDown: (e) => {
                                        if (e.key !== "Delete" || block.live || runs.length < 2) {
                                            return;
                                        }

                                        takeOut(r);

                                        setTimeout(
                                            () => tabs.current?.querySelector("[aria-pressed=true]")?.focus(),
                                            50
                                        );
                                    }
                                },
                                r.title
                            )
                        )
                    ),
                    !block.live &&
                        at &&
                        h(IconButton, {
                            icon: "plus",
                            size: 15,
                            label: `Another set, starting from “${at.title}”`,
                            "aria-label": "Add a set",
                            onClick: () => copy(at)
                        }),
                    !block.live &&
                        at &&
                        h(
                            "button",
                            {
                                type: "button",
                                className: "forge-chip forge-smart",
                                "aria-expanded": tool === "smart",
                                title: `Say what should be different from “${at.title}”. The model writes the new one and puts it at the end`,
                                onClick: () => setTool(tool === "smart" ? "" : "smart")
                            },
                            h(Icon, { name: "bulb", size: 13 }),
                            "Smart"
                        ),
                    !block.live &&
                        at &&
                        h(IconButton, {
                            icon: "more",
                            size: 15,
                            label: "Saved sets, and combining",
                            "aria-label": "More for sets",
                            onClick: onMore
                        }),
                    !block.live &&
                        runs.length > 1 &&
                        h(Ticks, {
                            names: runs.map((r) => r.title),
                            fresh: runs.filter((r) => isFresh(block.results(r.source))).map((r) => r.title),
                            off,
                            setOff
                        }),
                    !block.live &&
                        onBack &&
                        runs.length === 1 &&
                        runs[0].n === 0 &&
                        h(IconButton, {
                            icon: "undo",
                            size: 15,
                            label: edit ? "Back to one edit" : "Back to one prompt",
                            onClick: onBack
                        })
                ),
            !folded &&
                tool === "combine" &&
                at &&
                !block.live &&
                h(Combine, {
                    all: asSets(),
                    open: asSets().find((s) => s.title === at.title)?.set ?? asSets()[0]?.set ?? {},
                    edit,
                    onClose: () => setTool(""),
                    onSets: (sets, parts) => {
                        append(sets);
                        setOff([...new Set([...off, ...parts])]);
                        setTool("");
                    }
                }),
            !folded &&
                tool === "keep" &&
                !block.live &&
                h(Keep, {
                    block,
                    ...toKeep(),
                    saved: block.settings.saved_sets ?? [],
                    edit,
                    onClose: () => setTool("")
                }),
            !folded &&
                tool === "smart" &&
                at &&
                !block.live &&
                h(Smart, {
                    block,
                    at,
                    edit,
                    onClose: () => setTool(""),
                    onSets: (from, sets) =>
                        append(
                            sets.map(({ positive, instruction, ...set }) => ({
                                ...from,
                                ...set,
                                ...(positive || instruction
                                    ? { positive: positive || instruction, replace: undefined, add: undefined }
                                    : {})
                            }))
                        ),
                    asIs,
                    sets: () =>
                        runs.map((r) => {
                            const now = told.current[r.title];

                            return {
                                title: r.title,
                                positive: now?.text ?? r.positive,
                                negative: now?.negative ?? r.negative,
                                size: r.size,
                                quality: r.quality,
                                preset: r.preset,
                                seed: r.seed,
                                count: r.count,
                                ...(edit ? { pictures: now?.tags ?? r.pictures } : {}),
                                ...now?.picked
                            };
                        })
                }),
            !folded &&
                gone.length > 0 &&
                h(
                    "p",
                    { className: "hint forge-out" },
                    "Taken out:",
                    gone.map((name) =>
                        h(
                            "button",
                            {
                                key: name,
                                type: "button",
                                className: "link",
                                title: "Bring it back",
                                "aria-label": `Bring back ${name}`,
                                onClick: () => {
                                    setGone(gone.filter((g) => g !== name));
                                    setOpen(name);
                                }
                            },
                            name,
                            h(Icon, { name: "undo", size: 12 })
                        )
                    )
                ),
            unread > 0 &&
                h(
                    "p",
                    { className: "hint", role: "status" },
                    `${unread === 1 ? "One set" : `${unread} sets`} could not be read, so ${unread === 1 ? "it is" : "they are"} left out.`
                ),
            runs.map((r) =>
                h(edit ? Edit : Prompt, {
                    key: r.title,
                    props: {
                        ...props,
                        ...(edit ? { text: r.positive, pictures: r.pictures } : {}),
                        ideas: [],
                        title: r.source,
                        positive: r.positive,
                        negative: r.negative,
                        preset: r.preset,
                        size: r.size,
                        quality: r.quality,
                        seed: r.seed === undefined ? "" : String(r.seed),
                        count: r.count
                    },
                    within: {
                        title: r.title,
                        main: main.positive,
                        missing: r.missing,
                        hidden: folded || r !== at,
                        tell: (t) => {
                            told.current[r.title] = t;
                        },
                        ...(runs.length < 2 || block.live ? {} : { remove: () => takeOut(r) })
                    }
                })
            ),
            !folded &&
                h(
                    "footer",
                    { className: "forge-all" },
                    failed.length > 0 &&
                        failed.length < runs.length &&
                        h(
                            "button",
                            {
                                type: "button",
                                className: "link",
                                disabled: block.live || sent,
                                onClick: () => void go(edit ? "edit" : "generate", failed)
                            },
                            failed.length === 1 ? "Only the one that failed" : `Only the ${failed.length} that failed`
                        ),
                    h(Go, { actions, off: block.live || sent || !ticked.length, go })
                ),
            h(
                "div",
                { className: "forge-side" },
                block.results(title).length > 0 && h(Made, { key: "before", plugin: "forge", source: title, folded }),
                every.map((r) =>
                    h(
                        "div",
                        { key: r.title, hidden: !block.results(r.source).length },
                        runs.includes(r)
                            ? h(
                                  "button",
                                  {
                                      type: "button",
                                      className: "link",
                                      onClick: () => {
                                          setFolded(false);
                                          setOpen(r.title);
                                      }
                                  },
                                  r.title
                              )
                            : h("small", { className: "hint" }, r.title),
                        h(Made, { plugin: "forge", source: r.source, folded })
                    )
                )
            )
        );
    }

    const ImagePrompt = define({
        name: "ImagePrompt",
        props: z.object({
            title: z.string(),
            positive: z.string(),
            negative: z.string().optional(),
            ideas: z.array(z.string()).optional(),
            type: z.string().optional(),
            id: z.string().optional(),
            preset: z.string().optional(),
            seed: z.string().optional(),
            size: z.string().optional(),
            quality: z.string().optional(),
            sets: z.array(z.string()).optional()
        }),
        description: "One image prompt with buttons to change it and to make the image",
        component: function One({ props }) {
            const sets = (props.sets ?? []).filter((s) => typeof s === "string");
            const alone = sets.length === 1 && readSet(sets[0]);

            const [grown, setGrown] = useSaved(`${props.title || "Image prompt"}: as sets`, null); // What the card was when sets were added by hand.

            if (grown) {
                return h(Sets, { props: { ...props, ...grown }, sets: ["{}"], onBack: () => setGrown(null) });
            }

            return sets.length > 1 || (alone && Object.keys(alone).join() !== "count")
                ? h(Sets, { props, sets })
                : h(Prompt, { onGrow: setGrown, props: alone ? { ...props, count: alone.count } : props });
        }
    });

    const PromptSet = define({
        name: "PromptSet",
        props: z.object({ prompts: z.array(ImagePrompt.ref) }),
        description: "Several different image prompts to choose from",
        component: function Several({ props, renderNode }) {
            const block = useBlock("forge");
            const told = useRef({});
            const [own, setOwn] = useState([]);
            const [started, setStarted] = useState(false);

            const prompts = (props.prompts ?? []).filter((p) => p?.props);
            const title = (p) => p.props.title || "Image prompt";
            const first = prompts.length ? title(prompts[0]) : "";

            const [off, setOff] = useSaved(`${first}: prompts left out`, []);

            const together = prompts.length > 1 || (block.live && prompts.length > 0);
            const names = [...new Set(prompts.map(title))];

            const go = async (action, which) => {
                const ready = which.map((p) => told.current[p.title]).filter((t) => t?.ready);
                const order = [...new Set(ready.map((t) => t.preset))];

                if (!ready.length) {
                    return;
                }

                setStarted(true);

                const press =
                    ready.length > 1
                        ? { press: { id: `${Date.now().toString(36)}-${chanceSeed().toString(36)}`, of: ready.length } }
                        : {};

                // Forge loads a model only once when those with the same preset follow each other.
                for (const one of order.flatMap((preset) => ready.filter((t) => t.preset === preset))) {
                    await one.go(action, press);
                }

                setStarted(false);
            };

            const among = together
                ? {
                      own,
                      off,
                      tick: (name) => setOff(off.includes(name) ? off.filter((o) => o !== name) : [...off, name]),
                      tell: (name, t) => {
                          told.current[name] = t;
                      }
                  }
                : null;

            return h(
                "div",
                { className: "forge-set" },
                together &&
                    h(Together, {
                        key: names.join("\n"),
                        prompts: names.map((name) => ({
                            ...prompts.find((p) => title(p) === name).props,
                            title: name
                        })),
                        off,
                        setOff,
                        started,
                        go,
                        onOwn: setOwn
                    }),
                h(
                    Among.Provider,
                    { value: among },
                    h(
                        "div",
                        { className: "forge-grid" },
                        prompts.map((p, i) => h(React.Fragment, { key: i }, renderNode(p)))
                    )
                ),
                prompts.length > 1 &&
                    h(
                        "button",
                        {
                            type: "button",
                            className: "link",
                            disabled: block.live,
                            onClick: () =>
                                void block.send(
                                    `Give me ${prompts.length} more image prompts like these, all different from the ones so far.`
                                )
                        },
                        `${prompts.length} more like these`
                    )
            );
        }
    });

    const PromptOption = define({
        name: "PromptOption",
        props: z.object({ name: z.string(), values: z.array(z.string()) }),
        description: "One thing that can vary in a PromptMixer, and its values",
        component: () => null
    });

    const PromptMixer = define({
        name: "PromptMixer",
        props: z.object({
            title: z.string(),
            template: z.string(),
            options: z.array(PromptOption.ref),
            negative: z.string().optional()
        }),
        description: "A prompt with places to fill, so the user can try combinations without asking again",
        component: function Mixer({ props }) {
            const title = props.title || "Mix a prompt";
            const block = useBlock("forge");

            const options = (props.options ?? []).map((o) => o?.props).filter((o) => o?.name && o.values?.length);
            const [saved, setSaved] = useSaved(`${title}: picks`, {});

            const picks = Object.fromEntries(
                options.map((o) => [o.name, o.values.includes(saved[o.name]) ? saved[o.name] : o.values[0]])
            );

            const values = Object.fromEntries(options.map((o) => [o.name, o.values]));
            const [sizeName, template] = sizeOption(props.template ?? "", values);
            const [, setSize] = useSaved(`${title}: size`, "asked"); // The one that Start has too.
            const { [sizeName]: shape, ...worded } = picks;
            const parts = filledParts(template, worded, values);

            const text = parts.map((p) => p.text).join("");
            const negative = props.negative ?? "";

            const called = (name) => name.replace(/[_-]/g, " ");
            const tone = (name) => options.findIndex((o) => o.name === name) % 8;

            const [hot, setHot] = useState("");
            const rows = useRef({}); // The option that the mouse is at, to find its words in a long prompt.

            let at = 0;

            const fills = parts
                .map((p) => ({
                    from: at,
                    to: (at += p.text.length),
                    of: p.name,
                    name: p.name && called(p.name),
                    tone: tone(p.name),
                    hot: !!p.name && p.name === hot
                }))
                .filter((p) => p.name);

            const goTo = (name) => {
                const picked = rows.current[name]?.querySelector("[aria-checked=true]");

                picked?.scrollIntoView({ block: "nearest" });
                picked?.focus({ preventScroll: true });
            };

            const chance = () => {
                setSaved(
                    Object.fromEntries(
                        options.map((o) => [o.name, o.values[Math.floor(Math.random() * o.values.length)]])
                    )
                );

                if (sizeName) {
                    setSize("asked");
                }
            };

            return h(
                "section",
                { className: "forge-prompt forge-mixer", "aria-label": title },
                h(
                    "header",
                    null,
                    h("h4", null, title),
                    h("button", { type: "button", className: "link", onClick: chance }, "Surprise me"),
                    h(CopyButton, { label: "Copy the prompt", text: () => text })
                ),
                h(
                    "div",
                    { className: "forge-mix" },
                    options.map((o) =>
                        h(
                            "div",
                            {
                                key: o.name,
                                ref: (el) => {
                                    rows.current[o.name] = el;
                                },
                                onMouseEnter: () => setHot(o.name),
                                onMouseLeave: () => setHot(""),
                                className: `forge-option forge-tone-${tone(o.name)}`,
                                role: "radiogroup",
                                "aria-label": o.name
                            },
                            h("span", null, h("mark", null, called(o.name))),
                            h(
                                "div",
                                null,
                                o.values.map((v) =>
                                    h(
                                        "button",
                                        {
                                            key: v,
                                            type: "button",
                                            role: "radio",
                                            className: "forge-chip",
                                            "aria-checked": picks[o.name] === v,
                                            onClick: () => {
                                                setSaved({ ...picks, [o.name]: v });

                                                // The last choice counts, also after another size was picked below.
                                                if (o.name === sizeName) {
                                                    setSize("asked");
                                                }
                                            }
                                        },
                                        v
                                    )
                                )
                            )
                        )
                    )
                ),
                h(
                    "div",
                    { className: "forge-texts" },
                    h(
                        "div",
                        { className: "forge-body" },
                        h("span", { "aria-hidden": true }, "Prompt"),
                        h(Viewer, { colours: block.settings.colours, text, label: "Prompt", fills, onFill: goTo })
                    ),
                    negative &&
                        h(
                            "div",
                            { className: "forge-negative" },
                            h("span", null, "Kept out"),
                            h(Viewer, {
                                colours: block.settings.colours,
                                text: negative,
                                label: "Kept out of the image"
                            })
                        )
                ),
                h(Start, {
                    text,
                    negative,
                    title,
                    edited: true,
                    asked: shape && sizeSaid(shape),
                    askedAbove: true
                })
            );
        }
    });

    const ImageEdit = define({
        name: "ImageEdit",
        props: z.object({
            title: z.string(),
            text: z.string(),
            pictures: z.array(z.string()),
            preset: z.string().optional(),
            size: z.string().optional(),
            quality: z.string().optional(),
            seed: z.string().optional(),
            sets: z.array(z.string()).optional()
        }),
        description: "Changes a picture that is there by an instruction, with buttons to start it",
        component: function Change({ props }) {
            const sets = (props.sets ?? []).filter((s) => typeof s === "string");
            const alone = sets.length === 1 && readEdit(sets[0]);

            const [grown, setGrown] = useSaved(`${props.title || "Edit"}: as sets`, null);

            if (grown) {
                return h(Sets, {
                    props: { ...props, ...grown },
                    sets: ["{}"],
                    edit: true,
                    onBack: () => setGrown(null)
                });
            }

            return sets.length > 1 || (alone && Object.keys(alone).join() !== "count")
                ? h(Sets, { props, sets, edit: true })
                : h(Edit, { onGrow: setGrown, props: alone ? { ...props, count: alone.count } : props });
        }
    });

    return [ImagePrompt, ImageEdit, PromptSet, PromptOption, PromptMixer];
}
