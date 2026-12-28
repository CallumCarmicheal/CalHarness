import { expect, test } from "vitest";
import { roughly, shareOf, tokensOf } from "./tokens";

test("what a file of the Library takes", () => {
    expect(tokensOf({ kind: "text", size: 3700 })).toBe(1000);
    expect(tokensOf({ kind: "text", size: 0 })).toBe(0);
    expect(tokensOf({ kind: "text", size: 1 })).toBe(1);
    expect(tokensOf({ kind: "image", size: 4_000_000 })).toBe(1000);

    expect([7, 344, 999, 1234, 47_300, 2_340_000].map(roughly)).toEqual([
        "~7",
        "~340",
        "~1K",
        "~1.2K",
        "~47K",
        "~2.3M"
    ]);
});

test("its part of the context", () => {
    expect(
        [
            [10, 8192],
            [2048, 8192],
            [9000, 8192],
            [10, null]
        ].map(([n, of]) => shareOf(n!, of))
    ).toEqual(["under 1% of the context", "25% of the context", "more than the whole context", ""]);
});
