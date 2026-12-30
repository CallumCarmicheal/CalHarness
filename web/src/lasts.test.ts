import { expect, test } from "vitest";
import { lasts, timeTaken } from "./lasts";

test("how long something lasts", () => {
    expect(lasts(8.4)).toBe("8 s");
    expect(lasts(1205.4)).toBe("20 min 5 s");
    expect(lasts(7260)).toBe("2 h 1 min");
    expect(timeTaken(42.5)).toBe("42.5 seconds");
    expect(timeTaken(1205.4)).toBe("1205.4 seconds (20 min 5 s)");
});
