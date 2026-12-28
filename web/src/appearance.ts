/** Everything on the Appearance page, and how it reaches the page's styles. */

import { hue, RAINBOWS, runRainbow } from "./rainbow";
import {
    chartColours,
    colours,
    LEVELS,
    OLD,
    sideOf,
    THEMES,
    type AnyTheme,
    type Own,
    type OwnSide,
    type ThemeId
} from "./themes";

const pick = <T extends string>(value: unknown, options: Record<T, unknown>, fallback: T): T =>
    typeof value === "string" && Object.hasOwn(options, value) ? (value as T) : fallback;

const number = (value: unknown, min: number, max: number, fallback: number) =>
    typeof value === "number" && Number.isFinite(value) ? Math.min(max, Math.max(min, value)) : fallback;

const text = (value: unknown, limit: number) => (typeof value === "string" ? value.slice(0, limit) : "");

export const FULL_WIDTH = 1800;
export const WIDTHS = { 820: "Default", 1100: "Wide", 1400: "Wider", [FULL_WIDTH]: "Full" } as Record<string, string>;

export const COMPOSER_WIDTHS: Record<string, string> = {
    chat: "Same as the chat",
    820: "Default",
    1100: "Wide",
    1400: "Wider",
    [FULL_WIDTH]: "Full"
};

export const COMPOSERS = { box: "Box", line: "Minimal" };

export const MODES = { system: "Match system", light: "Light", dark: "Dark" };

export const ACCENTS = {
    Teal: "#2fa084",
    Blue: "#3f86d9",
    Violet: "#8a6fe0",
    Pink: "#d45c94",
    Red: "#d2574f",
    Orange: "#d9803a",
    Yellow: "#c9a227",
    Grey: "#8b8f8d"
};

export const FONTS = {
    system: { name: "System", css: '"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif' },
    humanist: { name: "Humanist", css: 'Candara, Optima, "Noto Sans", sans-serif' },
    serif: { name: "Serif", css: "Charter, Georgia, Cambria, serif" },
    mono: { name: "Monospace", css: '"Cascadia Code", Consolas, monospace' },
    custom: { name: "Another installed font", css: "" }
};

/** Behind the chat. */
export const BACKDROPS = {
    none: "Empty",
    glow: "Glow",
    dots: "Dots",
    grid: "Grid",
    lines: "Lines",
    weave: "Weave",
    rings: "Rings",
    scales: "Scales"
};

const ANY = { ...THEMES, own: true };

export const CONTRASTS = { soft: "Soft", normal: "Normal", high: "High" };
export const DENSITIES = { compact: "Compact", normal: "Normal", roomy: "Roomy" };
export const MESSAGES = { bubbles: "Bubbles", plain: "Plain" };
/** How your own messages look when they are not bubbles. */
export const PLAIN_SIDES = { left: "Left", right: "Right" };
export const PLAIN_LOOKS = { tint: "Soft glow", line: "Accent bar", card: "Card", none: "Text only" };
export const THINKING = { box: "Small box", open: "Fully open", title: "Title only" };
export const STEPS_SHOWN = { grouped: "On one line", shown: "One by one" };
export const JUMP_LIMITS = { count: "A fixed number", window: "As many as fit" };
export const SEND_KEYS = { enter: "Enter", ctrl: "Ctrl+Enter" };

