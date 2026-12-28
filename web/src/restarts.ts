import { useEffect } from "react";

/** Loads the page anew after CalHarness was restarted, so that it never runs with the code of an older version. Every answer names the start it came from. */
const HEADER = "X-CalHarness-Run";

const EVERY = 3000;
const AWAY = 1000; // While all is well, and while the server is gone.

const TYPING = 8000; // Something typed outside the message box is finished first. That box keeps its text.

let first = "";
let due = false;
let held = 0;
let typed = -Infinity;

function reload(): void {
    if (!due) {
        return;
    }

    const wait = held ? 1000 : typed + TYPING - performance.now();

    if (wait > 0) {
        return void setTimeout(reload, wait);
    }

    due = false;
    location.reload();
}

export function noteRun(response: Response): void {
    const run = response.headers.get(HEADER);

    if (!run) {
        return;
    }

    first ||= run;

    if (run !== first && !due) {
        due = true;
        reload();

        if (due) {
            window.dispatchEvent(new Event("restarted"));
        }
    }
}

/** While this is true, the page waits: there are changes in it that nobody saved. */
export function useUnsaved(unsaved: boolean): void {
    useEffect(() => {
        if (!unsaved) {
            return;
        }

        held++;

        return () => {
            held--;
        };
    }, [unsaved]);
}

export function watchRestarts(): void {
    document.addEventListener(
        "input",
        (e) => {
            if (e.target instanceof Element && !e.target.closest(".composer-text")) {
                typed = performance.now();
            }
        },
        true
    );

    let timer = 0;

    const look = async () => {
        clearTimeout(timer);

        const there = await fetch("/api/me", { cache: "no-store" }).then(
            (r) => {
                noteRun(r);
                return true;
            },
            () => false
        );

        clearTimeout(timer);

        if (!due) {
            timer = window.setTimeout(() => void look(), there ? EVERY : AWAY);
        }
    };

    document.addEventListener("visibilitychange", () => {
        if (!document.hidden && !due) {
            void look();
        }
    });

    void look();
}
