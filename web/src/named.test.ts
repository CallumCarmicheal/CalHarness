import { expect, test } from "vitest";
import { findNamed, hide, show, withNames } from "./named";
import { cutTags, readTag } from "./tags";

const item = (id: string, path: string, more = {}) => ({
    id,
    path,
    kind: "text" as const,
    url: null,
    size: 10,
    updated_at: 0,
    base: false,
    ...more
});

const all = withNames([
    item("a1", "work/plan"),
    item("a2", "work/plan.md"),
    item("a3", "Plan for May.md", { updated_at: 5 }),
    item("b1", "one/notes.md"),
    item("b2", "two/notes.md"),
    item("c1", "guides", { kind: "folder", base: true })
]);

test("names stand for ids, and back", () => {
    const kept = "See #lib:a3, #lib:a2 and #kb:c1. Not #lib:zz or x#lib:a1";
    const shown = "See #lib:Plan for May.md, #lib:plan.md and #kb:guides. Not #lib:zz or x#lib:a1";

    expect(show(kept, all)).toBe(shown);
    expect(hide(shown, all)).toBe(kept);
    expect(hide("#library:plan #knowledge:guides", all)).toBe("#lib:a1 #kb:c1");
});

test("two with one name have their folders", () => {
    expect(all.filter((i) => i.id.startsWith("b")).map((i) => i.name)).toEqual(["one/notes.md", "two/notes.md"]);
    expect(hide("#lib:two/notes.md", all)).toBe("#lib:b2");
});

test("only whole names count", () => {
    expect(findNamed("#lib:plans #lib:plan-b #lib:pla", all)).toEqual([]);

    expect(cutTags("a #lib:plan.md, b", [], all).map((p) => [p.text, p.item?.id])).toEqual([
        ["a ", undefined],
        ["#lib:plan.md", "a2"],
        [", b", undefined]
    ]);
});

test("what fits while it is written", () => {
    const found = (text: string) => readTag(text, text.length, [], all)?.items.map((i) => i.tag);

    expect(found("#lib:pl")).toEqual(["lib:Plan for May.md", "lib:plan", "lib:plan.md"]);
    expect(found("#kb:")).toEqual(["kb:guides"]);
    expect(found("#gui")).toEqual(["kb:guides"]);

    for (const none of ["#lib:plan.md ", "#123", "#forge:pl", "a#lib:"]) {
        expect(found(none)).toBeUndefined();
    }
});