export interface Appearance {
    mode: keyof typeof MODES;
    theme: AnyTheme;
    /** Used when it is dark. Empty: the same one. */
    darkTheme: AnyTheme | "";
    own: Own;
    /** Colours the user keeps to choose from. */
    colours: string[];
    backdrop: keyof typeof BACKDROPS;
    /** Light behind the chat that goes after the mouse. */
    follow: boolean;
    /** The accent goes round the wheel in these colours. Empty: it stays. */
    rainbow: keyof typeof RAINBOWS | "";
    /** 0 to 100, see roundOf. */
    rainbowSpeed: number;
    codeTheme: ThemeId | "";
    /** Empty uses the theme's own. */
    accent: string;
    contrast: keyof typeof CONTRASTS;
    font: keyof typeof FONTS;
    fontName: string;
    codeFont: string;
    size: number;
    density: keyof typeof DENSITIES;
    width: number;
    radius: number;
    messages: keyof typeof MESSAGES;
    plainSide: keyof typeof PLAIN_SIDES;
    plainLook: keyof typeof PLAIN_LOOKS;
    /** Room above and below, in px. */
    plainSpace: number;
    plainName: boolean;
    thinking: keyof typeof THINKING;
    steps: keyof typeof STEPS_SHOWN;
    showModel: boolean;
    wrapCode: boolean;
    showStats: boolean;
    groupChats: boolean;
    composer: keyof typeof COMPOSERS;
    composerWidth: string;
    sidebar: number;
    sendKey: keyof typeof SEND_KEYS;
    /** Longer pasted text becomes a file. 0 turns that off. */
    pasteLimit: number;
    motion: boolean;
    /** Marks beside the chat to jump between messages. */
    jumpMarks: boolean;
    jumpLimit: keyof typeof JUMP_LIMITS;
    jumpCount: number;
    css: string;
}

const HEX = /^#[0-9a-f]{6}$/i;

const readSide = (value: unknown, dark: boolean): OwnSide =>
    sideOf("ember", dark).map((c, i) =>
        Array.isArray(value) && HEX.test(String(value[i])) ? String(value[i]) : c
    ) as OwnSide;

/** The saved settings can be from another version, so each value is checked. */
export function readAppearance(saved: unknown): Appearance {
    const s = (typeof saved === "object" && saved ? saved : {}) as Record<string, unknown>;
    const on = (key: string, fallback = true) => (typeof s[key] === "boolean" ? (s[key] as boolean) : fallback);

    return {
        mode: pick(s.mode, MODES, "system"),
        theme: pick(s.theme ?? OLD[String(s.palette)] ?? s.palette, ANY, "ember") as AnyTheme,
        darkTheme: s.darkTheme ? (pick(s.darkTheme, ANY, "ember") as AnyTheme) : "",
        own: {
            light: readSide((s.own as Own | undefined)?.light, false),
            dark: readSide((s.own as Own | undefined)?.dark, true)
        },
        colours: [
            ...new Set(
                Array.isArray(s.colours)
                    ? s.colours.filter((c) => HEX.test(String(c))).map((c) => String(c).toLowerCase())
                    : []
            )
        ].slice(0, 40),
        backdrop: pick(s.backdrop, BACKDROPS, "none"),
        codeTheme: s.codeTheme ? pick(s.codeTheme, THEMES, "ember") : "",
        accent: HEX.test(String(s.accent)) && (s.theme || s.accent !== ACCENTS.Teal) ? String(s.accent) : "",
        follow: on("follow", false),
        rainbow: s.rainbow ? pick(s.rainbow, RAINBOWS, "classic") : "",
        rainbowSpeed: number(s.rainbowSpeed, 0, 100, 40),
        contrast: pick<keyof typeof LEVELS>(s.contrast, CONTRASTS, "normal"),
        font: pick(s.font, FONTS, "system"),
        fontName: text(s.fontName, 100),
        codeFont: text(s.codeFont, 100),
        size: number(s.size, 12, 22, 15),
        density: pick(s.density, DENSITIES, "normal"),
        width: number(s.width, 560, FULL_WIDTH, 820),
        radius: number(s.radius, 0, 24, 10),
        messages: pick(s.messages, MESSAGES, "bubbles"),
        plainSide: pick(s.plainSide, PLAIN_SIDES, "left"),
        plainLook: pick(s.plainLook, PLAIN_LOOKS, "tint"),
        plainSpace: number(s.plainSpace, 0, 60, 16),
        plainName: on("plainName", false),
        thinking: pick(s.thinking, THINKING, "box"),
        steps: pick(s.steps, STEPS_SHOWN, "grouped"),
        showModel: on("showModel"),
        wrapCode: on("wrapCode"),
        showStats: on("showStats"),
        groupChats: on("groupChats"),
        composer: pick(s.composer, COMPOSERS, "box"),
        composerWidth: pick(s.composerWidth, COMPOSER_WIDTHS, "chat"),
        sidebar: number(s.sidebar, 200, 480, 270),
        sendKey: pick(s.sendKey, SEND_KEYS, "enter"),
        pasteLimit: number(s.pasteLimit, 0, 400_000, 4000),
        motion: on("motion"),
        jumpMarks: on("jumpMarks"),
        jumpLimit: pick(s.jumpLimit, JUMP_LIMITS, "count"),
        jumpCount: number(s.jumpCount, 6, 100, 24),
        css: text(s.css, 100_000)
    };
}

