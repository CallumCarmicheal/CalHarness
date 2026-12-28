import { expect, test } from "vitest";
import { splitReply } from "./segments";

const kinds = (text: string) =>
    splitReply(text)
        .map((s) => s.kind)
        .join(" ");

test("which blocks are shown live", () => {
    expect(kinds("a\n```html-live\n<b>x</b>\n```\nb")).toBe("markdown html markdown");
    expect(kinds("```svg\n<svg viewBox='0 0 1 1'></svg>\n```")).toBe("svg");
    expect(kinds("```xml\n<?xml version='1.0'?>\n<!-- a -->\n<svg></svg>\n```")).toBe("svg");
    expect(kinds("```html\n<b>x</b>\n```\n```xml\n<a/>\n```\n```svg\nnot one\n```")).toBe("markdown");
    expect(splitReply("```html-live\n<b>")[0].closed).toBe(false);
});
