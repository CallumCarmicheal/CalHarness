/** Press and hold on a touch screen is a right click. iPhones send none at all, and Android does so at its own time, together with marking a word.
 *  So after a short while without moving, `contextmenu` is sent to what is under the finger, and every menu of the app works as with a mouse. */

const HOLD = 450; // Milliseconds. Shorter than the 500 after which phones mark text or begin to drag.
const STILL = 10; // Pixels a finger may tremble. More is scrolling.

/** Whether the event at hand comes from a finger that is held. */
let holding = false;

export const isHeld = () => holding;

/** `opened` says whether the last event opened one of our menus. Without one, everything goes on as the browser does it: links, pictures, fields and marked text have a menu of its own. */
export function listenForHolds(opened: () => boolean): () => void {
    let timer = 0;
    let x = 0;
    let y = 0;
    let held = false;
    let finger: number | null = null;

    const stop = () => {
        clearTimeout(timer);
        timer = 0;
    };

    const swallow = (e: Event) => {
        e.preventDefault();
        e.stopPropagation();
    };

    // Scrolling with the finger ends in `pointercancel`. Other scrolling, as below a reply that is being written, does not count.
    const over = () => {
        stop();
        finger = null;
        document.documentElement.classList.remove("held");
    };

    const down = (e: PointerEvent) => {
        stop();
        held = false;

        if (e.pointerType !== "touch" || !e.isPrimary) {
            return;
        } // A second finger zooms.

        ({ clientX: x, clientY: y, pointerId: finger } = e);
        const target = e.target as Element;

        timer = window.setTimeout(() => {
            timer = 0;

            if (!target.isConnected) {
                return;
            }

            holding = true;

            try {
                target.dispatchEvent(
                    new MouseEvent("contextmenu", {
                        bubbles: true,
                        cancelable: true,
                        composed: true,
                        button: 2,
                        clientX: x,
                        clientY: y,
                        view: window
                    })
                );
            } finally {
                holding = false;
            }

            if (!opened()) {
                return;
            }

            held = true;
            document.documentElement.classList.add("held"); // Nothing gets marked under the finger.
            navigator.vibrate?.(10);
        }, HOLD);
    };

    const move = (e: PointerEvent) => {
        if (e.pointerId === finger && Math.hypot(e.clientX - x, e.clientY - y) > STILL) {
            stop();
        }
    };

    const menu = (e: Event) => {
        if (e.isTrusted && held) {
            swallow(e);
        } else if (e.isTrusted) {
            stop();
        }
    }; // Whichever is first counts.

    const click = (e: Event) => {
        if (held) {
            held = false;
            swallow(e);
        }
    }; // Lifting the finger is no click.

    const drag = (e: Event) => {
        if (held) {
            swallow(e);
        }
    };

    const on = [
        ["pointerdown", down],
        ["pointermove", move],
        ["pointerup", over],
        ["pointercancel", over],
        ["contextmenu", menu],
        ["click", click],
        ["dragstart", drag]
    ] as [string, EventListener][];

    on.forEach(([name, listener]) => document.addEventListener(name, listener, true));

    return () => {
        over();
        on.forEach(([name, listener]) => document.removeEventListener(name, listener, true));
    };
}

/** The paragraph, line or cell that is meant, to mark it. After that the handles of the phone take it further. */
export function textAt(target: Element): Element | null {
    const text =
        target.closest(".message, .thinking") &&
        target.closest("p, li, pre, blockquote, h1, h2, h3, h4, h5, h6, td, th");

    return text && text.textContent?.trim() ? text : null;
}

export function mark(text: Element) {
    const range = document.createRange();
    const selection = getSelection();

    range.selectNodeContents(text);
    selection?.removeAllRanges();
    selection?.addRange(range);
}
