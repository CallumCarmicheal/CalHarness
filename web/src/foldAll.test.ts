import { expect, test } from "vitest";
import { foldAll, foldings, goOwnWay, toldFor } from "./foldAll";

const at = (what: "blocks" | "pictures", place = "m1 Fox", chat = "c") => toldFor(chat, "forge", what, place);
const run = (id: string) => foldAll("c", "forge", foldings("Forge blocks").find((f) => f.id === id)!.to);

test("all blocks fold, and their pictures can be opened alone", () => {
    expect(at("blocks")).toBe(null);
    run("fold");
    expect([at("blocks"), at("pictures")]).toEqual([true, true]);
    run("unfold-pictures");
    expect([at("blocks"), at("pictures")]).toEqual([true, false]);

    expect([
        at("blocks", "m1 Fox", "another chat"),
        toldFor(undefined, "forge", "blocks", "m1 Fox"),
        toldFor("c", "other", "blocks", "m1 Fox")
    ]).toEqual([null, null, null]);
});

test("a press on one counts until all are told again", () => {
    run("only-pictures");
    goOwnWay("c", "forge", "blocks", ["m1 Fox"]);
    expect([at("blocks"), at("blocks", "m2 Owl"), at("pictures")]).toEqual([null, true, false]);
    run("fold");
    expect(at("blocks")).toBe(true);
    run("unfold");
    expect([at("blocks"), at("pictures")]).toEqual([false, null]); // Pictures as each was left.
});
