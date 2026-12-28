import type { Message } from "./types";

/** Chats up to this length are drawn whole. */
export const SHORT = 40;

/** Taller messages of the user are folded to this, in px. */
export const FOLDED = 320;

/** About how tall a message is, before it has been drawn once. */
export function guessHeight(m: Message, width: number): number {
    const mine = m.role === "user";
    const perLine = Math.max(20, (mine ? width * 0.85 : width) / 7.6);
    let height = mine ? 60 : 40;
    let steps = 0;

    for (const p of m.parts) {
        if ((p.type === "image" || p.type === "file") && p.named) {
            continue;
        }

        if (p.type === "image") {
            height += 200;
        } else if (p.type === "file") {
            height += 60;
        } else if (p.type === "reasoning" || p.type === "tool") {
            steps++;
        } else if (p.type === "text") {
            let code = false;

            for (const line of p.text.split("\n")) {
                if (line.startsWith("```")) {
                    code = !code;
                    height += 22;
                } else if (code) {
                    height += 21;
                } else if (!line.trim()) {
                    height += 12;
                } else {
                    height += (line.startsWith("|") ? 38 : 26) * Math.ceil(line.length / perLine);
                }
            }
        }
    }

    if (mine) {
        height = Math.min(height, FOLDED + 60);
    }

    if (steps) {
        height += 40;
    }

    return Math.round(height + (m.extras?.length ?? 0) * 320);
}

/** The first index for which the test holds, when it holds for all that follow. The length if it never does. */
export function firstWhere(length: number, test: (i: number) => boolean): number {
    let low = 0;
    let high = length;

    while (low < high) {
        const middle = (low + high) >> 1;

        if (test(middle)) {
            high = middle;
        } else {
            low = middle + 1;
        }
    }

    return low;
}

/** Which messages are drawn. Each one listens for itself, so that scrolling does not render the whole page again. */
export class Drawn {
    private on = new Set<string>();
    private heard = new Map<string, () => void>();
    public has = (id: string) => this.on.has(id);
    public get size() {
        return this.on.size;
    }

    public ids = () => [...this.on];
    public set(id: string, drawn: boolean) {
        if (drawn === this.on.has(id)) {
            return false;
        }

        if (drawn) {
            this.on.add(id);
        } else {
            this.on.delete(id);
        }

        this.heard.get(id)?.();
        return true;
    }

    public listen = (id: string, changed: () => void) => {
        this.heard.set(id, changed);

        return () => {
            if (this.heard.get(id) === changed) {
                this.heard.delete(id);
            }
        };
    };
}
