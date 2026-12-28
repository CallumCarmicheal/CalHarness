import { expect, test } from "vitest";
import { readAppearance } from "./appearance";
import { lookText, readLook } from "./lookFile";

const file = (look: object, more = {}) => JSON.stringify({ format: "calharness-look", version: 1, look, ...more });

test("a look goes out and comes back", () => {
    const theirs = readAppearance({
        theme: "tokyo",
        accent: "#d45c94",
        size: 18,
        colours: ["#111111"],
        css: ".x{}",
        sendKey: "ctrl",
        steps: "shown",
        backdrop: "dots",
        own: { light: ["#ffffff", "#eeeeee", "#111111", "#aa0000"] }
    });

    const mine = readAppearance({ colours: ["#222222"] });
    const text = lookText(theirs);

    expect(text).not.toContain("sendKey");
    const got = readLook("```json\n" + text + "\n```", mine);

    expect(got.look).toEqual({ ...theirs, css: "", sendKey: "enter", colours: ["#222222", "#111111"] });

    expect(got).toMatchObject({
        css: ".x{}",
        changes: ["Colours and theme", "Fonts and text", "Thinking and tool calls", "Saved colours"]
    });

    expect(readLook(lookText(mine), mine).changes).toEqual([]);
});

test("what is broken or unknown changes nothing", () => {
    const mine = readAppearance({ theme: "tokyo", size: 18 });

    expect(
        readLook(file({ theme: "nope", size: "big", evil: 1, sendKey: "ctrl", motion: false, radius: 900 }), mine).look
    ).toEqual({ ...mine, radius: 24 });

    for (const text of [
        "",
        "x",
        "{}",
        "null",
        '{"format":"calharness-chat"}',
        file({}, { version: 2 }),
        file({}, { look: 5 })
    ]) {
        expect(() => readLook(text, mine)).toThrow();
    }
});
