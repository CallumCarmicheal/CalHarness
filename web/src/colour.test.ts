import { expect, test } from "vitest";
import { readHex, toHex, toHsv } from "./colour";

test("colours survive the way to the wheel and back", () => {
    for (const hex of [
        "#000000",
        "#ffffff",
        "#ff0000",
        "#00ff00",
        "#0000ff",
        "#2fa084",
        "#d97757",
        "#808080",
        "#123456",
        "#fe01fd"
    ]) {
        expect(toHex(toHsv(hex))).toBe(hex);
    }

    expect(toHsv("#00ff00")).toEqual([120, 1, 1]);
});

test("typed colours", () => {
    expect([" #AbC ", "2FA084", "red", "#12", "#1234567"].map(readHex)).toEqual([
        "#aabbcc",
        "#2fa084",
        null,
        null,
        null
    ]);
});