/** Everything that changes how tall a message is. */
export const layoutOf = (a: Appearance) =>
    [
        a.font,
        a.fontName,
        a.codeFont,
        a.size,
        a.density,
        a.width,
        a.messages,
        a.plainSide,
        a.plainLook,
        a.plainSpace,
        a.plainName,
        a.thinking,
        a.steps,
        a.showModel,
        a.showStats,
        a.wrapCode,
        a.css
    ].join("|");

/** What belongs to each section of the settings, for "Restore defaults". */
export const SECTION_KEYS = {
    "Colours and theme": [
        "mode",
        "theme",
        "darkTheme",
        "own",
        "accent",
        "rainbow",
        "rainbowSpeed",
        "codeTheme",
        "contrast",
        "backdrop",
        "follow"
    ],
    "Fonts and text": ["font", "fontName", "codeFont", "size"],
    "Size and layout": ["width", "composerWidth", "composer", "sidebar", "radius", "density", "groupChats"],
    "Message display": [
        "messages",
        "plainLook",
        "plainSide",
        "plainSpace",
        "plainName",
        "showModel",
        "showStats",
        "wrapCode",
        "sendKey",
        "pasteLimit",
        "motion",
        "jumpMarks",
        "jumpLimit",
        "jumpCount"
    ],
    "Custom styles": ["css"]
} satisfies Record<string, (keyof Appearance)[]>;

export type LookSection = keyof typeof SECTION_KEYS;

export function restored(look: Appearance, section: LookSection): Appearance {
    const original = readAppearance(null);

    return { ...look, ...Object.fromEntries(SECTION_KEYS[section].map((key) => [key, original[key]])) };
}

// oxlint-disable-next-line no-control-regex -- control characters are what it takes out
export const quoted = (name: string) => `"${name.replace(/["\\;{}\x00-\x1f\x7f]/g, "")}"`;
const TOKEN = /^--openui-text-/;

const STEPS: Record<string, number> = {
    "3xs": 0.1,
    "2xs": 0.2,
    xs: 0.4,
    s: 0.6,
    m: 0.8,
    l: 1,
    xl: 1.2,
    "2xl": 1.4,
    "3xl": 1.6
};

/** OpenUI writes the font and size into every text style, so each one is rewritten from its own stylesheet. */
function openuiText(size: number): string {
    const found = new Map<string, string>();

    for (const sheet of document.styleSheets) {
        let rules: CSSRuleList;

        try {
            rules = sheet.cssRules;
        } catch {
            continue;
        }

        for (const rule of rules) {
            if (!(rule instanceof CSSStyleRule) || !rule.selectorText.includes(":root")) {
                continue;
            }

            for (const name of rule.style) {
                const value = TOKEN.test(name) ? rule.style.getPropertyValue(name) : "";

                if (/\d+px\//.test(value) && value.includes("Inter")) {
                    found.set(name, value);
                }
            }
        }
    }

    return [...found]
        .map(
            ([name, value]) =>
                `${name}:${value.replace(/([\d.]+)px/, (_, px: string) => `${(Number(px) * size) / 16}px`).replace(/"Inter"[^;]*/, "var(--font)")}`
        )
        .join(";");
}

function sheet(id: string): HTMLStyleElement {
    let el = document.getElementById(id) as HTMLStyleElement | null;

    if (!el) {
        el = document.createElement("style");
        el.id = id;
        document.head.append(el);
    }

    return el;
}

