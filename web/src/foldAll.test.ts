import { expect, test } from "vitest";
import { foldAll, foldedNow, goOwnWay, toldFor } from "./foldAll";

const at = (what: "blocks" | "pictures", place = "m1 Fox", chat = "c") => toldFor(chat, "forge", what, place);
const tell = (blocks: boolean, pictures: boolean) => foldAll("c", "forge", { blocks, pictures });

test("all blocks fold, and their pictures can be opened alone", () => {
    expect(at("blocks")).toBe(null);
    expect(foldedNow("c", "forge", "blocks")).toBe(false);
    tell(true, true);
    expect([at("blocks"), at("pictures")]).toEqual([true, true]);
    tell(true, false);
    expect([at("blocks"), at("pictures")]).toEqual([true, false]);
    expect([foldedNow("c", "forge", "blocks"), foldedNow("c", "forge", "pictures")]).toEqual([true, false]);

    expect([
        at("blocks", "m1 Fox", "another chat"),
        toldFor(undefined, "forge", "blocks", "m1 Fox"),
        toldFor("c", "other", "blocks", "m1 Fox")
    ]).toEqual([null, null, null]);
});

test("a press on one counts until all are told again", () => {
    tell(true, false);
    goOwnWay("c", "forge", "blocks", ["m1 Fox"]);
    expect([at("blocks"), at("blocks", "m2 Owl"), at("pictures")]).toEqual([null, true, false]);
    tell(true, true);
    expect(at("blocks")).toBe(true);
    tell(false, false);
    expect([at("blocks"), at("pictures")]).toEqual([false, false]);
});
