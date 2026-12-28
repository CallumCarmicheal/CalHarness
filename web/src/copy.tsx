import { createRoot } from "react-dom/client";
import "@openuidev/react-ui/components.css";
import "./styles.css";
import livePage from "../../server/live.html?raw";
import { liveFrom } from "./LiveBlock";
import { showGiven } from "./localImages";
import { SharedPage, type Copy } from "./SharedPage";

// The start of a chat that was exported as HTML. The server put the chat into the element before this script, see server/copies.py.

const print = location.hash === "#print";

// A browser that prints without a window draws no frames, and only with a frame it says how large something is. Charts would stay without a width.
if (print) {
    window.ResizeObserver = class {
        private seen = new Map<Element, string>();
        private timer = 0;
        public constructor(private tell: ResizeObserverCallback) {}
        private look() {
            const changed = [...this.seen].flatMap(([target, before]) => {
                const box = target.getBoundingClientRect();
                const now = `${box.width} ${box.height}`;

                if (now === before) {
                    return [];
                }

                this.seen.set(target, now);

                const style = getComputedStyle(target);

                const of = (...names: string[]) =>
                    names.reduce((sum, n) => sum + (parseFloat(style.getPropertyValue(n)) || 0), 0);

                const x = of("border-left-width", "border-right-width");
                const y = of("border-top-width", "border-bottom-width");

                const inner = new DOMRect(
                    of("padding-left"),
                    of("padding-top"),
                    box.width - x - of("padding-left", "padding-right"),
                    box.height - y - of("padding-top", "padding-bottom")
                );

                const content = [{ inlineSize: inner.width, blockSize: inner.height }];
                const border = [{ inlineSize: box.width, blockSize: box.height }];

                return [
                    {
                        target,
                        contentRect: inner,
                        contentBoxSize: content,
                        borderBoxSize: border,
                        devicePixelContentBoxSize: content
                    }
                ];
            });

            if (changed.length) {
                this.tell(changed, this);
            }
        }

        public observe(target: Element) {
            this.seen.set(target, "");
            this.timer ||= window.setInterval(() => this.look(), 30);
        }

        public unobserve(target: Element) {
            this.seen.delete(target);
        }

        public disconnect() {
            this.seen.clear();
            clearInterval(this.timer);
            this.timer = 0;
        }
    };
}

const copy = JSON.parse(document.getElementById("copy")!.textContent!) as Copy;

/** A picture as part of the file, under a short address. */
function kept(data: string): string {
    const [, type, text] = data.match(/^data:([^;]+);base64,(.*)$/s)!;

    return URL.createObjectURL(new Blob([Uint8Array.from(atob(text), (c) => c.charCodeAt(0))], { type }));
}

showGiven(Object.fromEntries(Object.entries(copy.given).map(([name, data]) => [name, kept(data)])));
liveFrom({ srcDoc: livePage });
createRoot(document.getElementById("root")!).render(<SharedPage copy={copy} print={print} />);
