import { expect, test } from "vitest";
import { money, ownCurrency, setSystemCurrency, usedIn } from "./money";

test("days are added up, and small amounts stay readable", () => {
    const day = (wh: number) => ({ wh, requests: 1, tokens: 10 });
    const energy = { "2026-11-30": day(1), "2026-12-20": day(10), "2026-12-26": day(100) };
    const now = new Date(2026, 11, 26, 3);

    expect([1, 7, 30, Infinity].map((days) => usedIn(energy, days, now).wh)).toEqual([100, 110, 111, 111]);

    expect([0, 0.00042, 0.0123, 2.5].map((v) => money(v, "GBP", "en-GB"))).toEqual([
        "£0.00",
        "£0.00042",
        "£0.0123",
        "£2.50"
    ]);

    expect(["en-GB", "de", "en", "sv-SE"].map(ownCurrency)).toEqual(["GBP", "EUR", "USD", "SEK"]);
    setSystemCurrency("GBP"); // What the system says counts more than the browser's language.
    expect(ownCurrency()).toBe("GBP");
});
