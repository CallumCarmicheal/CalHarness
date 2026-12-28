/** "960x1680", "960 × 1680" or "960*1680 px", as people write and copy a size. */
export function sizeIn(text: string): [number, number] | null {
    const m = text.trim().match(/^(\d{1,5})\s*(?:px)?\s*[x×*]\s*(\d{1,5})\s*(?:px)?$/i);

    return m && [Number(m[1]), Number(m[2])];
}

/** The two fields of a size, whichever of them is asked about: `hires_width` belongs to `hires_height`. */
export function sizeFields<F extends { key: string; type: string }>(key: string, all: F[]): [F, F] | null {
    const m = key.match(/^(.*?)(?:width|height)$/);

    const [wide, high] = m
        ? [`${m[1]}width`, `${m[1]}height`].map((k) => all.find((f) => f.key === k && f.type === "number"))
        : [];

    return wide && high ? [wide, high] : null;
}