/** Opening the app at ?safe leaves the user's own CSS out, in case it hid everything. */
const safe = typeof location !== "undefined" && new URLSearchParams(location.search).has("safe");

export function applyAppearance(a: Appearance) {
    const root = document.documentElement;

    if (a.mode === "system") {
        delete root.dataset.openuiTheme;
    } else {
        root.dataset.openuiTheme = a.mode;
    }

    Object.assign(root.dataset, {
        messages: a.messages,
        backdrop: a.backdrop,
        plainSide: a.plainSide,
        plainLook: a.plainLook,
        plainName: a.plainName ? "on" : "off",
        composer: a.composer,
        motion: a.motion ? "on" : "off",
        stats: a.showStats ? "on" : "off"
    });

    const font =
        a.font === "custom" && a.fontName.trim()
            ? `${quoted(a.fontName)}, ${FONTS.system.css}`
            : FONTS[a.font].css || FONTS.system.css;

    const wide = (width: number) => (width >= FULL_WIDTH ? "100%" : `${width}px`);

    const values: Record<string, string> = {
        ...themeValues(a),
        "--font": font,
        "--code-font": `${a.codeFont.trim() ? `${quoted(a.codeFont)}, ` : ""}"Cascadia Code", Consolas, monospace`,
        "--size": `${a.size}px`,
        "--gap": { compact: "0.7", normal: "1", roomy: "1.4" }[a.density],
        "--read": wide(a.width),
        "--write": wide(a.composerWidth === "chat" ? a.width : Number(a.composerWidth)),
        "--radius": `${a.radius}px`,
        "--plain-space": `${a.plainSpace}px`,
        "--sidebar": `${a.sidebar}px`
    };

    const radii = Object.entries(STEPS)
        .map(([step, share]) => `--openui-radius-${step}:${Math.round(a.radius * share)}px`)
        .join(";");

    sheet("appearance").textContent = `:root:root:root{${Object.entries(values)
        .map(([k, v]) => `${k}:${v}`)
        .join(";")};${radii};${openuiText(a.size)}}`;

    sheet("own-css").textContent = safe ? "" : a.css;
    runRainbow(a);
}

/** The colour for what is drawn once, such as charts. */
const drawn = (a: Appearance) => (a.rainbow ? hue(a.rainbow, 210) : a.accent);

export const themeOn = (a: Pick<Appearance, "theme" | "darkTheme">, dark: boolean) => (dark && a.darkTheme) || a.theme;

/** Both sides of the theme at once, so the page follows the system without any script. */
export function themeValues(
    a: Pick<Appearance, "theme" | "darkTheme" | "own" | "codeTheme" | "accent" | "contrast">
): Record<string, string> {
    const [light, dark] = [false, true].map((side) => {
        const id = themeOn(a, side);

        return colours(id, side, a.contrast, a.accent, a.codeTheme || id, a.own);
    });

    return Object.fromEntries(
        Object.entries(light).map(([k, v]) => [`--${k}`, `light-dark(${v}, ${dark[k as keyof typeof dark]})`])
    );
}

/** Whether nothing may move, by this app's setting or the one of the system. */
export const still = (a: Appearance) => !a.motion || matchMedia("(prefers-reduced-motion: reduce)").matches;

export const isDark = (a: Appearance) =>
    a.mode === "system" ? matchMedia("(prefers-color-scheme: dark)").matches : a.mode === "dark";

export const charts = (a: Appearance) => chartColours(themeOn(a, isDark(a)), isDark(a), drawn(a), a.own);

/** The last look is kept in the browser, so the page does not flash while the settings load. */
export function rememberedAppearance(key = "appearance"): Appearance {
    try {
        return readAppearance(
            JSON.parse(localStorage.getItem(key) ?? localStorage.getItem("appearance") ?? "null") ?? {
                mode: localStorage.getItem("theme")
            }
        );
    } catch {
        return readAppearance(null);
    }
}
