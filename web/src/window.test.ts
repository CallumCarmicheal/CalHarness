import { expect, test } from "vitest";
import type { Message } from "./types";
import { Drawn, firstWhere, guessHeight } from "./window";

test("the first place that passes is found, also when none or all do", () => {
    for (const at of [0, 1, 37, 99, 100]) {
        expect(firstWhere(100, (i) => i >= at)).toBe(at);
    }

    expect(firstWhere(0, () => true)).toBe(0);
});

test("only the message that changes is told", () => {
    const drawn = new Drawn();
    const told: string[] = [];

    for (const id of ["a", "b"]) {
        drawn.listen(id, () => told.push(id));
    }

    expect([drawn.set("a", true), drawn.set("a", true), drawn.set("a", false)]).toEqual([true, false, true]);
    expect(told).toEqual(["a", "a"]);
});

test("a longer message is guessed to be taller", () => {
    const of = (text: string) =>
        guessHeight({ role: "assistant", parts: [{ type: "text", text }] } as unknown as Message, 760);

    expect(of("word ".repeat(400))).toBeGreaterThan(of("word") * 5);
    expect(of("```\n" + "a\n".repeat(50) + "```")).toBeGreaterThan(1000);
});
