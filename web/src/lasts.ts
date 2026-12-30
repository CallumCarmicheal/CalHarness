/** Rounded for reading: 42 s, 20 min 5 s, 2 h 1 min. */
export function lasts(seconds: number): string {
    const s = Math.round(seconds);

    return s < 60
        ? `${s} s`
        : s < 3600
          ? `${Math.floor(s / 60)} min${s % 60 ? ` ${s % 60} s` : ""}`
          : `${Math.floor(s / 3600)} h${Math.floor((s % 3600) / 60) ? ` ${Math.floor((s % 3600) / 60)} min` : ""}`;
}

/** In words, for something that is only guessed: "about 25 minutes", "about 2 hours 5 minutes". */
export function roughly(seconds: number): string {
    const minutes = Math.round(seconds / 60);
    const of = (n: number, unit: string) => (n ? [`${n} ${unit}${n === 1 ? "" : "s"}`] : []);

    return minutes < 1
        ? "less than a minute"
        : `about ${[...of(Math.floor(minutes / 60), "hour"), ...of(minutes % 60, "minute")].join(" ")}`;
}

/** Exactly, as it is kept. */
export const timeTaken = (seconds: number) =>
    `${seconds} ${seconds === 1 ? "second" : "seconds"}${seconds >= 60 ? ` (${lasts(seconds)})` : ""}`;

/** The time of day, with the day when that is another one. */
export function clock(at: number): string {
    const day = new Date(at).toDateString() === new Date().toDateString();

    return new Date(at).toLocaleString(undefined, {
        ...(day ? {} : { weekday: "short" }),
        hour: "2-digit",
        minute: "2-digit"
    });
}
