/** Everything on the Appearance page, and how it reaches the page's styles. */

const pick = <T extends string>(value: unknown, options: Record<T, unknown>, fallback: T): T =>
  (typeof value === "string" && Object.hasOwn(options, value) ? value as T : fallback);
const number = (value: unknown, min: number, max: number, fallback: number) =>
  (typeof value === "number" && Number.isFinite(value) ? Math.min(max, Math.max(min, value)) : fallback);
const text = (value: unknown, limit: number) => (typeof value === "string" ? value.slice(0, limit) : "");

export const MODES = { system: "Match system", light: "Light", dark: "Dark" };
/** Hue and strength of the tint in the greys, and how light the dark background is. */
export const PALETTES = {
  graphite: { name: "Graphite", hue: 0, tint: 0, dark: 0.248 },
  forest: { name: "Forest", hue: 170, tint: 0.01, dark: 0.212 },
  slate: { name: "Slate", hue: 255, tint: 0.018, dark: 0.24 },
  midnight: { name: "Midnight", hue: 268, tint: 0.036, dark: 0.19 },
  mocha: { name: "Mocha", hue: 55, tint: 0.014, dark: 0.236 },
  plum: { name: "Plum", hue: 330, tint: 0.022, dark: 0.23 },
  black: { name: "Black", hue: 0, tint: 0, dark: 0 },
};
export const ACCENTS = { Teal: "#2fa084", Blue: "#3f86d9", Violet: "#8a6fe0", Pink: "#d45c94", Red: "#d2574f", Orange: "#d9803a", Yellow: "#c9a227", Grey: "#8b8f8d" };
export const FONTS = {
  system: { name: "System", css: '"Segoe UI Variable Text", "Segoe UI", system-ui, sans-serif' },
  humanist: { name: "Humanist", css: 'Candara, Optima, "Noto Sans", sans-serif' },
  serif: { name: "Serif", css: 'Charter, Georgia, Cambria, serif' },
  mono: { name: "Monospace", css: '"Cascadia Code", Consolas, monospace' },
  custom: { name: "Another installed font", css: "" },
};
export const CONTRASTS = { soft: "Soft", normal: "Normal", high: "High" };
export const DENSITIES = { compact: "Compact", normal: "Normal", roomy: "Roomy" };
export const MESSAGES = { bubbles: "Bubbles", plain: "Plain" };
export const THINKING = { box: "Small box", open: "Fully open", title: "Title only" };
export const SEND_KEYS = { enter: "Enter", ctrl: "Ctrl+Enter" };

export type Appearance = {
  mode: keyof typeof MODES; palette: keyof typeof PALETTES; accent: string; contrast: keyof typeof CONTRASTS;
  font: keyof typeof FONTS; fontName: string; codeFont: string; size: number; density: keyof typeof DENSITIES; width: number; radius: number;
  messages: keyof typeof MESSAGES; thinking: keyof typeof THINKING; showModel: boolean; showStats: boolean; groupChats: boolean;
  sidebar: number; sendKey: keyof typeof SEND_KEYS; motion: boolean; css: string;
};
export const FULL_WIDTH = 1800;

/** The saved settings can be from another version, so each value is checked. */
export function readAppearance(saved: unknown): Appearance {
  const s = (typeof saved === "object" && saved ? saved : {}) as Record<string, unknown>;
  const on = (key: string, fallback = true) => (typeof s[key] === "boolean" ? s[key] as boolean : fallback);
  return {
    mode: pick(s.mode, MODES, "system"), palette: pick(s.palette, PALETTES, "graphite"),
    accent: /^#[0-9a-f]{6}$/i.test(String(s.accent)) ? String(s.accent) : ACCENTS.Teal,
    contrast: pick(s.contrast, CONTRASTS, "normal"),
    font: pick(s.font, FONTS, "system"), fontName: text(s.fontName, 100), codeFont: text(s.codeFont, 100),
    size: number(s.size, 12, 22, 15), density: pick(s.density, DENSITIES, "normal"),
    width: number(s.width, 560, FULL_WIDTH, 820), radius: number(s.radius, 0, 24, 10),
    messages: pick(s.messages, MESSAGES, "bubbles"), thinking: pick(s.thinking, THINKING, "box"),
    showModel: on("showModel"), showStats: on("showStats"), groupChats: on("groupChats"),
    sidebar: number(s.sidebar, 200, 480, 270), sendKey: pick(s.sendKey, SEND_KEYS, "enter"), motion: on("motion"), css: text(s.css, 100_000),
  };
}

