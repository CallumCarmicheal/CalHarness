import { expect, test } from "vitest";
import { sizeFields, sizeIn } from "./sizes";

test("a size in one text", () => {
    expect(["960x1680", " 960 × 1680 ", "960X1680px", "960 px * 1680 px"].map(sizeIn)).toEqual(
        Array(4).fill([960, 1680])
    );

    expect(["960", "16:9", "960x", "1,5x2", "a 960x1680 b"].map(sizeIn)).toEqual(Array(5).fill(null));
});

test("the fields of a size", () => {
    const all = ["width", "height", "hires_width", "hires_height", "lonely_width", "steps"].map((key) => ({
        key,
        type: "number"
    }));

    const keys = (key: string) => sizeFields(key, all)?.map((f) => f.key) ?? null;

    expect([keys("height"), keys("hires_width"), keys("lonely_width"), keys("steps")]).toEqual([
        ["width", "height"],
        ["hires_width", "hires_height"],
        null,
        null
    ]);
});
