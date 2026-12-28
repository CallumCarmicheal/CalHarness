import { useMemo } from "react";

/** What differs between two lines, word by word: true for the parts that only this one has. */
export function apart(a: string, b: string): [[string, boolean][], [string, boolean][]] | null {
    const cut = (t: string) => t.match(/[\p{L}\p{N}_]+|\s+|[^\p{L}\p{N}_\s]/gu) ?? [];
    const x = cut(a);
    const y = cut(b);

    if (x.length * y.length > 250_000) {
        return null;
    }

    const long = Array.from({ length: x.length + 1 }, () => new Uint16Array(y.length + 1));

    for (let i = x.length - 1; i >= 0; i--) {
        for (let k = y.length - 1; k >= 0; k--) {
            long[i][k] = x[i] === y[k] ? long[i + 1][k + 1] + 1 : Math.max(long[i + 1][k], long[i][k + 1]);
        }
    }

    const left: [string, boolean][] = [];
    const right: [string, boolean][] = [];

    const add = (to: [string, boolean][], word: string, own: boolean) => {
        const last = to.at(-1);

        if (last?.[1] === own) {
            last[0] += word;
        } else {
            to.push([word, own]);
        }
    };

    let i = 0;
    let k = 0;
    let same = 0;

    while (i < x.length || k < y.length) {
        if (i < x.length && k < y.length && x[i] === y[k]) {
            add(left, x[i], false);
            add(right, y[k], false);

            if (x[i].trim()) {
                same++;
            }

            i++;
            k++;
        } else if (k >= y.length || (i < x.length && long[i + 1][k] >= long[i][k + 1])) {
            add(left, x[i++], true);
        } else {
            add(right, y[k++], true);
        }
    }

    // Lines that share next to nothing are easier to read without marks.
    return same * 4 < Math.min(x.length, y.length) ? null : [left, right];
}

/** For each line that became another one: its parts. */
function marks(lines: string[]) {
    const out = new Map<number, [string, boolean][]>();

    for (let at = 0; at < lines.length; at++) {
        if (lines[at][0] !== "-") {
            continue;
        }

        let middle = at;

        while (lines[middle]?.[0] === "-") {
            middle++;
        }

        let end = middle;

        while (lines[end]?.[0] === "+") {
            end++;
        }

        if (end - middle === middle - at) {
            for (let n = 0; at + n < middle; n++) {
                const two = apart(lines[at + n].slice(1), lines[middle + n].slice(1));

                if (two) {
                    out.set(at + n, two[0]);
                    out.set(middle + n, two[1]);
                }
            }
        }

        at = Math.max(at, end - 1);
    }

    return out;
}

/** What changes in a file. The sign is in the text too, so colour is not all there is. */
export function Diff({ text, words = false }: { text: string; /** Mark the words that differ. */ words?: boolean }) {
    const found = useMemo(() => (words ? marks(text.split("\n")) : null), [text, words]);

    if (!text) {
        return <p className="hint">Only white space at the end of the lines changes.</p>;
    }

    return (
        <pre className="diff" tabIndex={0} aria-label="What changes">
            {text.split("\n").map((line, i) => {
                const at = /^@@ -(\d+)(?:,(\d+))? \+(\d+)/.exec(line);

                // Nothing came before in a new file, so where it starts says nothing.
                if (at) {
                    return at[1] === "0" && at[2] === "0" ? null : (
                        <span key={i} className="at">
                            Line {at[3]}
                        </span>
                    );
                }

                return (
                    <span key={i} className={line[0] === "+" ? "added" : line[0] === "-" ? "gone" : undefined}>
                        {found?.has(i) ? (
                            <>
                                {line[0]}
                                {found.get(i)!.map(([part, own], k) => (own ? <mark key={k}>{part}</mark> : part))}
                            </>
                        ) : (
                            line || " "
                        )}
                    </span>
                );
            })}
        </pre>
    );
}

/** How many lines came and went. */
export function Changed({ diff }: { diff: string }) {
    const lines = diff.split("\n");
    const count = (sign: string) => lines.filter((l) => l[0] === sign).length;

    return (
        <span className="line-counts">
            <span className="added" aria-label={`${count("+")} added`}>
                +{count("+")}
            </span>{" "}
            <span className="gone" aria-label={`${count("-")} removed`}>
                −{count("-")}
            </span>
        </span>
    );
}
