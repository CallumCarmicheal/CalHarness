/** Hue 0 to 360, saturation and brightness 0 to 1: the colour as the wheel sees it. */
export type Hsv = [h: number, s: number, v: number];

export function toHsv(hex: string): Hsv {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);

    const v = Math.max(r, g, b);
    const d = v - Math.min(r, g, b);

    const h = !d ? 0 : v === r ? ((g - b) / d + 6) % 6 : v === g ? (b - r) / d + 2 : (r - g) / d + 4;

    return [h * 60, v ? d / v : 0, v];
}

export function toHex([h, s, v]: Hsv): string {
    const f = (n: number) => {
        const k = (n + h / 60) % 6;

        return v - v * s * Math.max(0, Math.min(k, 4 - k, 1));
    };

    return `#${[f(5), f(3), f(1)]
        .map((x) =>
            Math.round(x * 255)
                .toString(16)
                .padStart(2, "0")
        )
        .join("")}`;
}

/** What someone typed or pasted: #abc, abc123 and the like. Null when it is no colour. */
export function readHex(text: string): string | null {
    const found = /^\s*#?([0-9a-f]{3}|[0-9a-f]{6})\s*$/i.exec(text)?.[1].toLowerCase();

    return found ? `#${found.length === 3 ? [...found].map((c) => c + c).join("") : found}` : null;
}
