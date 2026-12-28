import { expect, test } from "vitest";
import { find, forMode, split, type Command } from "./commands";

const c = (id: string, title: string, more: Partial<Command> = {}): Command => ({
    id,
    title,
    group: "Actions",
    ...more
});

const all = [
    c("new", "New chat"),
    c("theme", "Change the theme…", { words: "colours dark" }),
    c("temp", "Temperature", { group: "Settings", quiet: true }),
    c("ren", "Renew the title")
];

const ids = (query: string, recent: string[] = []) =>
    find(all, query, recent).map((s) => [s.name, ...s.items.map((i) => i.id)]);

test("the palette finds commands by title first, then by other words", () => {
    expect(ids("new")).toEqual([["Actions", "new", "ren"]]);
    expect(ids("dark theme")).toEqual([["Actions", "theme"]]);
    expect(ids("temp")).toEqual([["Settings", "temp"]]);
    expect(ids("zzz")).toEqual([]);
});

test("the first character says what is searched", () => {
    expect([split("> new"), split("@"), split("a > b"), split("")]).toEqual([
        [">", " new"],
        ["@", ""],
        ["", "a > b"],
        ["", ""]
    ]);

    const some = [
        ...all,
        c("chat", "A chat", { group: "Chats" }),
        c("tool", "echo", { group: "Tools", quiet: true }),
        c("message", "Hi", { group: "Messages" })
    ];

    expect(forMode(some, "").map((x) => x.id)).toEqual(["new", "theme", "temp", "ren", "chat", "tool"]);
    expect(forMode(some, "@").map((x) => x.id)).toEqual(["chat"]);
    expect(forMode(some, "#").map((x) => x.id)).toEqual(["message"]);
    expect(forMode(some, "!")).toMatchObject([{ id: "tool", quiet: false }]);
    expect(forMode(some, ">").map((x) => x.id)).toEqual(["new", "theme", "ren"]);
});

test("without a query it shows what was used last and hides quiet ones", () => {
    expect(ids("", ["temp", "gone"])).toEqual([
        ["Used last", "temp"],
        ["Actions", "new", "theme", "ren"]
    ]);
});

test("what is for the open chat comes first", () => {
    const some = [
        c("set", "Settings"),
        c("folder", "Forge folder", { group: "Settings", quiet: true }),
        c("fold", "Fold all blocks", {
            group: "This chat",
            hint: "Forge image generator",
            words: "images",
            quiet: true
        }),
        c("chat-set", "Settings for this chat", { group: "This chat" })
    ];

    const names = (query: string, recent: string[] = []) => find(some, query, recent).map((s) => s.name);

    expect(names("forge")).toEqual(["This chat", "Settings"]);
    expect(names("sett")[0]).toBe("This chat");
    expect(names("settings")[0]).toBe("Actions"); // Typed in full.
    expect(names("", ["set"])).toEqual(["Used last", "This chat"]);
    const off = some.map((x) => (x.group === "This chat" ? { ...x, off: "There are none" } : x));

    expect(find(off, "forge", [])[0].name).toBe("Settings");
});
