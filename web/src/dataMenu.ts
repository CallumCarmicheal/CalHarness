/** What a right-click on a chart or a table can do. */
import type { MenuItem } from "./ContextMenu";

export type Grid = { columns: string[]; rows: string[][] };
export type Ask = (text: string) => void;

const copy = (text: string) => void navigator.clipboard.writeText(text).catch(() => {});
const oneLine = (cell: string) => cell.replace(/[\t\r\n]+/g, " ");
export const toTsv = (g: Grid) => [g.columns, ...g.rows].map((r) => r.map(oneLine).join("\t")).join("\n");
export const toCsv = (g: Grid) => [g.columns, ...g.rows].map((r) => r.map((c) => (/[",\r\n]/.test(c) ? `"${c.replaceAll('"', '""')}"` : c)).join(",")).join("\r\n");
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
  { label: "Save data as CSV", icon: "save", onSelect: () => save(new Blob(["\uFEFF", toCsv(grid)], { type: "text/csv" }), "data.csv") },
];

// --- tables ---

export function tableMenu(target: Element, ask: Ask, whole?: Grid): MenuItem[] {
  const text = (e: Element) => (e as HTMLElement).innerText.trim();
  const table = target.closest("table")!;
  const [head, ...body] = [...table.rows].map((r) => [...r.cells].map(text));
  const grid = whole ?? { columns: head ?? [], rows: body };
  const cell = target.closest<HTMLTableCellElement>("td, th");
  const items: MenuItem[] = [];
  if (cell) {
    const name = grid.columns[cell.cellIndex] ?? "";
    const row = [...cell.parentElement!.children].map(text);
    if (cell.tagName === "TD") {
      items.push({ label: `Copy “${short(text(cell))}”`, icon: "copy", onSelect: () => copy(text(cell)) }, { label: "Copy row", icon: "copy", onSelect: () => copy(row.map(oneLine).join("\t")) });
    }
    items.push({ label: name ? `Copy column “${short(name)}”` : "Copy column", icon: "copy", onSelect: () => copy(grid.rows.map((r) => r[cell.cellIndex] ?? "").join("\n")) });
    if (cell.tagName === "TD") items.push("line", { label: `Ask about “${short(row[0] || text(cell))}”`, icon: "chats", onSelect: () => ask(`About “${row[0] || text(cell)}” in the table: `) });
    items.push("line");
  }
  return [...items, ...wholeGrid(grid)];
}

// --- charts ---

type Series = { name: string; values: (string | number)[] };
export type ChartData = { /** The names along the axis, or of the slices. */ labels: string[]; series: Series[]; /** One value per label, each with its own colour. */ slices: boolean };

const list = (value: unknown): any[] => (Array.isArray(value) ? value : value == null ? [] : [value]);
/** Reads what the model wrote into the chart. Parts that are still being written are left out. */
export function chartData(props: Record<string, any>): ChartData {
  if (props.datasets) return { labels: [], slices: false, series: list(props.datasets).filter((d) => d?.props).map((d) => ({ name: String(d.props.name ?? ""), values: list(d.props.points).filter((p) => p?.props).map((p) => `${p.props.x}; ${p.props.y}`) })) };
  const labels = list(props.labels).map(String);
  if (props.values) return { labels, slices: true, series: [{ name: "Value", values: list(props.values) }] };
  return { labels, slices: false, series: list(props.series).filter((s) => s?.props).map((s) => ({ name: String(s.props.category ?? ""), values: list(s.props.values) })) };
}
export function chartGrid({ labels, series }: ChartData): Grid {
  const length = Math.max(labels.length, ...series.map((s) => s.values.length));
  return { columns: [labels.length ? "" : "Point", ...series.map((s) => s.name)], rows: Array.from({ length }, (_, i) => [labels[i] ?? String(i + 1), ...series.map((s) => String(s.values[i] ?? ""))]) };
}

const HEX = /^#[0-9a-f]{3,8}$/i;
const middle = (e: Element) => { const b = e.getBoundingClientRect(); return { x: b.x + b.width / 2, y: b.y + b.height / 2 }; };

/** Every mark is drawn in its series' colour, in the order of the data, so the colour tells which series it is. */
function colourAt(box: Element, x: number, y: number): { colour: string; order: string[] } | null {
  const marks = [...box.querySelectorAll<SVGGeometryElement>("svg :is(path, rect, circle)")].filter((m) => !/active-dot/.test(m.getAttribute("class") ?? ""));
  const colour = (m: Element) => [m.getAttribute("fill"), m.getAttribute("stroke")].find((c) => c && HEX.test(c)) ?? null;
  const order = [...new Set(marks.map(colour).filter((c) => c !== null))];
  let best: { colour: string; far: number } | null = null;
  for (const mark of marks) {
    const own = colour(mark);
    const matrix = mark.getScreenCTM();
    if (!own || !matrix) continue;
    const point = new DOMPoint(x, y).matrixTransform(matrix.inverse());
    let far = Infinity;
    if (HEX.test(mark.getAttribute("fill") ?? "") && mark.isPointInFill(point)) far = 0;
    else if (mark.tagName === "circle") { const m = middle(mark); far = Math.hypot(m.x - x, m.y - y); }
    else if (HEX.test(mark.getAttribute("stroke") ?? "")) {
      const length = mark.getTotalLength();
      for (let i = 0; i <= 200; i++) { const p = mark.getPointAtLength((length * i) / 200); far = Math.min(far, Math.hypot(p.x - point.x, p.y - point.y)); }
    }
    if (far < 18 && (!best || far <= best.far)) best = { colour: own, far };
  }
  return best && { colour: best.colour, order };
}

/** Which series and which label are under the pointer. Either can be unknown. */
export function chartHit(box: Element, target: Element, x: number, y: number, data: ChartData): { series: number; label: number } {
  const names = data.slices ? data.labels : data.series.map((s) => s.name);
  const legend = target.closest("[class*=legend-item], [class*=legend__item]");
  let mark = legend ? names.findIndex((n) => n && legend.textContent!.startsWith(n)) : -1;
  if (mark < 0 && !legend) {
    const hit = colourAt(box, x, y);
    // Without the full set of colours the order says nothing.
    if (hit && hit.order.length === names.length) mark = hit.order.indexOf(hit.colour);
  }
  if (data.slices) return { series: 0, label: mark };
  const series = mark < 0 && names.length === 1 ? 0 : mark;
  if (legend || !data.labels.length || !target.closest("svg")) return { series, label: -1 };

  const rows = [...box.querySelectorAll("[class*=chart-row]")];
  const ticks = rows.length ? rows : [...box.querySelectorAll("text[class*=x-tick], text[class*=axis-label]")];
  if (ticks.length !== data.labels.length) return { series, label: -1 }; // Some are left out when there are many.
  const far = ticks.map((t) => { const m = middle(t); return rows.length ? Math.abs(m.y - y) : box.querySelector("[class*=radar]") ? Math.hypot(m.x - x, m.y - y) : Math.abs(m.x - x); });
  return { series, label: far.indexOf(Math.min(...far)) };
}

/** Draws what is on screen, since the legend is not part of the chart's drawing. */
async function picture(box: HTMLElement): Promise<Blob> {
  const frame = box.getBoundingClientRect();
  const canvas = Object.assign(document.createElement("canvas"), { width: frame.width * 2, height: frame.height * 2 });
  const c = canvas.getContext("2d")!;
  c.scale(2, 2);
  c.fillStyle = getComputedStyle(document.querySelector("main")!).backgroundColor;
  c.fillRect(0, 0, frame.width, frame.height);
  for (const svg of box.querySelectorAll("svg")) {
    const at = svg.getBoundingClientRect();
    if (!at.width || !at.height) continue;
    const drawn = svg.cloneNode(true) as SVGSVGElement;
    const [from, to] = [[svg, ...svg.querySelectorAll("*")], [drawn, ...drawn.querySelectorAll("*")]];
    from.forEach((e, i) => {
      const style = getComputedStyle(e);
      const kept = ["fill", "stroke", "stroke-width", "stroke-dasharray", "opacity", "fill-opacity", "stroke-opacity", "font-family", "font-size", "font-weight", "text-anchor", "dominant-baseline", "transform", "display", "visibility"];
      to[i].setAttribute("style", kept.map((k) => `${k}:${style.getPropertyValue(k)}`).join(";"));
    });
    for (const [k, v] of Object.entries({ xmlns: "http://www.w3.org/2000/svg", width: at.width, height: at.height })) drawn.setAttribute(k, String(v));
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
  return new Promise((done, fail) => canvas.toBlob((b) => (b ? done(b) : fail(new Error("The picture could not be made."))), "image/png"));
}

export function chartMenu(box: HTMLElement, target: Element, x: number, y: number, data: ChartData, ask: Ask): MenuItem[] {
  const hit = chartHit(box, target, x, y, data);
  const series = data.series[hit.series];
  const label = data.labels[hit.label];
  const value = label === undefined ? undefined : series?.values[hit.label];
  const items: MenuItem[] = [];
  const what = [data.slices ? "" : series?.name, label].filter(Boolean).join(", ");
  if (value !== undefined) {
    items.push({ heading: `${what}: ${value}` }, { label: "Copy this value", icon: "copy", onSelect: () => copy(String(value)) });
  } else if (what) items.push({ heading: what });
  if (series && !data.slices) items.push({ label: `Copy series “${short(series.name)}”`, icon: "copy", onSelect: () => copy(toTsv(chartGrid({ ...data, series: [series] }))) });
  if (label !== undefined && data.series.length > 1) {
    items.push({ label: `Copy everything for “${short(label)}”`, icon: "copy", onSelect: () => copy(data.series.map((s) => `${s.name}\t${s.values[hit.label] ?? ""}`).join("\n")) });
  }
  if (items.length) items.push("line");
  items.push({ label: what ? `Ask about ${short(what)}` : "Ask about this chart", icon: "chats", onSelect: () => ask(what ? `About ${what}${value === undefined ? "" : ` (${value})`} in the chart: ` : "About the chart: ") });
  items.push("line", ...wholeGrid(chartGrid(data)), "line",
    { label: "Copy as picture", icon: "copy", onSelect: () => void navigator.clipboard.write([new ClipboardItem({ "image/png": picture(box) })]).catch(() => {}) },
    { label: "Save as picture", icon: "save", onSelect: () => void picture(box).then((b) => save(b, "chart.png"), () => {}) });
  return items;
}
