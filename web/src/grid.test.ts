import { expect, test } from "vitest";
import { cellsOf, columnsOf } from "./grid";

test("columns", () => {
    expect([
        columnsOf(undefined, 2),
        columnsOf(undefined, 4),
        columnsOf(3, 9),
        columnsOf([2, 1], 2),
        columnsOf("x", 5),
        columnsOf(99, 9).length,
        columnsOf([], 1)
    ]).toEqual([[1, 1], [1, 1], [1, 1, 1], [2, 1], [1, 1, 1], 6, [1]]);
});

test("a row of headings above a row of blocks becomes cells", () => {
    const block = (typeName: string) => ({ typeName });
    const [h1, h2, c1, c2] = [block("TextContent"), block("CardHeader"), block("CodeBlock"), block("BarChart")];

    expect(
        cellsOf(
            [
                [h1, h2],
                [c1, c2]
            ],
            2
        )
    ).toEqual([
        [h1, c1],
        [h2, c2]
    ]);

    const right = [
        [h1, c1],
        [h2, c2]
    ];

    expect(cellsOf(right, 2)).toBe(right);

    const texts = [
        [h1, h1],
        [h1, h1]
    ];

    expect(cellsOf(texts, 2)).toBe(texts);
    expect(cellsOf([[h1, h2], [c1]], 2)).toEqual([[h1, h2], [c1]]);
});
