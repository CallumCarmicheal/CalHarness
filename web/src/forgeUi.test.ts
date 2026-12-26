import { expect, test } from "vitest";
// The plugin is plain JavaScript, because the page loads it without a build.
// @ts-ignore
import { changesBetween, filled, isTags, piecesOf, weigh, without } from "../../plugins/forge/ui.js";

const TAGS = "1girl, (red hair, long hair:1.2), <lora:ink:0.8>, night sky,\nmasterpiece";
const PROSE = "A woman in a red coat, seen from behind. She waits at a tram stop at 2.5 degrees.";
const texts = (t: string) => piecesOf(t).filter((p: any) => !p.gap).map((p: any) => p.text);

test("pieces join to the same text", () => {
  for (const t of [TAGS, PROSE, "", "  ,, a \\(b, c\\) ", "(open, bracket", "one.\n\ntwo!"]) expect(piecesOf(t).map((p: any) => p.text).join("")).toBe(t);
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
