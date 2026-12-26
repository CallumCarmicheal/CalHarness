import { expect, test } from "vitest";
import { cutTags, findMade, readTag, type Made } from "./tags";

const made = (tag: string, label: string, images = ["/a"]): Made => ({ message: "m", extra: tag, tag, label, status: "done", images });
const all = [made("forge:fox-1", "Fox in snow"), made("forge:fox-2", "Fox in snow", ["/a", "/b"]), made("forge:sea-1", "Sea")];

test("tags in a text", () => {
  expect(cutTags("make #forge:fox-1, like #forge:none and a#forge:fox-1", all).map((p) => [p.text, !!p.made])).toEqual([["make ", false], ["#forge:fox-1", true], [", like #forge:none and a#forge:fox-1", false]]);
  expect(cutTags("See #forge:fox-2.", all).map((p) => p.text)).toEqual(["See ", "#forge:fox-2", "."]);
  expect(findMade(all, "forge:fox-2.2")?.images).toEqual(["/b"]);
  expect(findMade(all, "forge:fox-2.3")).toBeUndefined();
});

test("what fits while it is written", () => {
  const names = (text: string) => readTag(text, text.length, all)?.items.map((m) => m.tag);
  expect(names("#")).toEqual(["forge:sea-1", "forge:fox-2", "forge:fox-1"]);
  expect(names("like #forge:f")).toEqual(["forge:fox-2", "forge:fox-1"]);
  expect(names("(#sno")).toEqual(["forge:fox-2", "forge:fox-1"]);
  for (const none of ["# ", "#include", "a#", "#forge:sea-1 ", "#123", "C#"]) expect(names(none)).toBeUndefined();
});
