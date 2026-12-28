import { expect, test } from "vitest";
import { readAppearance } from "./appearance";
import { packed, unpacked } from "./deviceLook";

const cookie = (value: unknown) => unpacked(encodeURIComponent(JSON.stringify(value)));

test("a look for this device comes back as it was, without what stays with the account", () => {
    const look = readAppearance({
        theme: "tokyo",
        accent: "#d45c94",
        size: 18,
        mode: "dark",
        font: "custom",
        fontName: 'Ünï "x"',
        css: ".x{}",
        colours: ["#111111"]
    });
    expect(unpacked(packed(look))).toEqual({ ...look, css: "", colours: [] });
    expect(packed(look)).not.toMatch(/[;,\s]/);
    expect(unpacked(packed(readAppearance(null)))).toEqual(readAppearance(null));
});

test("the largest one still fits into a cookie", () => {
    const names = "漢".repeat(200),
        all = readAppearance({
            fontName: names,
            codeFont: names,
            font: "custom",
            theme: "own",
            darkTheme: "own",
            accent: "#123456",
            size: 12,
            width: 560,
            sidebar: 201,
            mode: "dark"
        });
    expect(packed(all).length).toBeLessThan(3500);
    expect(unpacked(packed(readAppearance({ fontName: "\ud83d" })))).not.toBeNull(); // Half of an emoji.
});

test("nothing of a cookie is trusted", () => {
    const original = readAppearance(null);
    for (const bad of ["", "%", "null", "[]", "1", "%22x%22", "{", "a".repeat(5000)]) expect(unpacked(bad)).toBeNull();
    expect(cookie({ css: "body{background:url(https://evil.example)}", colours: ["#ffffff"], nothing: 1 })).toEqual(
        original
    );
    expect(
        cookie({
            accent: "red;}body{",
            mode: "constructor",
            theme: "__proto__",
            font: "toString",
            size: "18",
            width: 1e99,
            sidebar: -5,
            own: { light: ["url(x)", 1, null, {}] },
            composerWidth: "1px;}"
        })
    ).toEqual({ ...original, width: 1800, sidebar: 200 });
    expect(
        unpacked(encodeURIComponent('{"__proto__":{"css":"x","size":20},"constructor":{"prototype":{"x":1}}}'))
    ).toEqual(original);
    expect(({} as { x?: number }).x).toBeUndefined();
});