const quoted = (name: string) => `"${name.replace(/["\\\n;{}]/g, "")}"`;
const TOKEN = /^--openui-text-/;
const STEPS: Record<string, number> = { "3xs": 0.1, "2xs": 0.2, xs: 0.4, s: 0.6, m: 0.8, l: 1, xl: 1.2, "2xl": 1.4, "3xl": 1.6 };

/** OpenUI writes the font and size into every text style, so each one is rewritten from its own stylesheet. */
function openuiText(size: number): string {
  const found = new Map<string, string>();
  for (const sheet of document.styleSheets) {
    let rules: CSSRuleList;
    try { rules = sheet.cssRules; } catch { continue; }
    for (const rule of rules) {
      if (!(rule instanceof CSSStyleRule) || !rule.selectorText.includes(":root")) continue;
      for (const name of rule.style) {
        const value = TOKEN.test(name) ? rule.style.getPropertyValue(name) : "";
        if (/\d+px\//.test(value) && value.includes("Inter")) found.set(name, value);
      }
    }
  }
  return [...found].map(([name, value]) =>
    `${name}:${value.replace(/([\d.]+)px/, (_, px: string) => `${(Number(px) * size) / 16}px`).replace(/"Inter"[^;]*/, "var(--font)")}`).join(";");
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
const safe = new URLSearchParams(location.search).has("safe");

export function applyAppearance(a: Appearance) {
  const root = document.documentElement;
  const { hue, tint, dark } = PALETTES[a.palette];
  if (a.mode === "system") delete root.dataset.openuiTheme;
  else root.dataset.openuiTheme = a.mode;
  Object.assign(root.dataset, { contrast: a.contrast, messages: a.messages, motion: a.motion ? "on" : "off", stats: a.showStats ? "on" : "off" });
  const font = a.font === "custom" && a.fontName.trim() ? `${quoted(a.fontName)}, ${FONTS.system.css}` : FONTS[a.font].css || FONTS.system.css;
  const values: Record<string, string> = {
    "--hue": `${hue}`, "--tint": `${tint}`, "--dark": `${dark}`, "--pick": a.accent, "--font": font,
    "--code-font": `${a.codeFont.trim() ? `${quoted(a.codeFont)}, ` : ""}"Cascadia Code", Consolas, monospace`,
    "--size": `${a.size}px`, "--gap": { compact: "0.7", normal: "1", roomy: "1.4" }[a.density],
    "--read": a.width >= FULL_WIDTH ? "100%" : `${a.width}px`, "--radius": `${a.radius}px`, "--sidebar": `${a.sidebar}px`,
  };
  const radii = Object.entries(STEPS).map(([step, share]) => `--openui-radius-${step}:${Math.round(a.radius * share)}px`).join(";");
  sheet("appearance").textContent =
    `:root:root:root{${Object.entries(values).map(([k, v]) => `${k}:${v}`).join(";")};${radii};${openuiText(a.size)}}`;
  sheet("own-css").textContent = safe ? "" : a.css;
}

/** The last look is kept in the browser, so the page does not flash while the settings load. */
export function rememberedAppearance(): Appearance {
  try {
    return readAppearance(JSON.parse(localStorage.getItem("appearance") ?? "null") ?? { mode: localStorage.getItem("theme") });
  } catch {
    return readAppearance(null);
  }
}
