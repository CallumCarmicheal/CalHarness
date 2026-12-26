import { expect, test } from "vitest";
import { readAppearance } from "./appearance";
import { chartColours, colours, contrast, LEVELS, THEMES, type ThemeId } from "./themes";

test("every theme is readable, whatever the accent", () => {
  for (const id of Object.keys(THEMES) as ThemeId[]) for (const dark of [true, false]) for (const level of Object.keys(LEVELS) as (keyof typeof LEVELS)[]) for (const accent of ["", "#ffff00", "#000080"]) {
    const c = colours(id, dark, level, accent);
    for (const [name, value] of Object.entries(c)) expect(value, `${id} ${name}`).toMatch(/^#[0-9a-f]{6}$/);
    for (const on of [c.bg, c.side, c.raised, c.hover, c.bubble]) {
      expect(contrast(c.text, on), `${id} ${dark} text`).toBeGreaterThan(6);
      expect(contrast(c.muted, on), `${id} ${dark} muted`).toBeGreaterThan(4);
      expect(contrast(c.accent, on), `${id} ${dark} accent`).toBeGreaterThan(4);
    }
    expect(contrast(c["on-accent"], c.accent)).toBeGreaterThan(4);
    for (const k of ["k", "s", "n", "f", "t", "c"] as const) expect(contrast(c[k], c.side), `${id} ${dark} ${k}`).toBeGreaterThanOrEqual(4.4);
  }
});
test("charts have at least four different colours", () => {
  for (const id of Object.keys(THEMES) as ThemeId[]) for (const dark of [true, false]) expect(chartColours(id, dark).length, id).toBeGreaterThanOrEqual(4);
});
test("settings from the last version still work", () => {
  expect(readAppearance({ palette: "midnight", accent: "#2fa084", size: 99 })).toMatchObject({ theme: "tokyo", accent: "", size: 22 });
  expect(readAppearance({ theme: "nope", accent: "red;}" })).toMatchObject({ theme: "ember", accent: "" });
});
