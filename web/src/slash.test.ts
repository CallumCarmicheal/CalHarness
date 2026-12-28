import { expect, test } from "vitest";
import type { Command } from "./commands";
import { matching, readSlash } from "./slash";

const COMMANDS: Command[] = [
    { id: "new", group: "", title: "New chat", slash: ["new"], run: () => {} },
    {
        id: "rename",
        group: "",
        title: "Rename this chat",
        slash: ["rename", "title"],
        ask: { placeholder: "New title", run: () => {} }
    },
    { id: "retry", group: "", title: "Regenerate the last reply", slash: ["retry"], run: () => {} },
    {
        id: "model",
        group: "",
        title: "Change the model",
        slash: ["model"],
        list: () => [
            { id: "a", group: "", title: "Alpha 7B" },
            { id: "b", group: "", title: "Beta 7B" }
        ]
    },
    { id: "dark", group: "", title: "Dark mode" }
];

const read = (text: string) => readSlash(text, () => COMMANDS);

test("finds commands while they are typed", () => {
    const names = (q: string) =>
        matching(
            COMMANDS.filter((c) => c.slash),
            q
        ).map((c) => c.id);

    expect(names("")).toEqual(["new", "rename", "retry", "model"]);
    expect(names("re")).toEqual(["rename", "retry"]);
    expect(names("title")).toEqual(["rename"]);
    expect(names("reg")).toEqual(["retry"]);
    expect(names("zzz")).toEqual([]);
});

test("points to the command palette for what is only there", () => {
    expect(read("/dark")).toMatchObject({ items: [], elsewhere: true });
    expect(read("/dark now")).toMatchObject({ items: [], elsewhere: true, after: "now" });
    expect(read("/re")).toMatchObject({ items: [{ id: "rename" }, { id: "retry" }] });
    expect(read("/zzz")).toMatchObject({ items: [] });
    expect(read("/zzz")).not.toHaveProperty("elsewhere");
});

test("knows a command from text", () => {
    for (const text of [
        "",
        "hello /new",
        "/usr/bin is a folder",
        "/ hello",
        " /new",
        " /what is this",
        "/2+2",
        "/2 apples"
    ]) {
        expect(read(text)).toBeNull();
    }

    expect(read("/")).toMatchObject({ state: "name", query: "" });

    expect([read("/new "), read("/new and more")]).toMatchObject([
        { state: "name", items: [{ id: "new" }], after: "" },
        { state: "name", items: [{ id: "new" }], after: "and more" }
    ]);

    expect(read("/what is this")).toMatchObject({ state: "name", items: [], after: "is this" });
    expect(read("/Rename ")).toMatchObject({ state: "rest", rest: "", items: null });
    expect(read("/title My  lamp\nx")).toMatchObject({ state: "rest", rest: "My  lamp\nx" });
    const model = read("/model be");

    expect(model?.state === "rest" && model.items?.map((c) => c.id)).toEqual(["b"]);
});

test("commands of plugins have its name before a colon", () => {
    const forge = [
        ...COMMANDS,
        {
            id: "gen",
            group: "",
            title: "Write a prompt",
            slash: ["forge:gen"],
            ask: { placeholder: "", empty: true, run: () => {} }
        }
    ];

    expect(readSlash("/forge:gen a red fox", () => forge)).toMatchObject({
        state: "rest",
        rest: "a red fox",
        command: { id: "gen" }
    });

    for (const typed of ["/forge", "/forge:", "/gen"]) {
        expect(readSlash(typed, () => forge)).toMatchObject({ state: "name", items: [{ id: "gen" }] });
    }

    expect(readSlash("/a:b:c", () => forge)).toBeNull();
});
