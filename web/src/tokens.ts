/** Rough sizes, the same as in server/context.py. The real count depends on the model. */
export const CHARS_PER_TOKEN = 3.7;
export const IMAGE_TOKENS = 1000;

export const tokensOf = (i: { kind: string; size: number }) =>
    i.kind === "image" ? IMAGE_TOKENS : Math.ceil(i.size / CHARS_PER_TOKEN);

/** Two digits are as exact as an estimate gets: 340, 1.2K, 47K. */
export function roughly(tokens: number): string {
    const n = tokens < 100 ? tokens : Number(tokens.toPrecision(2));

    return n < 1000
        ? `~${n}`
        : n < 1_000_000
          ? `~${(n / 1000).toLocaleString()}K`
          : `~${(n / 1_000_000).toLocaleString()}M`;
}

/** The part of the context this would take, once that is known. */
export function shareOf(tokens: number, length: number | null | undefined): string {
    if (!length) {
        return "";
    }

    const part = (tokens / length) * 100;

    return part > 100
        ? "more than the whole context"
        : part < 1
          ? "under 1% of the context"
          : `${Math.round(part)}% of the context`;
}
