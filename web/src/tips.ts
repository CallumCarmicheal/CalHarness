/** What something does, next to it as soon as the mouse rests there: `data-hint`, or any `title` in place of the slow tooltip of the browser. One element for the whole page, in the top layer, so it is also above dialogs. */
const FIRST = 300;
const NEXT = 600; // Before the first one, and for how long after it the others come at once.

const TEXT = 650; // For what is no button, such as the words of a prompt, which the mouse only passes over.
const GAP = 7;

/** The pictures that something stands for, as JSON in `data-pictures`. The tooltip then shows them, and PictureViewer opens all of them. */
export const picturesOf = (el: Element | null): string[] => {
    try {
        return JSON.parse(el?.closest<HTMLElement>("[data-pictures]")?.dataset.pictures ?? "[]") as string[];
    } catch {
        return [];
    }
};

export function installTips(): void {
    const tip = document.createElement("div");

    tip.className = "hover-tip";
    tip.popover = "manual";
    tip.setAttribute("aria-hidden", "true"); // The button has the same words as its label.
    document.body.append(tip);

    let on: HTMLElement | null = null;
    let timer = 0;
    let last = -Infinity;
    let words = "";
    let taken = false;

    const hide = () => {
        clearTimeout(timer);

        if (tip.matches(":popover-open")) {
            tip.hidePopover();
            last = performance.now();
        }

        if (on && taken && !on.title) {
            on.title = words;
        }

        on = null;
        taken = false;
    };

    const show = (el: HTMLElement) => {
        const now = el.dataset.hint || el.title || words; // It can have changed since the mouse came.

        if (!el.isConnected || !now) {
            return;
        }

        tip.textContent = now;

        const at = el.getBoundingClientRect();
        const urls = picturesOf(el);
        const pictures = document.createElement("div");

        const place = () => {
            const { width, height } = tip.getBoundingClientRect();

            tip.style.left = `${Math.max(6, Math.min(innerWidth - width - 6, at.left + at.width / 2 - width / 2))}px`;
            tip.style.top = `${at.top - height - GAP >= 4 ? at.top - height - GAP : at.bottom + GAP}px`;
        };

        tip.classList.toggle("shows", urls.length > 0);

        if (urls.length) {
            // As large as fits on the side with more room, above the words.
            const room = Math.max(at.top, innerHeight - at.bottom) - GAP - 60;
            const tall = Math.max(80, Math.min(560, room) / (urls.length > 2 ? 2 : 1) - 4);

            const wide = Math.min(640, innerWidth - 40) / (urls.length > 1 ? 2 : 1) - 4;

            for (const url of urls.slice(0, 4)) {
                const img = new Image();

                img.style.maxHeight = `${tall}px`;
                img.style.maxWidth = `${wide}px`;

                img.onload = () => {
                    if (on === el) {
                        place();
                    }
                };

                img.src = url;
                img.alt = "";
                pictures.append(img);
            }

            tip.prepend(pictures);
        }

        tip.showPopover();
        place();
    };

    const wait = (target: EventTarget | null) => {
        const el =
            target instanceof Element
                ? (target.closest<HTMLElement>("[data-pictures]") ??
                  target.closest<HTMLElement>("[data-hint], [title]"))
                : null;

        if (el === on) {
            return;
        }

        hide();
        on = el instanceof HTMLElement ? el : null;

        if (!el || !on) {
            return;
        }

        words = el.dataset.hint || el.title;

        if (!el.dataset.hint) {
            el.title = "";
            taken = true;
        } // Or the browser shows it too. It is back when the mouse leaves.

        const control = el.matches("button, a, input, select, label, summary, [data-pictures]");

        timer = window.setTimeout(() => show(el), !control ? TEXT : performance.now() - last < NEXT ? 0 : FIRST);
    };

    document.addEventListener("pointerover", (e) => {
        if (e.pointerType !== "touch") {
            wait(e.target);
        }
    });

    document.addEventListener("focusin", (e) => {
        if (e.target instanceof Element && e.target.matches(":focus-visible")) {
            wait(e.target);
        }
    });

    for (const end of ["pointerdown", "keydown", "scroll", "focusout", "wheel"]) {
        document.addEventListener(end, hide, { capture: true, passive: true });
    }

    document.documentElement.addEventListener("pointerleave", hide);
}
