import { expect, test } from "vitest";
import { owned } from "./ChatLinks";

test("what an agent asked stands below it", () => {
    const list = [{ id: "ask", under: "b" }, { id: "a" }, { id: "b" }, { id: "lost", under: "not here" }];

    expect(owned(list).map((r) => [r.item.id, r.below])).toEqual([
        ["b", false],
        ["ask", true],
        ["a", false],
        ["lost", false]
    ]);
});
