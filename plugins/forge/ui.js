// Components for writing image prompts together with the model. Loaded by the page while the plugin is on, see docs/PLUGINS.md.

const WORDS = /\s+/;

const TAG = /<(title|positive|negative|ideas)\b([^>]*)>([\s\S]*?)(?:<\/\1\s*>|(?=<(?:title|positive|negative|ideas)\b)|$)/gi;
const TYPES = { append: "after the preset's", prepend: "before the preset's", set: "instead of the preset's" };

/** What stands in a forgeui block, or null without tags. plugin.py reads it the same way. It can be cut off while it is written. */
export function parse(text) {
  const found = {};
  for (const [, name, more, body] of text.matchAll(TAG)) found[name.toLowerCase()] ??= { more, body: body.replace(/<\/?[a-z]*$/i, "").trim() };
  if (!Object.keys(found).length && !/^\s*<[a-z]*$/i.test(text)) return null;
  return {
    title: found.title?.body || "Image prompt", positive: found.positive?.body ?? "", negative: found.negative?.body || null,
    type: found.negative?.more.match(/type\s*=\s*["']?\s*(append|prepend|set)/i)?.[1].toLowerCase() ?? "append",
    ideas: found.ideas?.body.split(/[|\n]/).map((i) => i.replace(/^[-*\s]+/, "").trim()).filter(Boolean).slice(0, 6) ?? [],
  };
}

/** The block as components, for the page. Null leaves it as code. */
export function view(label, text) {
  const p = parse(text);
  return p && `root = Card([p])\np = ImagePrompt(${[p.title, p.positive, p.negative, p.ideas, p.type].map((x) => JSON.stringify(x)).join(", ")})`;
}

const QUALITY = /^(masterpiece|(best|amazing|great|high|good|normal|low|worst|bad) quality|(very )?aesthetic|absurdres|highres|lowres|newest|recent|score_\d\w*|year \d{4}|(rating:)?(safe|general|sensitive|nsfw|questionable|explicit))$/i;
const WHAT = { extra: "LoRA or another network", wild: "Filled in by chance", weighted: "Weighted", quality: "Quality", subject: "Who is in it", artist: "Artist or style", named: "Character or series", break: "Starts a new part of the prompt" };

export function kindOf(core) {
  if (core.startsWith("<")) return "extra";
  if (/__[\w/-]+__|\{[^{}]*\|[^{}]*\}/.test(core)) return "wild";
  if (/^[([].*[)\]]$/s.test(core)) return "weighted";
  if (QUALITY.test(core)) return "quality";
  if (/^(\d\+?(girl|boy|other)s?|solo)$/i.test(core)) return "subject";
  if (/^(@|by |artist:)/i.test(core)) return "artist";
  if (/\\\(/.test(core)) return "named";
  return core.split(WORDS).length > 5 ? "sentence" : "plain";
}

const round64 = (n) => Math.floor(n / 64 + 0.5) * 64;

/** A preset with what is usual for its type of model, and without fields that type does not have. plugin.py does the same. */
export function settled(preset, spec) {
  if (!preset || !spec) return preset;
  const kind = preset.kind ?? "", other = new Set(spec.fields.filter((f) => f.only?.kind && !f.only.kind.includes(kind)).map((f) => f.key));
  return Object.fromEntries(Object.entries({ ...spec.usual?.kind?.[kind], ...preset }).filter(([key]) => !other.has(key)));
}

/** What a preset comes to, in a line. */
export function summary(preset, general) {
  const get = (key) => preset?.[key] ?? general[key], w = get("width"), h = get("height"), out = [];
  if (preset?.checkpoint) out.push(preset.checkpoint.replace(/\s*\[\w+\]$/, "").split(/[\\/]/).pop().replace(/\.(safetensors|ckpt|gguf|sft)$/i, ""));
  let size = `${w} × ${h}`;
  if (preset?.hires) {
    const x = preset.hires_width || 0, y = preset.hires_height || 0, by = preset.hires_scale ?? 2;
    size += ` → ${x || y ? `${round64(x || (y * w) / h)} × ${round64(y || (x * h) / w)}` : `${round64(w * by)} × ${round64(h * by)}`}`;
  }
  out.push(size, `${get("steps")} steps`, `CFG ${get("cfg")}`);
  if (preset?.shift !== undefined) out.push(`${preset.kind === "Flux.1" ? "Distilled CFG" : "Shift"} ${preset.shift}`);
  if (preset?.frames > 1) out.push(`${preset.frames} frames`);
  if (preset?.adetailer && (preset.ad_model || preset.ad_model2)) out.push("ADetailer");
  if (preset?.count > 1) out.push(`${preset.count} pictures`);
  return out.join(" · ");
}

/** Splits a prompt into the pieces one can act on, with everything between them kept, so that joining them gives the same text.
 *  Tags are parted by commas. Sentences are parted at their ends too. Brackets, as in (red hair, long:1.2), stay whole. */
export function piecesOf(text) {
  const out = [];
  let depth = 0, from = 0;
  const cut = (to) => {
    const part = text.slice(from, to), core = part.trim();
    if (!core) { if (part) out.push({ text: part, gap: true }); } else {
      const at = part.indexOf(core);
      if (at) out.push({ text: part.slice(0, at), gap: true });
      out.push({ text: core, kind: kindOf(core) });
      if (at + core.length < part.length) out.push({ text: part.slice(at + core.length), gap: true });
    }
    from = to;
  };
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === "\\") i++;
    else if (!depth && text.startsWith("BREAK", i) && !/\w/.test(text[i - 1] ?? " ") && !/\w/.test(text[i + 5] ?? " ")) {
      cut(i);
      out.push({ text: "BREAK", kind: "break" });
      from = i + 5;
      i += 4;
    } else if ("([<".includes(c)) depth++;
    else if (")]>".includes(c)) depth = Math.max(0, depth - 1);
    else if (!depth && (c === "," || c === "\n" || (/[.;!?]/.test(c) && /\s/.test(text[i + 1] ?? " ")))) {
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
  if (/[.!?](\s|$)/.test(text)) return false;
  const parts = piecesOf(text).filter((p) => !p.gap);
  return parts.length > 3 && parts.reduce((n, p) => n + p.text.split(WORDS).length, 0) / parts.length <= 4;
}

const same = (text) => text.replace(/^\((.*):[\d.]+\)$/s, "$1").replace(/[()[\]]/g, "").toLowerCase().replace(/\s+/g, " ").trim();

/** What is new in a prompt and what is gone, or null if the two have little in common. */
export function changesBetween(before, now) {
  const words = (t) => new Set(piecesOf(t).filter((p) => !p.gap).map((p) => p.text));
  const old = words(before), next = words(now);
  if (before === now || !old.size || !next.size) return null;
  const alike = (a, b) => { const x = new Set(same(a).split(" ")), y = new Set(same(b).split(" ")); return [...x].filter((w) => y.has(w)).length / Math.max(x.size, y.size); };
  const added = [...next].filter((p) => !old.has(p)), gone = [...old].filter((p) => !next.has(p));
  // A long sentence with one word changed is still the same prompt.
  const kept = [...next].filter((p) => old.has(p) || [...old].some((o) => alike(o, p) >= 0.5)).length;
  return kept / next.size < 0.4 ? null : { added: new Set(added), gone };
}

/** (tag:1.1), as Stable Diffusion reads it. */
export function weigh(piece, by) {
  const found = piece.match(/^\((.*):([\d.]+)\)$/s) ?? (/^\([^()]*\)$/s.test(piece) ? [0, piece.slice(1, -1), 1.1] : [0, piece, 1]);
  const weight = Math.round(Math.min(2, Math.max(0.1, Number(found[2]) + by)) * 10) / 10;
  return weight === 1 ? found[1] : `(${found[1]}:${weight})`;
}

/** Takes a piece out, with the comma that belonged to it. */
export function without(pieces, at) {
  const rest = pieces.slice();
  let from = at, count = 1;
  while (rest[from + count]?.gap && !rest[from + count].text.includes("\n") && count < 3) count++;
  if (from + count >= rest.length) while (rest[from - 1]?.gap && !rest[from - 1].text.includes("\n")) { from--; count++; }
  rest.splice(from, count);
  return rest.map((p) => p.text).join("");
}

export function filled(template, picks) {
  return template.replace(/\{([^{}]+)\}/g, (whole, name) => picks[name.trim()] ?? whole);
}

export default function components({ React, h, z, define, Icon, IconButton, CopyButton, Made, useBlock, useSaved }) {
  const { useState, useMemo, useRef, useEffect } = React;

  /** The prompt with its pieces to click. Commas are faint, and what a piece does gives it its colour. Sentences are left as text. */
  function Viewer({ text, added, picked, onPick, label }) {
    const pieces = useMemo(() => piecesOf(text), [text]);
    return h("p", { className: `forge-text ${isTags(text) ? "tags" : "prose"}`, "aria-label": label }, pieces.map((p, i) => (p.gap ? h("span", { key: i, className: "gap" }, p.text)
      : h("span", { // Not a button element, because those do not wrap like text.
        key: i, className: `${p.kind} ${added?.has(p.text) ? "added" : ""}`, title: WHAT[p.kind], ...(onPick ? {
          role: "button", tabIndex: 0, "aria-pressed": picked === i, onClick: () => onPick(picked === i ? null : i),
          onKeyDown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); onPick(picked === i ? null : i); } },
        } : {}),
      }, p.text))));
  }

  const LAST = "forge.preset"; // The one picked last in this browser goes on for the next prompts.
  const lastPick = () => { try { return localStorage.getItem(LAST); } catch { return null; } };

  /** The presets, the buttons that start Forge, and what came of it. */
  function Start({ text, negative, type, title, edited }) {
    const block = useBlock("forge");
    const presets = block.settings.presets ?? [];
    const [saved, setSaved] = useSaved(`${title}: preset`, null);
    const known = (id) => id === "" || presets.some((p) => p.id === id);
    const pick = [saved, lastPick()].find((id) => id !== null && known(id)) ?? presets[0]?.id ?? "";
    const preset = settled(presets.find((p) => p.id === pick), block.fields.find((f) => f.key === "presets"));
    const deaf = negative && (preset?.cfg ?? block.settings.cfg) <= 1;
    const [seed, setSeed] = useSaved(`${title}: seed`, "");
    const last = block.results(title).filter((e) => e.status === "done" && e.data?.Seed !== undefined).at(-1)?.data.Seed;
    const [sent, setSent] = useState(false);
    const go = async (action) => {
      setSent(true);
      await block.run(action, { text, title, source: title, data: { negative, type: type ?? "append", edited, preset: pick, ...(seed === "" ? {} : { seed: Number(seed) }) } });
      setSent(false);
    };
    return h(React.Fragment, null,
      h("footer", null,
        presets.length > 0 && h("select", { "aria-label": `Preset for ${title}`, title: "Preset", value: pick, disabled: block.live, onChange: (e) => { setSaved(e.target.value); try { localStorage.setItem(LAST, e.target.value); } catch { /* Then only here. */ } } },
          presets.map((p) => h("option", { key: p.id, value: p.id }, p.name)), h("option", { value: "" }, "No preset")),
        block.actions.map((a, i) => h("button", { key: a.id, type: "button", className: i ? "" : "primary", title: a.hint, disabled: block.live || sent || !text.trim(), onClick: () => void go(a.id) }, a.label)),
        h("span", { className: "forge-seed" },
          seed !== "" && h("span", { className: "hint", "aria-hidden": true }, "Seed"),
          h("input", { type: "text", inputMode: "numeric", "aria-label": `Seed for ${title}`, title: "The same seed gives the same picture again, so you see what a change does.", placeholder: `Seed: ${preset?.seed ?? "random"}`, value: seed, disabled: block.live,
            onChange: (e) => { const typed = e.target.value.replace(/\D/g, "").slice(0, 10); setSeed(typed && String(Math.min(Number(typed), 4294967295))); } }),
          seed !== "" ? h(IconButton, { icon: "close", size: 13, label: "Back to a random seed", onClick: () => setSeed("") })
            : last !== undefined && h("button", { type: "button", className: "link", title: `Seed ${last}: keeps the picture alike while you change the prompt or the preset`, onClick: () => setSeed(String(last)) }, "Keep the last seed")),
        h("span", { className: "forge-state" }, summary(preset, block.settings), deaf && " · At CFG 1, what to keep out does nothing")),
      h(Made, { plugin: "forge", source: title }));
  }

  function Prompt({ props }) {
    const title = props.title || "Image prompt", written = props.positive ?? "", wroteNegative = props.negative ?? "";
    const block = useBlock("forge");
    const [own, setOwn] = useSaved(`${title}: prompt`, null);
    const [ownNegative, setOwnNegative] = useSaved(`${title}: negative`, null);
    const wroteType = TYPES[props.type] ? props.type : "append";
    const [ownType, setOwnType] = useSaved(`${title}: type`, null);
    const text = own ?? written, negative = ownNegative ?? wroteNegative, type = ownType ?? wroteType;
    const edited = text !== written || negative !== wroteNegative || type !== wroteType;
    const [writing, setWriting] = useState(false);
    const [picked, setPicked] = useState(null);
    const [wishes, setWishes] = useState([]);
    const [wish, setWish] = useState("");
    const [showOld, setShowOld] = useState(true);
    const input = useRef(null), area = useRef(null);
    const before = useMemo(() => {
      if (block.live) return null;
      const all = block.earlier("ImagePrompt").map((e) => ({ title: e.props.title || "Image prompt", text: e.saved[`${e.props.title || "Image prompt"}: prompt`] ?? e.props.positive ?? "" }));
      return (all.find((e) => e.title === title && changesBetween(e.text, written)) ?? all.find((e) => changesBetween(e.text, written)))?.text ?? null;
    }, [block.live, title, written]);
    const changes = before && showOld ? changesBetween(before, text) : null;
    const pieces = useMemo(() => piecesOf(text), [text]);
    const piece = picked === null ? null : pieces[picked];
    const change = (next) => setOwn(next === written ? null : next);
    const swap = (next) => change(pieces.map((p, i) => (i === picked ? next : p.text)).join(""));
    useEffect(() => { if (writing && area.current) { area.current.style.height = "auto"; area.current.style.height = `${area.current.scrollHeight + 2}px`; } }, [writing, text]);
    const refine = () => {
      const asked = [...wishes, wish.trim()].filter(Boolean);
      if (!asked.length) return input.current?.focus();
      void block.send(`Change the image prompt “${title}”: ${asked.join("; ")}.`, edited ? `I changed this prompt myself. Start from it as it is now:\n${text}${negative ? `\n\nKept out of the image:\n${negative}` : ""}` : undefined);
      setWishes([]);
      setWish("");
    };
    return h("section", { className: "forge-prompt", "aria-label": title },
      h("header", null, h("h4", null, title),
        edited && h("button", { type: "button", className: "link", onClick: () => { setOwn(null); setOwnNegative(null); setOwnType(null); setPicked(null); } }, "Undo my changes"),
        before && !writing && h(IconButton, { icon: "layers", size: 15, label: showOld ? "Hide what changed" : "Show what changed", "aria-pressed": showOld, onClick: () => setShowOld(!showOld) }),
        h(IconButton, { icon: writing ? "check" : "edit", size: 15, label: writing ? "Done" : "Edit the text", onClick: () => { setWriting(!writing); setPicked(null); } }),
        h(CopyButton, { label: "Copy the prompt", text: () => text })),
      writing ? h("div", { className: "forge-write" },
        h("textarea", { ref: area, value: text, "aria-label": "Prompt", autoFocus: true, spellCheck: false, onChange: (e) => change(e.target.value) }),
        h("label", null, "Keep out of the image", h("textarea", { rows: 2, value: negative, spellCheck: false, onChange: (e) => setOwnNegative(e.target.value === wroteNegative ? null : e.target.value) })),
        h("label", { className: "forge-type" }, "This goes", h("select", { value: type, onChange: (e) => setOwnType(e.target.value === wroteType ? null : e.target.value) }, Object.entries(TYPES).map(([id, name]) => h("option", { key: id, value: id }, name)))))
        : h(React.Fragment, null,
          h(Viewer, { text, added: changes?.added, picked, onPick: block.live ? undefined : setPicked, label: "Prompt" }),
          piece && !piece.gap && h("div", { className: "forge-tools", role: "toolbar", "aria-label": `Change ${piece.text}` },
            h("button", { type: "button", onClick: () => swap(weigh(piece.text, 0.1)) }, "Stronger"),
            h("button", { type: "button", onClick: () => swap(weigh(piece.text, -0.1)) }, "Weaker"),
            h("button", { type: "button", onClick: () => { change(without(pieces, picked)); setPicked(null); } }, "Remove"),
            h("button", { type: "button", onClick: () => { setWish(`change “${piece.text}” to `); setPicked(null); input.current?.focus(); } }, "Change to…")),
          changes && changes.gone.length > 0 && h("p", { className: "forge-gone" }, h("span", null, "Taken out: "), changes.gone.map((t, i) => [i > 0 && ", ", h("del", { key: i }, t)])),
          negative && h("div", { className: "forge-negative" }, h("span", { title: `Goes ${TYPES[type]} own` }, type === "set" ? "Only kept out" : "Kept out"), h(Viewer, { text: negative, label: "Kept out of the image" }))),
      h("form", { className: "forge-refine", onSubmit: (e) => { e.preventDefault(); refine(); } },
        (props.ideas ?? []).filter((x) => typeof x === "string").map((idea) => h("button", {
          key: idea, type: "button", className: "forge-chip", "aria-pressed": wishes.includes(idea), disabled: block.live, onClick: () => setWishes(wishes.includes(idea) ? wishes.filter((w) => w !== idea) : [...wishes, idea]),
        }, idea)),
        h("span", { className: "forge-wish" },
          h("input", { ref: input, value: wish, "aria-label": `What to change in ${title}`, placeholder: wishes.length ? "And…" : "Change something…", disabled: block.live, onChange: (e) => setWish(e.target.value) }),
          (wishes.length > 0 || wish.trim()) && h("button", { type: "submit" }, "Ask"))),
      h(Start, { text, negative, type, title, edited }));
  }

  const ImagePrompt = define({
    name: "ImagePrompt",
    props: z.object({ title: z.string(), positive: z.string(), negative: z.string().optional(), ideas: z.array(z.string()).optional(), type: z.string().optional() }),
    description: "One image prompt with buttons to change it and to make the image",
    component: Prompt,
  });

  const PromptSet = define({
    name: "PromptSet",
    props: z.object({ prompts: z.array(ImagePrompt.ref) }),
    description: "Several different image prompts to choose from",
    component: function Set({ props, renderNode }) {
      const block = useBlock("forge");
      const prompts = (props.prompts ?? []).filter((p) => p?.props);
      return h("div", { className: "forge-set" },
        h("div", { className: "forge-grid" }, prompts.map((p, i) => h(React.Fragment, { key: i }, renderNode(p)))),
        prompts.length > 1 && h("button", { type: "button", className: "link", disabled: block.live, onClick: () => void block.send(`Give me ${prompts.length} more image prompts like these, all different from the ones so far.`) },
          `${prompts.length} more like these`));
    },
  });

  const PromptOption = define({
    name: "PromptOption",
    props: z.object({ name: z.string(), values: z.array(z.string()) }),
    description: "One thing that can vary in a PromptMixer, and its values",
    component: () => null,
  });

  const PromptMixer = define({
    name: "PromptMixer",
    props: z.object({ title: z.string(), template: z.string(), options: z.array(PromptOption.ref), negative: z.string().optional() }),
    description: "A prompt with places to fill, so the user can try combinations without asking again",
    component: function Mixer({ props }) {
      const title = props.title || "Mix a prompt", block = useBlock("forge");
      const options = (props.options ?? []).map((o) => o?.props).filter((o) => o?.name && o.values?.length);
      const [saved, setSaved] = useSaved(`${title}: picks`, {});
      const picks = Object.fromEntries(options.map((o) => [o.name, o.values.includes(saved[o.name]) ? saved[o.name] : o.values[0]]));
      const text = filled(props.template ?? "", picks), negative = props.negative ?? "";
      const chance = () => setSaved(Object.fromEntries(options.map((o) => [o.name, o.values[Math.floor(Math.random() * o.values.length)]])));
      return h("section", { className: "forge-prompt", "aria-label": title },
        h("header", null, h("h4", null, title), h("button", { type: "button", className: "link", onClick: chance }, "Surprise me"), h(CopyButton, { label: "Copy the prompt", text: () => text })),
        options.map((o) => h("div", { key: o.name, className: "forge-option", role: "radiogroup", "aria-label": o.name }, h("span", null, o.name.replace(/[_-]/g, " ")),
          h("div", null, o.values.map((v) => h("button", { key: v, type: "button", role: "radio", className: "forge-chip", "aria-checked": picks[o.name] === v, onClick: () => setSaved({ ...picks, [o.name]: v }) }, v))))),
        h(Viewer, { text, label: "Prompt", added: new Set(piecesOf(text).filter((p) => !p.gap && Object.values(picks).some((v) => p.text.includes(v))).map((p) => p.text)) }),
        negative && h("div", { className: "forge-negative" }, h("span", null, "Kept out"), h(Viewer, { text: negative, label: "Kept out of the image" })),
        h(Start, { text, negative, title, edited: true }));
    },
  });

  return [ImagePrompt, PromptSet, PromptOption, PromptMixer];
}
