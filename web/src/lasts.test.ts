import { expect, test } from "vitest";
import { lasts, roughly, timeTaken } from "./lasts";

test("how long something lasts", () => {
    expect(lasts(8.4)).toBe("8 s");
    expect(lasts(1205.4)).toBe("20 min 5 s");
    expect(lasts(7260)).toBe("2 h 1 min");
    expect(timeTaken(42.5)).toBe("42.5 seconds");
    expect(timeTaken(1205.4)).toBe("1205.4 seconds (20 min 5 s)");
});

test("about how long, in words", () => {
    expect([-5, 20, 60, 1500, 3600, 3660, 7500].map(roughly)).toEqual([
        "less than a minute",
        "less than a minute",
        "about 1 minute",
        "about 25 minutes",
        "about 1 hour",
        "about 1 hour 1 minute",
        "about 2 hours 5 minutes"
    ]);
});
