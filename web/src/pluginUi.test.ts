import { expect, test } from "vitest";
import { blockId } from "./pluginUi";

// The server finds the same block by it, see tests/test_panels.py.
test("the name of a block", () => {
    expect([blockId("Dish", " boil it\n"), blockId("dish", "Füße 🍲"), blockId("dish", "")]).toEqual([
        "dish:11i3w5s",
        "dish:18osr93",
        "dish:45h"
    ]);
});
