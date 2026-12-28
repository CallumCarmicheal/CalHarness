import { expect, test } from "vitest";
import { withIcons } from "./localImages";

test("an icon by its name alone is wrapped", () => {
    expect(withIcons('a = IconText("sparkles", "soft", "m", "Pro", "Most popular")')).toBe(
        'a = IconText(Icon("sparkles"), "soft", "m", "Pro", "Most popular")'
    );

    expect(withIcons('b = TagBlock([Tag("New", "star", "sm"), Tag("a, b (c)", "circle-check")])')).toBe(
        'b = TagBlock([Tag("New", Icon("star"), "sm"), Tag("a, b (c)", Icon("circle-check"))])'
    );

    expect(
        withIcons('c = IconButton("go", "arrow-right", {x: ["a", "b"]})\nd = ChipItem("v", "Label",  "bell" )')
    ).toBe('c = IconButton("go", Icon("arrow-right"), {x: ["a", "b"]})\nd = ChipItem("v", "Label",  Icon("bell") )');
});

test("everything else stays as it is", () => {
    for (const code of [
        'a = IconText(Icon("star", "shapes"), "soft")',
        'a = IconText(star, "soft")\nstar = Icon("star")',
        'a = Tag("New", null, "sm")',
        'a = Tag("Only text")',
        'a = Text("text", "Write IconText(\\"star\\", 1)")',
        'a = IconText(on ? "x" : "y", "soft")',
        'a = IconText("two words", "soft")',
        'a = IconText("spark',
        'a = Card([Text("text", "star")])',
        'a = Tag(f("x", "y"), z)'
    ]) {
        expect(withIcons(code)).toBe(code);
    }
});
