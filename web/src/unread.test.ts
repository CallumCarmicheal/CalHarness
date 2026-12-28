import { expect, test } from "vitest";
import type { Message } from "./types";
import { ago, cutAt, markFor, seenIn } from "./unread";

const message = (id: string, ...texts: string[]) =>
    ({ id, parts: texts.map((text) => ({ type: "text", text })) }) as unknown as Message;

test("nothing is new when nothing changed, or when the chat was never seen", () => {
    const path = [message("a", "one"), message("b", "two")];

    expect(markFor(path, seenIn(path))).toBeNull();
    expect(markFor(path, undefined)).toBeNull();
    expect(markFor(path, { message: "gone", parts: 1, chars: 1 })).toBeNull();
});

test("the line goes before a new message, or inside one that went on", () => {
    const seen = seenIn([message("a", "one")]);

    expect(markFor([message("a", "one"), message("b", "two")], seen)).toEqual({ before: "b" });
    expect(markFor([message("a", "one more")], seen)).toEqual({ inside: "a", part: 0, chars: 3 });
    expect(markFor([message("a", "one", "two")], seen)).toEqual({ inside: "a", part: 1, chars: 0 });
    expect(markFor([message("a", "one")], seenIn([message("a")]))).toEqual({ inside: "a", part: 0, chars: 0 });
});

test("the time since a chat was seen", () => {
    const now = Date.now();
    const minutes = [0.5, 1, 59, 60, 1440, 3 * 1440, 10_080, 60_000, 600_000];

    expect(minutes.map((m) => ago(now - m * 60_000, now))).toEqual([
        "just now",
        "1 minute ago",
        "59 minutes ago",
        "1 hour ago",
        "1 day ago",
        "3 days ago",
        "1 week ago",
        "1 month ago",
        "1 year ago"
    ]);
});

test("text is cut at the start of a paragraph, never in a code block", () => {
    const text = "First.\n\nSecond goes on.\n\nThird.";

    expect(cutAt(text, 14)).toEqual(["First.\n\n", "Second goes on.\n\nThird."]);
    expect(cutAt(text, 3)).toBeNull();
    const code = "Look:\n\n```js\na\n\nb\n```\n\nEnd.";

    expect(cutAt(code, 17)).toEqual(["Look:\n\n", "```js\na\n\nb\n```\n\nEnd."]);
    expect(cutAt(code, code.length)).toEqual(["Look:\n\n```js\na\n\nb\n```\n\n", "End."]);
});
