import { fenceFor, placeIn } from "./telling";

export interface Segment {
    kind: "markdown" | "openui" | "html" | "svg";
    text: string;
    closed: boolean;
}

const LABEL = /^openui(-?lang)?$/i;
/** Shown live in a frame. Plain `html` stays code, since that is what people ask for when they build a page. */
const LIVE = /^(?:html[-_.]?live|live[-_.]?html)$/i;
const SVG = /^\s*(?:<\?xml[^>]*>\s*)?(?:<!--[\s\S]*?-->\s*)*<svg[\s>]/i;
const ROOT = /^\s*root\s*=\s*[A-Z]\w*\s*\(/;

/**
 * Splits a reply into markdown and OpenUI blocks. Models forget or mislabel the fence, so a block
 * that starts with a root statement counts whatever its label is, and so does a whole bare reply.
 */
export function splitReply(text: string): Segment[] {
    if (ROOT.test(text)) {
        const end = text.search(/^\s*(`{3,}|~{3,})\s*$/m);

        return [{ kind: "openui", text: (end < 0 ? text : text.slice(0, end)).trim(), closed: end >= 0 }];
    }

    const segments: Segment[] = [];
    const lines = text.split("\n");
    let plain: string[] = [];

    const flush = () => {
        if (plain.some((l) => l.trim())) {
            segments.push({ kind: "markdown", text: plain.join("\n"), closed: true });
        }

        plain = [];
    };

    for (let i = 0; i < lines.length; i++) {
        const open = lines[i].match(/^ {0,3}(`{3,}|~{3,})\s*([^\s`]*)[^`]*$/);

        if (!open) {
            plain.push(lines[i]);
            continue;
        }

        const [, fence, label] = open;

        const isEnd = (line: string) => {
            const t = line.trim();

            return t.length >= fence.length && t === fence[0].repeat(t.length);
        };

        let end = i + 1;

        if (placeIn(label)) {
            // A whole text with code blocks of its own. Models often give it a fence that is too short, so blocks inside are counted, and it gets one that holds.
            let inside = "";

            for (; end < lines.length; end++) {
                const mark = /^ {0,3}(`{3,}|~{3,})\s*(\S*)/.exec(lines[end]);

                if (!mark) {
                    continue;
                }

                if (inside) {
                    if (!mark[2] && mark[1][0] === inside[0] && mark[1].length >= inside.length) {
                        inside = "";
                    }
                } else if (mark[2]) {
                    inside = mark[1];
                } else if (isEnd(lines[end])) {
                    break;
                }
            }

            const text = lines.slice(i + 1, end);
            const strong = fenceFor(text.join("\n"));

            plain.push(strong + label, ...text, ...(end < lines.length ? [strong] : []));
            i = end;
            continue;
        }

        while (end < lines.length && !isEnd(lines[end])) {
            end++;
        }

        const body = lines.slice(i + 1, end).join("\n");

        if (LABEL.test(label) || ROOT.test(body)) {
            flush();
            segments.push({ kind: "openui", text: body.trim(), closed: end < lines.length });
        } else if (LIVE.test(label) || (/^(svg|xml)$/i.test(label) && SVG.test(body))) {
            flush();
            segments.push({ kind: LIVE.test(label) ? "html" : "svg", text: body, closed: end < lines.length });
        } else {
            plain.push(...lines.slice(i, end + 1));
        }

        i = end;
    }

    flush();
    return segments;
}
