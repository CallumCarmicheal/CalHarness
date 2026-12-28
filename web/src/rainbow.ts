/** An accent colour that goes round the wheel. */
import { toHex } from "./colour";
import { colours, mix } from "./themes";
import { themeOn, type Appearance } from "./appearance";

/** Saturation and brightness of each kind, as on the colour wheel. */
export const RAINBOWS = { classic: "Classic", pastel: "Pastel", vibrant: "Vibrant", deep: "Deep" };

const STRENGTH: Record<keyof typeof RAINBOWS, [saturation: number, brightness: number]> = {
    classic: [0.72, 0.9],
    pastel: [0.38, 0.95],
    vibrant: [1, 1],
    deep: [0.75, 0.5]
};

/** Seconds for one round, from 2 minutes at 0 to 4 seconds at 100. */
export const roundOf = (speed: number) => 120 * (4 / 120) ** (speed / 100);

export const hue = (kind: keyof typeof RAINBOWS, degrees: number) =>
    toHex([((degrees % 360) + 360) % 360, ...STRENGTH[kind]]);

/** What changes with the accent. Text and the rest must stay readable on it all the way round. */
const PARTS = ["accent", "on-accent", "bubble", "text", "muted", "danger"] as const;
const STOPS = 36;

/** Every tenth degree is made readable for the theme. What lies between is mixed, so that nothing jumps. */
export function rainbow(a: Appearance): (degrees: number) => Record<string, string> {
    const stops = [false, true].map((dark) =>
        Array.from({ length: STOPS }, (_, i) => {
            const id = themeOn(a, dark);

            return colours(
                id,
                dark,
                a.contrast,
                hue(a.rainbow || "classic", (i * 360) / STOPS),
                a.codeTheme || id,
                a.own
            );
        })
    );

    return (degrees) => {
        const at = ((((degrees % 360) + 360) % 360) / 360) * STOPS;
        const i = Math.floor(at) % STOPS;
        const next = (i + 1) % STOPS;
        const share = at - Math.floor(at);

        // Dark or light text on the accent is one or the other, never something between.
        const [light, dark] = stops.map(
            (side) => (part: (typeof PARTS)[number]) =>
                part === "on-accent" ? side[share < 0.5 ? i : next][part] : mix(side[i][part], side[next][part], share)
        );

        return Object.fromEntries(PARTS.map((part) => [`--${part}`, `light-dark(${light(part)}, ${dark(part)})`]));
    };
}

let stop = () => {};
/** Where it is, so that a change of the settings does not start it again from red. */
let degrees = 0;

/** Starts, changes or ends the colours going round. They stand still while the page is hidden or animations are off. */
export function runRainbow(a: Appearance) {
    stop();
    const style = document.documentElement.style;

    if (!a.rainbow) {
        for (const part of PARTS) {
            style.removeProperty(`--${part}`);
        }

        stop = () => {};

        return;
    }

    const at = rainbow(a);
    const round = roundOf(a.rainbowSpeed) * 1000;
    const calm = matchMedia("(prefers-reduced-motion: reduce)");

    const show = () => {
        for (const [name, value] of Object.entries(at(degrees))) {
            style.setProperty(name, value);
        }
    };

    // About one degree at a time is smooth, and more often would only cost work: every element takes its colours from here.
    const every = Math.max(40, Math.min(250, round / 360));

    let timer: number | undefined;
    let last = 0;

    const tick = () => {
        const now = performance.now();

        degrees = (degrees + (Math.min(now - last, 1000) / round) * 360) % 360;
        last = now;
        show();
        timer = window.setTimeout(tick, every);
    };

    const start = () => {
        clearTimeout(timer);

        if (!a.motion || calm.matches || document.hidden) {
            return;
        }

        last = performance.now();
        timer = window.setTimeout(tick, every);
    };

    show();
    start();
    document.addEventListener("visibilitychange", start);
    calm.addEventListener("change", start);

    stop = () => {
        clearTimeout(timer);
        document.removeEventListener("visibilitychange", start);
        calm.removeEventListener("change", start);
    };
}
