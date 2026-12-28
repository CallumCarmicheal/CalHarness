import { expect, test } from "vitest";
import { readAppearance, themeValues } from "./appearance";
import { rainbow, RAINBOWS, roundOf } from "./rainbow";
import { chartColours, colours, contrast, LEVELS, THEMES, type ThemeId } from "./themes";

test("every theme is readable, whatever the accent", () => {
    for (const id of Object.keys(THEMES) as ThemeId[]) {
        for (const dark of [true, false]) {
            for (const level of Object.keys(LEVELS) as (keyof typeof LEVELS)[]) {
                for (const accent of ["", "#ffff00", "#000080"]) {
                    const c = colours(id, dark, level, accent);

                    for (const [name, value] of Object.entries(c)) {
                        expect(value, `${id} ${name}`).toMatch(/^#[0-9a-f]{6}$/);
                    }

                    for (const on of [c.bg, c.side, c.raised, c.hover, c.bubble]) {
                        expect(contrast(c.text, on), `${id} ${dark} text`).toBeGreaterThan(6);
                        expect(contrast(c.muted, on), `${id} ${dark} muted`).toBeGreaterThan(4);
                        expect(contrast(c.accent, on), `${id} ${dark} accent`).toBeGreaterThan(4);
                    }

                    expect(contrast(c["on-accent"], c.accent)).toBeGreaterThan(4);

                    for (const k of ["k", "s", "n", "f", "t", "c"] as const) {
                        expect(contrast(c[k], c.side), `${id} ${dark} ${k}`).toBeGreaterThanOrEqual(4.4);
                    }
                }
            }
        }
    }
});

test("charts have at least four different colours", () => {
    for (const id of Object.keys(THEMES) as ThemeId[]) {
        for (const dark of [true, false]) {
            expect(chartColours(id, dark).length, id).toBeGreaterThanOrEqual(4);
        }
    }
});

test("settings from the last version still work", () => {
    expect(readAppearance({ palette: "midnight", accent: "#2fa084", size: 99 })).toMatchObject({
        theme: "tokyo",
        accent: "",
        size: 22
    });

    expect(readAppearance({ theme: "nope", accent: "red;}" })).toMatchObject({ theme: "ember", accent: "" });
});

test("a theme of one's own is readable too, also with odd colours", () => {
    const own = readAppearance({
        theme: "own",
        own: {
            light: ["#ffffff", "#eeeeee", "#fafafa", "#ffff00"],
            dark: ["#101010", "javascript", "#111111", "#000080"]
        }
    }).own;

    expect(own.dark[1]).toBe("#0b0a09"); // What is no colour is the original one.

    for (const dark of [true, false]) {
        const c = colours("own", dark, "normal", "", "own", own);

        for (const on of [c.bg, c.side]) {
            expect(contrast(c.text, on)).toBeGreaterThan(6);
            expect(contrast(c.accent, on)).toBeGreaterThan(4);
        }
    }
});

test("light and dark can have themes of their own", () => {
    const values = themeValues(readAppearance({ theme: "github", darkTheme: "dracula" }));

    expect(values["--bg"]).toBe("light-dark(#ffffff, #282a36)");
    expect(readAppearance({ darkTheme: "nope" }).darkTheme).toBe("ember");
});

test("the rainbow is readable all the way round, and does not jump", () => {
    const sides = (values: Record<string, string>, name: string) => values[`--${name}`].match(/#[0-9a-f]{6}/g)!;

    for (const theme of ["ember", "github", "black", "solarized"]) {
        for (const kind of Object.keys(RAINBOWS)) {
            const look = readAppearance({ theme, rainbow: kind });
            const at = rainbow(look);
            const bg = themeValues(look);

            for (let d = 0; d < 360; d += 5) {
                const now = at(d);
                const next = at(d + 1);

                for (const side of [0, 1]) {
                    const accent = sides(now, "accent")[side];
                    const on = sides(bg, "bg")[side];

                    expect(contrast(accent, on), `${theme} ${kind} ${d}`).toBeGreaterThan(4);
                    expect(contrast(sides(now, "on-accent")[side], accent), `${theme} ${kind} ${d}`).toBeGreaterThan(4);
                    expect(contrast(sides(now, "text")[side], sides(now, "bubble")[side])).toBeGreaterThan(6);
                    expect(contrast(accent, sides(next, "accent")[side])).toBeLessThan(1.15);
                }
            }
        }
    }

    expect([roundOf(0), Math.round(roundOf(100))]).toEqual([120, 4]);

    expect(readAppearance({ rainbow: "nope", rainbowSpeed: 900 })).toMatchObject({
        rainbow: "classic",
        rainbowSpeed: 100
    });

    expect(readAppearance(null).rainbow).toBe("");
});
