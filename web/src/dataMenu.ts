/** What a right-click on a chart or a table can do. */
import { copyPicture, copyText } from "./clipboard";
import type { MenuItem } from "./ContextMenu";

export interface Grid {
    columns: string[];
    rows: string[][];
}

export type Ask = (text: string) => void;

const copy = (text: string) => void copyText(text).catch(() => {});
const oneLine = (cell: string) => cell.replace(/[\t\r\n]+/g, " ");

export const toTsv = (g: Grid) => [g.columns, ...g.rows].map((r) => r.map(oneLine).join("\t")).join("\n");

export const toCsv = (g: Grid) =>
    [g.columns, ...g.rows]
        .map((r) => r.map((c) => (/[",\r\n]/.test(c) ? `"${c.replaceAll('"', '""')}"` : c)).join(","))
        .join("\r\n");

const short = (text: string) => (text.length > 28 ? `${text.slice(0, 27)}…` : text);

export function save(blob: Blob, name: string) {
    const link = document.createElement("a");

    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

const wholeGrid = (grid: Grid): MenuItem[] => [
    { label: "Copy all data, for a spreadsheet", icon: "copy", onSelect: () => copy(toTsv(grid)) },
    // The mark at the start tells Excel that this is UTF-8.
    {
        label: "Save data as CSV",
        icon: "save",
        onSelect: () => save(new Blob(["\uFEFF", toCsv(grid)], { type: "text/csv" }), "data.csv")
    }
];

// --- tables ---

export function tableMenu(target: Element, ask: Ask, whole?: Grid): MenuItem[] {
    // An editable table holds its text in fields.
    const text = (e: Element) =>
        (e as HTMLElement).innerText.trim() ||
        e.querySelector<HTMLInputElement>("input, textarea, select")?.value ||
        "";

    const table = target.closest("table")!;
    const [head, ...body] = [...table.rows].map((r) => [...r.cells].map(text));
    const grid = whole ?? { columns: head ?? [], rows: body };
    const cell = target.closest<HTMLTableCellElement>("td, th");
    const items: MenuItem[] = [];

    if (cell) {
        const name = grid.columns[cell.cellIndex] ?? "";
        const row = [...cell.parentElement!.children].map(text);

        if (cell.tagName === "TD") {
            items.push(
                { label: `Copy “${short(text(cell))}”`, icon: "copy", onSelect: () => copy(text(cell)) },
                { label: "Copy row", icon: "copy", onSelect: () => copy(row.map(oneLine).join("\t")) }
            );
        }

        items.push({
            label: name ? `Copy column “${short(name)}”` : "Copy column",
            icon: "copy",
            onSelect: () => copy(grid.rows.map((r) => r[cell.cellIndex] ?? "").join("\n"))
        });

        if (cell.tagName === "TD") {
            items.push("line", {
                label: `Ask about “${short(row[0] || text(cell))}”`,
                icon: "chats",
                onSelect: () => ask(`About “${row[0] || text(cell)}” in the table: `)
            });
        }

        items.push("line");
    }

    return [...items, ...wholeGrid(grid)];
}

// --- charts ---

interface Series {
    name: string;
    values: (string | number)[];
}

export interface ChartData {
    /** The names along the axis, or of the slices. */
    labels: string[];
    series: Series[];
    /** One value per label, each with its own colour. */
    slices: boolean;
}

const list = (value: unknown): any[] => (Array.isArray(value) ? value : value == null ? [] : [value]);

/** Reads what the model wrote into the chart. Parts that are still being written are left out. */
export function chartData(props: Record<string, any>): ChartData {
    if (props.datasets) {
        return {
            labels: [],
            slices: false,
            series: list(props.datasets)
                .filter((d) => d?.props)
                .map((d) => ({
                    name: String(d.props.name ?? ""),
                    values: list(d.props.points)
                        .filter((p) => p?.props)
                        .map((p) => `${p.props.x}; ${p.props.y}`)
                }))
        };
    }

    const labels = list(props.labels).map(String);

    if (props.values) {
        return { labels, slices: true, series: [{ name: "Value", values: list(props.values) }] };
    }

    return {
        labels,
        slices: false,
        series: list(props.series)
            .filter((s) => s?.props)
            .map((s) => ({ name: String(s.props.category ?? ""), values: list(s.props.values) }))
    };
}

export function chartGrid({ labels, series }: ChartData): Grid {
    const length = Math.max(labels.length, ...series.map((s) => s.values.length));

    return {
        columns: [labels.length ? "" : "Point", ...series.map((s) => s.name)],
        rows: Array.from({ length }, (_, i) => [
            labels[i] ?? String(i + 1),
            ...series.map((s) => String(s.values[i] ?? ""))
        ])
    };
}

const HEX = /^#[0-9a-f]{3,8}$/i;

const middle = (e: Element) => {
    const b = e.getBoundingClientRect();

    return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
};

/** Every mark is drawn in its series' colour, in the order of the data, so the colour tells which series it is. */
function colourAt(box: Element, x: number, y: number): { colour: string; order: string[] } | null {
    const marks = [...box.querySelectorAll<SVGGeometryElement>("svg :is(path, rect, circle)")].filter(
        (m) => !/active-dot/.test(m.getAttribute("class") ?? "")
    );

    const colour = (m: Element) =>
        [m.getAttribute("fill"), m.getAttribute("stroke")].find((c) => c && HEX.test(c)) ?? null;

    const order = [...new Set(marks.map(colour).filter((c) => c !== null))];
    let best: { colour: string; far: number } | null = null;

    for (const mark of marks) {
        const own = colour(mark);
        const matrix = mark.getScreenCTM();

        if (!own || !matrix) {
            continue;
        }

        const point = new DOMPoint(x, y).matrixTransform(matrix.inverse());
        let far = Infinity;

        if (HEX.test(mark.getAttribute("fill") ?? "") && mark.isPointInFill(point)) {
            far = 0;
        } else if (mark.tagName === "circle") {
            const m = middle(mark);

            far = Math.hypot(m.x - x, m.y - y);
        } else if (HEX.test(mark.getAttribute("stroke") ?? "")) {
            const length = mark.getTotalLength();

            for (let i = 0; i <= 200; i++) {
                const p = mark.getPointAtLength((length * i) / 200);

                far = Math.min(far, Math.hypot(p.x - point.x, p.y - point.y));
            }
        }

        if (far < 18 && (!best || far <= best.far)) {
            best = { colour: own, far };
        }
    }

    return best && { colour: best.colour, order };
}

interface Spot {
    x: number;
    y: number;
}

const inside = (mark: SVGGeometryElement, p: Spot) =>
    mark.isPointInFill(new DOMPoint(p.x, p.y).matrixTransform(mark.getScreenCTM()!.inverse()));

/** How far a point on the screen is from the line of a mark. */
function farFrom(mark: SVGGeometryElement, { x, y }: Spot): number {
    const matrix = mark.getScreenCTM()!;
    const length = mark.getTotalLength();

    let far = Infinity;

    for (let i = 0; i <= 200; i++) {
        const p = mark.getPointAtLength((length * i) / 200).matrixTransform(matrix);

        far = Math.min(far, Math.hypot(p.x - x, p.y - y));
    }

    return far;
}

const nearest = (far: number[], limit = Infinity) => {
    const least = Math.min(...far);

    return least < limit ? far.indexOf(least) : -1;
};

/** Which slice of a pie, ring or stacked bar. Colours repeat when there are many, so the place among the marks tells. */
function sliceAt(box: Element, target: Element, at: Spot, data: ChartData): number {
    const segment =
        target.closest<HTMLElement>("[class*=segmented-bar-segment][data-index]") ??
        [...box.querySelectorAll<HTMLElement>("[class*=segmented-bar-segment][data-index]")].find((e) => {
            const b = e.getBoundingClientRect();

            return at.x >= b.left && at.x <= b.right && at.y >= b.top - 6 && at.y <= b.bottom + 6;
        });

    if (segment) {
        return Number(segment.dataset.index);
    }

    // A pie has an unseen area for the pointer over each slice.
    const areas = [...box.querySelectorAll<SVGPathElement>("svg path[fill=transparent]")];
    const marks = areas.length ? areas : [...box.querySelectorAll<SVGPathElement>("[class*=radial-chart] svg path")];
    // The library draws them from the largest to the smallest, and leaves out what was turned off in the legend.
    const value = (i: number) => Number(data.series[0]?.values[i]) || 0;
    let drawn = data.labels.map((_, i) => i).sort((a, b) => value(b) - value(a));

    if (marks.length !== drawn.length) {
        const off = [...box.querySelectorAll<HTMLElement>("[class*=legend-item], [class*=legend__item]")]
            .filter((e) => e.style.opacity && Number(e.style.opacity) < 1)
            .map((e) => e.innerText.split("\n")[0].trim());

        drawn = drawn.filter((i) => !off.includes(data.labels[i]));

        if (marks.length !== drawn.length) {
            return -1;
        }
    }

    let hit = marks.findIndex((m) => inside(m, at));

    if (hit < 0 && !areas.length) {
        hit = nearest(
            marks.map((m) => farFrom(m, at)),
            14
        );
    }

    return drawn[hit] ?? -1;
}

/** A corner of one of the shapes, else the shape itself with the nearest direction. */
function radarAt(box: Element, at: Spot, data: ChartData): { series: number; label: number } {
    const shapes = [...box.querySelectorAll<SVGPolygonElement>("polygon[class*=polygon-stroke]")];
    const spokes = [...box.querySelectorAll<SVGLineElement>("line[class*=grid-spoke]")];
    const matrix = shapes[0]?.getScreenCTM();

    if (!matrix) {
        return { series: -1, label: -1 };
    }

    const p = new DOMPoint(at.x, at.y).matrixTransform(matrix.inverse());

    const turn = (x: number, y: number) => {
        const a = Math.abs(Math.atan2(y, x) - Math.atan2(p.y, p.x));

        return Math.min(a, 2 * Math.PI - a);
    };

    const known = shapes.length === data.series.length;
    const corners = shapes.map((s) => [...s.points].map((c) => Math.hypot(c.x - p.x, c.y - p.y)));

    const [series, far] = corners.reduce<[number, number]>(
        (best, c, i) => (Math.min(...c) < best[1] ? [i, Math.min(...c)] : best),
        [-1, 14]
    );

    if (known && series >= 0 && corners[series].length === data.labels.length) {
        return { series, label: corners[series].indexOf(far) };
    }

    const label =
        spokes.length === data.labels.length
            ? nearest(spokes.map((s) => turn(s.x2.baseVal.value, s.y2.baseVal.value)))
            : -1;

    if (!known) {
        return { series: -1, label };
    }

    const lines = shapes.map((s) => farFrom(s, at));
    const line = nearest(lines, 12);

    // Inside several shapes, the one with the nearest outline is meant.
    return {
        series:
            line >= 0
                ? line
                : nearest(
                      shapes.map((s, i) => (inside(s, at) ? lines[i] : Infinity)),
                      1e6
                  ),
        label
    };
}

/** The line, or the filled area below one, by its place among them. */
function lineAt(box: Element, at: Spot, count: number): number {
    const lines = [...box.querySelectorAll<SVGPathElement>("path[class*=area-line], path[class*=line-chart-line]")];

    if (lines.length !== count) {
        return -1;
    }

    const areas = [...box.querySelectorAll<SVGPathElement>("path[class*=area-path]")];
    const far = lines.map((l) => farFrom(l, at));
    const line = nearest(far, 18);

    return line >= 0 || areas.length !== count
        ? line
        : nearest(
              areas.map((a, i) => (inside(a, at) ? far[i] : Infinity)),
              1e6
          );
}

/** Which series and which label are under the pointer. Either can be unknown. */
export function chartHit(
    box: Element,
    target: Element,
    x: number,
    y: number,
    data: ChartData
): { series: number; label: number } {
    const names = data.slices ? data.labels : data.series.map((s) => s.name);
    const legend = target.closest("[class*=legend-item], [class*=legend__item]");

    // The longest name that fits, so "Chairs" is not taken for "Chair".
    let mark = legend
        ? names.reduce(
              (best, n, i) =>
                  n && legend.textContent!.startsWith(n) && n.length > (names[best]?.length ?? 0) ? i : best,
              -1
          )
        : -1;

    if (data.slices) {
        return { series: 0, label: legend ? mark : sliceAt(box, target, { x, y }, data) };
    }

    if (!legend && box.querySelector("[class*=radar-chart]")) {
        return radarAt(box, { x, y }, data);
    }

    if (!legend) {
        mark = lineAt(box, { x, y }, names.length);
    }

    if (mark < 0 && !legend) {
        const hit = colourAt(box, x, y);

        // Without the full set of colours the order says nothing.
        if (hit && hit.order.length === names.length) {
            mark = hit.order.indexOf(hit.colour);
        }
    }

    const series = mark < 0 && names.length === 1 ? 0 : mark;

    if (legend || !data.labels.length || !target.closest("svg")) {
        return { series, label: -1 };
    }

    const rows = [...box.querySelectorAll("[class*=chart-row]")];
    const ticks = rows.length ? rows : [...box.querySelectorAll("text[class*=x-tick], text[class*=axis-label]")];

    if (ticks.length !== data.labels.length) {
        return { series, label: -1 };
    } // Some are left out when there are many.

    const far = ticks.map((t) => {
        const m = middle(t);

        return rows.length ? Math.abs(m.y - y) : Math.abs(m.x - x);
    });

    return { series, label: far.indexOf(Math.min(...far)) };
}

/** Draws what is on screen, since the legend is not part of the chart's drawing. */
async function picture(box: HTMLElement): Promise<Blob> {
    const frame = box.getBoundingClientRect();

    const canvas = Object.assign(document.createElement("canvas"), {
        width: frame.width * 2,
        height: frame.height * 2
    });

    const c = canvas.getContext("2d")!;

    c.scale(2, 2);
    c.fillStyle = getComputedStyle(document.querySelector("main")!).backgroundColor;
    c.fillRect(0, 0, frame.width, frame.height);

    for (const svg of box.querySelectorAll("svg")) {
        const at = svg.getBoundingClientRect();

        if (!at.width || !at.height) {
            continue;
        }

        const drawn = svg.cloneNode(true) as SVGSVGElement;

        const [from, to] = [
            [svg, ...svg.querySelectorAll("*")],
            [drawn, ...drawn.querySelectorAll("*")]
        ];

        from.forEach((e, i) => {
            const style = getComputedStyle(e);

            const kept = [
                "fill",
                "stroke",
                "stroke-width",
                "stroke-dasharray",
                "opacity",
                "fill-opacity",
                "stroke-opacity",
                "font-family",
                "font-size",
                "font-weight",
                "text-anchor",
                "dominant-baseline",
                "transform",
                "display",
                "visibility"
            ];

            to[i].setAttribute("style", kept.map((k) => `${k}:${style.getPropertyValue(k)}`).join(";"));
        });

        for (const [k, v] of Object.entries({
            xmlns: "http://www.w3.org/2000/svg",
            width: at.width,
            height: at.height
        })) {
            drawn.setAttribute(k, String(v));
        }

        const image = new Image();

        image.src = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(new XMLSerializer().serializeToString(drawn))}`;
        await image.decode();
        c.drawImage(image, at.x - frame.x, at.y - frame.y, at.width, at.height);
    }

    for (const e of box.querySelectorAll<HTMLElement>("div, span")) {
        const [at, style] = [e.getBoundingClientRect(), getComputedStyle(e)];

        if (!e.children.length && !e.textContent && at.width < 24 && style.backgroundColor !== "rgba(0, 0, 0, 0)") {
            c.fillStyle = style.backgroundColor;
            c.fillRect(at.x - frame.x, at.y - frame.y, at.width, at.height);
        } else if (!e.children.length && e.textContent) {
            c.fillStyle = style.color;
            c.font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
            c.textBaseline = "middle";
            c.fillText(e.textContent, at.x - frame.x, at.y - frame.y + at.height / 2);
        }
    }

    return new Promise((done, fail) =>
        canvas.toBlob((b) => (b ? done(b) : fail(new Error("The picture could not be made."))), "image/png")
    );
}

export function chartMenu(
    box: HTMLElement,
    target: Element,
    x: number,
    y: number,
    data: ChartData,
    ask: Ask
): MenuItem[] {
    const hit = chartHit(box, target, x, y, data);
    const series = data.series[hit.series];
    const label = data.labels[hit.label];
    const value = label === undefined ? undefined : series?.values[hit.label];
    const items: MenuItem[] = [];
    const what = [data.slices ? "" : series?.name, label].filter(Boolean).join(", ");

    if (value !== undefined) {
        items.push(
            { heading: `${what}: ${value}` },
            { label: "Copy this value", icon: "copy", onSelect: () => copy(String(value)) }
        );
    } else if (what) {
        items.push({ heading: what });
    }

    if (series && !data.slices) {
        items.push({
            label: `Copy series “${short(series.name)}”`,
            icon: "copy",
            onSelect: () => copy(toTsv(chartGrid({ ...data, series: [series] })))
        });
    }

    if (label !== undefined && data.series.length > 1) {
        items.push({
            label: `Copy everything for “${short(label)}”`,
            icon: "copy",
            onSelect: () => copy(data.series.map((s) => `${s.name}\t${s.values[hit.label] ?? ""}`).join("\n"))
        });
    }

    if (items.length) {
        items.push("line");
    }

    items.push({
        label: what ? `Ask about ${short(what)}` : "Ask about this chart",
        icon: "chats",
        onSelect: () =>
            ask(what ? `About ${what}${value === undefined ? "" : ` (${value})`} in the chart: ` : "About the chart: ")
    });

    items.push(
        "line",
        ...wholeGrid(chartGrid(data)),
        "line",
        { label: "Copy as picture", icon: "copy", onSelect: () => void copyPicture(picture(box)).catch(() => {}) },
        {
            label: "Save as picture",
            icon: "save",
            onSelect: () =>
                void picture(box).then(
                    (b) => save(b, "chart.png"),
                    () => {}
                )
        }
    );

    return items;
}

// --- everything else in a visual reply ---

/** One thing of several, or a part that stands by itself. */
const PART =
    /^openui-(?!card-card$)(?:[\w-]+-(?:item|card)|entity-list__row|tag|callout|header|text-callout|inline-header|chip|button|icon-text)$/;

/** For whatever a visual reply shows that is no chart or table. `rest` is what can be done with all of it. */
export function partMenu(root: HTMLElement, target: Element, ask: Ask, rest: MenuItem[]): MenuItem[] {
    const text = (e: Element) => (e.closest("pre")?.textContent ?? (e as HTMLElement).innerText ?? "").trim();
    const within = (e: Element | null): e is Element => !!e && e !== root && root.contains(e);
    let piece: Element | null = target;

    while (within(piece) && !text(piece)) {
        piece = piece.parentElement;
    }

    let whole: Element | null = piece;

    while (within(whole) && !(whole.matches("li, pre") || [...whole.classList].some((c) => PART.test(c)))) {
        whole = whole.parentElement;
    }

    const said = within(piece) ? text(piece) : "";
    const all = within(whole) ? text(whole) : "";

    const line = (t: string) => t.replace(/\s+/g, " ");
    const items: MenuItem[] = [];
    // The empty room between parts holds much, so that is not one thing.
    const one = said && (said.length <= 400 || said === all) ? said : "";

    if (one) {
        items.push({ label: `Copy “${short(line(one))}”`, icon: "copy", onSelect: () => copy(one) });
    }

    if (all && all !== one) {
        items.push({ label: "Copy this item", icon: "copy", onSelect: () => copy(all) });
    }

    // "Width 4 m" says more than "4 m".
    const about = all && all.length <= 200 ? all : one || all;

    if (about) {
        items.push(
            "line",
            {
                label: `Ask about “${short(line(about))}”`,
                icon: "chats",
                onSelect: () => ask(`About “${line(about).slice(0, 200)}”: `)
            },
            "line"
        );
    }

    return [
        ...items,
        { label: "Copy all as text", icon: "copy", onSelect: () => copy(root.innerText.trim()) },
        ...rest
    ];
}
