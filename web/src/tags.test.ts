import { expect, test } from "vitest";
import { cutTags, findMade, madeIn, nameOf, picturesIn, readTag, type Made } from "./tags";

const made = (tag: string, label: string, images = ["/a"]): Made => ({
    message: "m",
    extra: tag,
    tag,
    label,
    status: "done",
    images
});

const all = [
    made("forge:fox-1", "Fox in snow"),
    made("forge:fox-2", "Fox in snow", ["/a", "/b"]),
    made("forge:sea-1", "Sea")
];

test("tags in a text", () => {
    expect(
        cutTags("make #forge:fox-1, like #forge:none and a#forge:fox-1", all).map((p) => [p.text, !!p.made])
    ).toEqual([
        ["make ", false],
        ["#forge:fox-1", true],
        [", like #forge:none and a#forge:fox-1", false]
    ]);

    expect(cutTags("See #forge:fox-2.", all).map((p) => p.text)).toEqual(["See ", "#forge:fox-2", "."]);
    expect(findMade(all, "forge:fox-2.2")?.images).toEqual(["/b"]);
    expect(findMade(all, "forge:fox-2.3")).toBeUndefined();
});

test("what fits while it is written", () => {
    const names = (text: string) => readTag(text, text.length, all)?.items.map((m) => m.tag);

    expect(readTag("#img1", 5, [made("img:1", "car.png"), made("img:2", "hat.png")])?.items.map((m) => m.tag)).toEqual([
        "img:1"
    ]);

    expect(names("#")).toEqual(["forge:sea-1.1", "forge:fox-2.1", "forge:fox-2.2", "forge:fox-1.1"]);
    expect(names("like #forge:f")).toEqual(["forge:fox-2.1", "forge:fox-2.2", "forge:fox-1.1"]);
    expect(names("(#sno")).toEqual(["forge:fox-2.1", "forge:fox-2.2", "forge:fox-1.1"]);
    expect(names("#forge:fox-2.")).toEqual(["forge:fox-2.1", "forge:fox-2.2"]);

    for (const none of ["# ", "#include", "a#", "#forge:sea-1.1", "#forge:sea-1.1 ", "#123", "C#"]) {
        expect(names(none)).toBeUndefined();
    }
});

test("pictures the user attached", () => {
    const messages = [
        {
            id: "u",
            role: "user",
            parts: [
                { type: "image", url: "/p", name: "car.png", tag: "img:1" },
                { type: "image", url: "/q", tag: "forge:x-1" }
            ]
        },
        {
            id: "a",
            role: "assistant",
            parts: [],
            extras: [
                { id: "e", tag: "forge:fox-1", label: "Fox", status: "done", images: ["/a", "/c"], numbers: [1, 3] }
            ]
        }
    ] as any;

    const all = madeIn(messages);

    expect(all.map((m) => [m.message, m.tag, m.label])).toEqual([
        ["u", "img:1", "car.png"],
        ["a", "forge:fox-1", "Fox"]
    ]);

    expect(picturesIn(all[1])).toEqual([
        { url: "/a", tag: "forge:fox-1.1" },
        { url: "/c", tag: "forge:fox-1.3" }
    ]);

    expect(readTag("#image:", 7, all)?.items.map((i) => i.tag)).toEqual(["img:1"]);
});

test("later pictures of one card", () => {
    const card = [
        made("forge:car-1", "Car"),
        made("forge:car-1.2", "Car", ["/b"]),
        made("forge:car-1.3", "Car", ["/c", "/d"]),
        { ...made("forge:car-1.5", "Car", []), status: "running" as const }
    ];

    expect(card.flatMap(picturesIn).map((p) => p.tag)).toEqual([
        "forge:car-1.1",
        "forge:car-1.2",
        "forge:car-1.3",
        "forge:car-1.4"
    ]);

    expect(["1", "1.1", "1.2", "1.4"].map((n) => findMade(card, `forge:car-${n}`)?.images)).toEqual([
        ["/a"],
        ["/a"],
        ["/b"],
        ["/d"]
    ]);

    expect(findMade(card, "forge:car-1.5")?.status).toBe("running");
    expect(findMade(card, "forge:car-1.6")).toBeUndefined();

    expect(card.map(nameOf)).toEqual([
        "forge:car-1.1",
        "forge:car-1.2",
        "forge:car-1.3 #forge:car-1.4",
        "forge:car-1.5"
    ]);
});
