import { createElement, type ReactNode } from "react";
import { defineComponent, type ComponentRenderProps } from "@openuidev/react-lang";
import { z } from "zod/v4";

/** Cells side by side. A plain .ts file, because scripts/build-prompts.mjs reads it as well. */
export const Grid = defineComponent({
    name: "Grid",
    // What a cell may hold is not limited, so that grids can go inside grids, tabs and cards.
    props: z.object({
        cells: z.array(z.array(z.any())),
        columns: z.union([z.number(), z.array(z.number())]).optional()
    }),
    description: "Cells side by side, filled row by row. Each cell is a list of any blocks, also another Grid.",
    component: GridView
});

const MOST = 6;

/** The model gives a number of columns, or how wide each one is compared to the others. */
export function columnsOf(columns: unknown, cells: number): number[] {
    const given = Array.isArray(columns) ? columns.filter((n) => typeof n === "number" && n > 0).slice(0, MOST) : [];

    if (given.length) {
        return given;
    }

    const wanted =
        typeof columns === "number" && columns >= 1 ? Math.floor(columns) : cells === 4 ? 2 : Math.min(cells, 3);

    return Array(Math.max(1, Math.min(wanted, MOST))).fill(1);
}

const HEADINGS = ["TextContent", "CardHeader", "InlineHeader"];
const isHeading = (block: any) => HEADINGS.includes(block?.typeName);

/** Models sometimes write a row of headings and then a row of blocks. A cell with nothing but headings makes no sense, so that is turned round. */
export function cellsOf(cells: unknown[], columns: number): unknown[] {
    const [first, ...rest] = cells as unknown[][];

    const rows =
        columns > 1 &&
        rest.length > 0 &&
        cells.every((row) => Array.isArray(row) && row.length === columns) &&
        first.every(isHeading) &&
        !rest.some((row) => row.some(isHeading));

    return rows ? first.map((_, i) => (cells as unknown[][]).map((row) => row[i])) : cells;
}

function GridView({ props, renderNode }: ComponentRenderProps<any>): ReactNode {
    const given: unknown[] = Array.isArray(props.cells) ? props.cells.filter((c: unknown) => c != null) : [];

    if (!given.length) {
        return null;
    }

    const columns = columnsOf(props.columns, given.length);
    const cells = cellsOf(given, columns.length);

    return createElement(
        "div",
        { className: "ui-grid", "data-columns": columns.length },
        createElement(
            "div",
            { style: { gridTemplateColumns: columns.map((n) => `minmax(0, ${n}fr)`).join(" ") } },
            cells.map((cell, i) => createElement("div", { key: i, className: "ui-cell" }, renderNode(cell)))
        )
    );
}
