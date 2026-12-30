import { noteRun } from "./restarts";

/** The server answered, and said no. */
export class Refused extends Error {
    public constructor(
        message: string,
        public readonly status: number
    ) {
        super(message);
    }
}

export async function api<T = unknown>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    let response: Response;

    try {
        response = await fetch(`/api${path}`, {
            method,
            headers: method === "GET" ? undefined : { "Content-Type": "application/json" },
            body: method === "GET" ? undefined : JSON.stringify(body ?? {}),
            signal
        });
    } catch {
        signal?.throwIfAborted();
        throw new Error("CalHarness is not responding. If it has stopped, “calharness start” starts it again.");
    }

    noteRun(response);
    const data = await response.json().catch(() => null);

    if (response.status === 401) {
        window.dispatchEvent(new Event("signed-out"));
    }

    if (!response.ok) {
        throw new Refused(data?.error ?? `The request failed (${response.status}).`, response.status);
    }

    return data as T;
}

/** Reads the events of an answer that arrives bit by bit. */
export async function stream<T>(
    path: string,
    body: unknown,
    onEvent: (event: T) => void,
    signal: AbortSignal
): Promise<void> {
    const response = await fetch(`/api${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal
    });

    if (!response.ok || !response.body) {
        throw new Error((await response.json().catch(() => null))?.error ?? `The request failed (${response.status}).`);
    }

    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let rest = "";

    for (;;) {
        const { done, value } = await reader.read();

        if (done) {
            return;
        }

        const lines = (rest + value).split(/\r?\n/);

        rest = lines.pop()!;

        for (const line of lines) {
            if (line.startsWith("data:")) {
                onEvent(JSON.parse(line.slice(5)) as T);
            }
        }
    }
}

/** Asks for a file and saves it where the browser saves files. */
export async function download(path: string, body: unknown, name: string): Promise<void> {
    const answer = await fetch(`/api${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
    });

    if (!answer.ok) {
        throw new Error((await answer.json().catch(() => ({}))).error ?? "The file could not be made.");
    }

    saveBlob(
        await answer.blob(),
        decodeURIComponent(answer.headers.get("content-disposition")?.split("''")[1] ?? name)
    );
}

/** Gives the browser a file to save. */
export function saveBlob(blob: Blob, name: string) {
    const link = document.createElement("a");

    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}

export const saveText = (text: string, name: string) => saveBlob(new Blob([text], { type: "application/json" }), name);

/** CalHarness was updated while this page was open: the server gives out another page than this one. */
export async function outdated(): Promise<boolean> {
    const mine = document.querySelector<HTMLScriptElement>('script[type="module"][src]')?.getAttribute("src");

    const now =
        mine &&
        (await fetch(location.pathname, { cache: "no-store" }).then(
            (r) => (r.ok ? r.text() : ""),
            () => ""
        ));

    return !!now && now.includes('type="module"') && !now.includes(mine);
}
