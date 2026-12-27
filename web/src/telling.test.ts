import { expect, test } from "vitest";
import { fenceFor, labelFor, mergeRequest, placeIn } from "./telling";

test("a label says where its text belongs", () => {
  for (const [source, key] of [["plugin-forge", "ui.prompt"], ["My server 1.0", "tool/read:file/päth"]]) {
    expect(labelFor(source, key)).not.toMatch(/\s/);
    expect(placeIn(labelFor(source, key))).toEqual({ source, key });
  }
  for (const label of ["python", "own-text:", "own-text:a", "own-text:a:b:c", "own-text:%:b"]) expect(placeIn(label)).toBeNull();
});

test("the fence is longer than those inside", () => {
  expect(fenceFor("plain `code`")).toBe("```");
  expect(fenceFor("a", "````\nx\n````")).toBe("`````");
  const text = mergeRequest({ source: "plugin-forge", name: "Forge", kind: "plugin", texts: [] }, { key: "prompt", original: "new\n```forge\n```", base: "old", how: "replace", text: "mine", result: "mine", tokens: 1, earlier: [] });
  expect(text).toContain("````own-text:plugin-forge:prompt");
  for (const part of ["old", "mine", "```forge"]) expect(text).toContain(part);
});
