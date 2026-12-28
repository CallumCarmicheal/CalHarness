import { expect, test } from "vitest";
import { greeting, greetingsAt } from "./greeting";

test("the greeting goes by the time of day", () => {
    for (let hour = 0; hour < 24; hour++) {
        expect(greetingsAt(hour).length).toBeGreaterThan(1);
    }

    const at = (hour: number, pick: number) => greeting(new Date(2026, 11, 26, hour), pick);

    expect([at(3, 0), at(9, 0), at(14, 0), at(19, 0), at(23, 0), at(3, 0.999)]).toEqual([
        "Still up?",
        "Good morning",
        "Good afternoon",
        "Good evening",
        "Late one tonight?",
        "The night is young"
    ]);
});
