import { expect, test } from "vitest";
// The plugin is plain JavaScript, because the page loads it without a build.
// @ts-ignore
import { changesBetween, filled, isTags, kindOf, newWords, parse, piecesOf, summary, view, weigh, without } from "../../plugins/forge/ui.js";

const TAGS = "1girl, (red hair, long hair:1.2), <lora:ink:0.8>, night sky,\nmasterpiece";
const PROSE = "A woman in a red coat, seen from behind. She waits at a tram stop at 2.5 degrees.";
const texts = (t: string) => piecesOf(t).filter((p: any) => !p.gap).map((p: any) => p.text);

test("pieces join to the same text", () => {
  for (const t of [TAGS, PROSE, "a cat BREAK a dog,BREAK", "BREAKFAST at home", "", "  ,, a \\(b, c\\) ", "(open, bracket", "one.\n\ntwo!"]) expect(piecesOf(t).map((p: any) => p.text).join("")).toBe(t);
  expect(texts(TAGS)).toEqual(["1girl", "(red hair, long hair:1.2)", "<lora:ink:0.8>", "night sky", "masterpiece"]);
  expect(texts(PROSE)).toEqual(["A woman in a red coat", "seen from behind", "She waits at a tram stop at 2.5 degrees"]);
  expect([isTags(TAGS), isTags(PROSE)]).toEqual([true, false]);
});

test("weights and taking pieces out", () => {
  expect([weigh("cat", 0.1), weigh("(cat:1.1)", -0.1), weigh("(cat)", 0.1), weigh("(a, b:1.2)", 0.1), weigh("(cat:2)", 0.1)]).toEqual(["(cat:1.1)", "cat", "(cat:1.2)", "(a, b:1.3)", "(cat:2)"]);
  const pieces = piecesOf("a, b, c");
  expect([0, 2, 4].map((i) => pieces.filter((p: any) => !p.gap)[i / 2]).map((p) => without(pieces, pieces.indexOf(p)))).toEqual(["b, c", "a, c", "a, b"]);
});

test("what changed", () => {
  const made = changesBetween("a woman, blonde hair, night, rain", "a woman, black hair, night, rain");
  expect([[...made!.added], made!.gone]).toEqual([["black hair"], ["blonde hair"]]);
  expect(changesBetween("a woman, blonde hair, night", "sunset over the sea, golden light, waves")).toBeNull();
  expect(changesBetween("A tall woman with blonde hair stands in the rain", "A tall woman with black hair stands in the rain")).not.toBeNull();
  expect(filled("a {hair} cat, {x}", { hair: "red" })).toBe("a red cat, {x}");
});

test("what stands in a block", () => {
  expect(parse("a cat, <lora:ink:1>")).toBeNull();
  expect(parse('<title>Fox</title>\n<positive>\na (fox:1.2), <lora:ink:0.8>\n</positive>\n<negative type="set">text</negative>\n<ideas>Snow | Rain</ideas>'))
    .toEqual({ title: "Fox", positive: "a (fox:1.2), <lora:ink:0.8>", negative: "text", type: "set", ideas: ["Snow", "Rain"] });
  expect(parse("<positive>x</positive><negative>y</negative>")).toMatchObject({ negative: "y", type: "append" });
  // While it is written.
  for (const [text, positive] of [["<", ""], ["<pos", ""], ["<positive>\na f", "a f"], ["<positive>a fox</posi", "a fox"], ["<positive>a fox</positive>\n<neg", "a fox"]]) expect(parse(text)).toMatchObject({ positive, negative: null });
  expect(view("forgeui", '<positive>say "hi"\nnow</positive>')).toContain('ImagePrompt("Image prompt", "say \\"hi\\"\\nnow", null, [], "append")');
});

test("what a piece is", () => {
  const kinds = { "1girl": "subject", "masterpiece": "quality", "score_9": "quality", "@wlop": "artist", "hatsune miku \\(vocaloid\\)": "named", "(red:1.2)": "weighted", "<lora:x:1>": "extra", "{red|blue} hair": "wild", "__hair__": "wild", "red hair": "plain",
    "a woman waits at the tram stop": "sentence" };
  expect(Object.fromEntries(Object.keys(kinds).map((k) => [k, kindOf(k)]))).toEqual(kinds);
  expect(texts("a cat BREAK a dog")).toEqual(["a cat", "BREAK", "a dog"]);
});

test("a preset in a line", () => {
  const general = { width: 1024, height: 1024, steps: 25, cfg: 6 };
  expect(summary(undefined, general)).toBe("1024 × 1024 · 25 steps · CFG 6");
  expect(summary({ checkpoint: "sub\\anima.safetensors [abc123]", width: 960, height: 1680, hires: true, cfg: 3, shift: 3 }, general)).toBe("anima · 960 × 1680 → 1920 × 3392 · 25 steps · CFG 3 · Shift 3");
});

test("only the new words of a changed part are marked", () => {
  const fresh = (now: string, old: string[]) => newWords(now, old).filter((r: any) => r.fresh).map((r: any) => r.text);
  const old = "a young woman with long wavy brown hair standing in a sunlit kitchen", now = "a young woman with brown hair in a loose low bun standing in a sunlit kitchen";
  expect(fresh(now, ["soft light", old])).toEqual(["loose low bun"]);
  expect(newWords(now, [old]).map((r: any) => r.text).join("")).toBe(now);
  expect(fresh("night city", ["soft light"])).toEqual(["night city"]);
  expect(view("forgeui", "<id>fox-snow</id><title>Fox</title><positive>a fox</positive>")).toContain('"append", "fox-snow"');
});
