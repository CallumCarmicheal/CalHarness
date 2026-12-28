/**
 * Colour themes. Each side is: background, side background, text, accent, then code colours for
 * keyword, string, number, function, type, comment. Everything else on the page is worked out from these.
 * The named ones follow the published colours of those themes.
 */
type Side = [
    bg: string,
    side: string,
    text: string,
    accent: string,
    keyword: string,
    string: string,
    number: string,
    fn: string,
    type: string,
    comment: string
];

const side = (colours: string) => colours.split(" ").map((c) => `#${c}`) as Side;
const theme = (name: string, light: string, dark: string) => ({ name, light: side(light), dark: side(dark) });

export const THEMES = {
    ember: theme(
        "Ember",
        "fbf8f2 f3eee4 2b2620 b0591f a8501a 5d7220 8a6410 1f7a6d 7c4f96 8c8271",
        "100f0d 0b0a09 e8dfcf d98a4f e2925c a9bd6f d9b25f 6fb8ad c7a5d8 857b6b"
    ),
    graphite: theme(
        "Graphite",
        "fcfcfc f3f3f3 1c1c1c 147a62 9a3fa5 3d7a2a a05a08 1f62b0 14756b 7a7a7a",
        "212121 1a1a1a ececec 4dbb9d d08fd6 9ccc8a e0b070 7fb4ea 6fc7bd 8a8a8a"
    ),
    black: theme(
        "Black",
        "ffffff f5f5f5 111111 147a62 9a3fa5 3d7a2a a05a08 1f62b0 14756b 7a7a7a",
        "000000 000000 ededed 4dbb9d d08fd6 9ccc8a e0b070 7fb4ea 6fc7bd 8a8a8a"
    ),
    claude: theme(
        "Claude",
        "faf9f5 f0eee6 1f1e1d c6613f b04f2c 4f7038 8a5f14 2f6a9a 7a4f95 83827d",
        "262624 1f1e1d f5f4ed d97757 e08b6d a9c08f d9b47c 8fb8d9 c5a6d6 91908a"
    ),
    codex: theme(
        "Codex",
        "ffffff f7f7f7 0d0d0d 0169cc b5267b 1a7f4b a05a08 0169cc 7a3fc0 7a7a7a",
        "181818 111111 f0f0f0 339cff f28bc4 7fd6a0 f0b469 6fb7ff c39bf5 8a8a8a"
    ),
    github: theme(
        "GitHub",
        "ffffff f6f8fa 1f2328 0969da cf222e 0a3069 0550ae 8250df 953800 59636e",
        "0d1117 010409 e6edf3 2f81f7 ff7b72 a5d6ff 79c0ff d2a8ff ffa657 8b949e"
    ),
    vscode: theme(
        "VS Code",
        "ffffff f8f8f8 3b3b3b 005fb8 0000ff a31515 098658 795e26 267f99 008000",
        "1f1f1f 181818 cccccc 0078d4 569cd6 ce9178 b5cea8 dcdcaa 4ec9b0 6a9955"
    ),
    ayu: theme(
        "Ayu",
        "fcfcfc f3f4f5 5c6166 f29718 fa8d3e 86b300 a37acc f2ae49 399ee6 8a9199",
        "0b0e14 07090d bfbdb6 e6b450 ff8f40 aad94c d2a6ff ffb454 59c2ff 6c7380"
    ),
    mirage: theme(
        "Ayu Mirage",
        "fcfcfc f3f4f5 5c6166 f29718 fa8d3e 86b300 a37acc f2ae49 399ee6 8a9199",
        "1f2430 1a1f29 cccac2 ffcc66 ffad66 d5ff80 dfbfff ffd173 73d0ff 6e7c8f"
    ),
    onedark: theme(
        "One",
        "fafafa eaeaeb 383a42 4078f2 a626a4 50a14f 986801 4078f2 c18401 a0a1a7",
        "282c34 21252b abb2bf 61afef c678dd 98c379 d19a66 61afef e5c07b 7f848e"
    ),
    dracula: theme(
        "Dracula",
        "fffbeb f5f0dc 1f1f1f 644ac9 a3144d 846e15 644ac9 14710a 036a96 6c664b",
        "282a36 21222c f8f8f2 bd93f9 ff79c6 f1fa8c bd93f9 50fa7b 8be9fd 6272a4"
    ),
    nord: theme(
        "Nord",
        "eceff4 e5e9f0 2e3440 5e81ac 3b6ea5 5a7d3a 8b5a85 2f7f95 38807d 6b7890",
        "2e3440 272c36 e5e9f0 88c0d0 81a1c1 a3be8c b48ead 88c0d0 8fbcbb 7b88a1"
    ),
    catppuccin: theme(
        "Catppuccin",
        "eff1f5 e6e9ef 4c4f69 8839ef 8839ef 40a02b fe640b 1e66f5 df8e1d 7c7f93",
        "1e1e2e 181825 cdd6f4 cba6f7 cba6f7 a6e3a1 fab387 89b4fa f9e2af 9399b2"
    ),
    tokyo: theme(
        "Tokyo Night",
        "e1e2e7 d5d6db 343b58 2e7de9 9854f1 587539 b15c00 2e7de9 007197 848cb5",
        "1a1b26 16161e c0caf5 7aa2f7 bb9af7 9ece6a ff9e64 7aa2f7 2ac3de 565f89"
    ),
    gruvbox: theme(
        "Gruvbox",
        "fbf1c7 f2e5bc 3c3836 af3a03 9d0006 79740e 8f3f71 427b58 b57614 7c6f64",
        "282828 1d2021 ebdbb2 fe8019 fb4934 b8bb26 d3869b 8ec07c fabd2f 928374"
    ),
    solarized: theme(
        "Solarized",
        "fdf6e3 eee8d5 475b62 268bd2 859900 2aa198 d33682 268bd2 b58900 93a1a1",
        "002b36 00212b a9b7b7 268bd2 859900 2aa198 d33682 268bd2 b58900 657b83"
    ),
    rosepine: theme(
        "Rosé Pine",
        "faf4ed f2e9e1 575279 b4637a 907aa9 ea9d34 d7827e 286983 56949f 9893a5",
        "191724 14121e e0def4 ebbcba c4a7e7 f6c177 ebbcba 9ccfd8 31748f 6e6a86"
    ),
    everforest: theme(
        "Everforest",
        "fdf6e3 f4f0d9 5c6a72 8da101 f85552 8da101 df69ba 35a77c dfa000 939f91",
        "2d353b 232a2e d3c6aa a7c080 e67e80 a7c080 d699b6 83c092 dbbc7f 859289"
    ),
    monokai: theme(
        "Monokai",
        "fafaf5 f0f0e8 2c2c26 5f8a00 c2185b 8a7a12 7044c4 4f7d00 13788c 80806e",
        "272822 1e1f1c f8f8f2 a6e22e f92672 e6db74 ae81ff a6e22e 66d9ef 88846f"
    ),
    kanagawa: theme(
        "Kanagawa",
        "f2ecbc e7dba0 545464 4d699b 624c83 6f894e b35b79 4d699b 597b75 8a8980",
        "1f1f28 16161d dcd7ba 7e9cd8 957fb8 98bb6c d27e99 7e9cd8 7aa89f 727169"
    ),
    nightowl: theme(
        "Night Owl",
        "fbfbfb f0f0f0 403f53 2aa298 994cc3 c96765 aa0982 4876d6 0c969b 989fb1",
        "011627 01111d d6deeb 7fdbca c792ea ecc48d f78c6c 82aaff ffcb8b 637777"
    ),
    material: theme(
        "Material",
        "fafafa eeeeee 455a64 6182b8 7c4dff 6f9a3c f76d47 6182b8 39adb5 90a4ae",
        "292d3e 242837 d0d4e8 c792ea c792ea c3e88d f78c6c 82aaff ffcb6b 676e95"
    ),
    synthwave: theme(
        "Synthwave",
        "fdf4ff f5e6fa 3a2450 c2259c b0209a 8f6400 c04a10 0a7f94 7a3fd0 8a7a9c",
        "262335 1e1a2b f4eefc ff7edb fede5d ff8b39 f97e72 36f9f6 fe4450 848bbd"
    ),
    flexoki: theme(
        "Flexoki",
        "fffcf0 f2f0e5 100f0f 24837b 66800b 24837b 5e409d bc5215 205ea6 878580",
        "100f0f 1c1b1a cecdc3 3aa99f 879a39 3aa99f 8b7ec8 da702c 4385be 878580"
    ),
    carbon: theme(
        "Carbon",
        "ffffff f4f4f4 161616 0f62fe a2191f 198038 8a3ffc 0f62fe 007d79 6f6f6f",
        "161616 0f0f0f f2f4f8 78a9ff ee5396 42be65 be95ff 82cfff 3ddbd9 6f6f6f"
    ),
    vesper: theme(
        "Vesper",
        "fdfaf5 f4efe6 211d18 b4621a b4621a 2c7d68 a5471c 9a6a1c 3a6f8a 8b857b",
        "101010 0a0a0a ececec ffc799 c8c8c8 99ffe4 ffc799 ffc799 a0c8e0 8b8b8b"
    ),
    ocean: theme(
        "Ocean",
        "f3f9fc e4f0f6 12303f 0b7fa5 0b6f9a 1f7f5c b3591c 2563b0 6a4fae 6f8894",
        "071a24 05131b d3e6ee 38bdd8 5cc3f0 7fd8a8 f3b27a 86b5ff c3a8f5 64808d"
    ),
    forest: theme(
        "Forest",
        "f5f8f1 e7eee0 1f2d20 3b7a3f 2f6f4a 6f7a16 a5601a 1f7470 7a5a2a 7c8a78",
        "0f1711 0b110d d6e2d2 7cc47f 8fcf9b d3d27a e6a96b 7ccabf d9b98a 72826f"
    ),
    sakura: theme(
        "Sakura",
        "fff6f8 fce8ee 40252e c8456f b8325f 5f7d2a b35a18 7a4bb0 26788a 9a7d87",
        "1d1418 160f12 f2dfe5 f58bab f58bab b7d08a f2b683 c9a6f2 86cfdc 8d717b"
    ),
    lavender: theme(
        "Lavender",
        "f9f7ff eeeafb 2b2544 6d4fd0 6d4fd0 2f7f5f b0541f 2b68c4 a03c8c 8a83a3",
        "16131f 110e18 e3def4 a994ff b79cff 9fd8ae f0b27c 8cbcff f09bd2 7a738f"
    ),
    coffee: theme(
        "Coffee",
        "f7f1e8 ebe1d2 35271c 8b5a2b 8b4a24 5f7328 a0601a 2f6d72 7c4a6a 8f7f6c",
        "1c1612 15100d e8dccb d2a06d d99a66 b0bf78 e2b56c 86bdb6 cfa0ba 87786a"
    )
};

export type ThemeId = keyof typeof THEMES;
/** Colours the user picked: background, side background, text and accent. */
export type OwnSide = [bg: string, side: string, text: string, accent: string];

export interface Own {
    light: OwnSide;
    dark: OwnSide;
}

/** A theme's name, or "own" for the user's. */
export type AnyTheme = ThemeId | "own";
export const nameOfTheme = (id: AnyTheme) => (id === "own" ? "Your own" : THEMES[id].name);

export const sideOf = (id: AnyTheme, dark: boolean): OwnSide =>
    id === "own" ? sideOf("ember", dark) : (THEMES[id][dark ? "dark" : "light"].slice(0, 4) as OwnSide);

/** Palettes of the version before this one. */
export const OLD: Record<string, ThemeId> = { slate: "nord", midnight: "tokyo", mocha: "claude", plum: "rosepine" };

const channels = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

export function mix(a: string, b: string, share: number): string {
    const [x, y] = [channels(a), channels(b)];

    return `#${x
        .map((v, i) =>
            Math.round(v + (y[i] - v) * share)
                .toString(16)
                .padStart(2, "0")
        )
        .join("")}`;
}

function luminance(hex: string): number {
    const [r, g, b] = channels(hex).map((v) =>
        v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4
    );

    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
    const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p);

    return (x + 0.05) / (y + 0.05);
}

/** Moves a colour away from the background until it can be read there. */
function readable(colour: string, on: string, wanted: number): string {
    const end = luminance(on) < 0.18 ? "#ffffff" : "#000000";
    let out = colour;

    for (let share = 0.05; contrast(out, on) < wanted && share <= 1; share += 0.05) {
        out = mix(colour, end, share);
    }

    return out;
}

export const LEVELS = {
    soft: { line: 0.09, muted: 0.42, text: 0.1 },
    normal: { line: 0.14, muted: 0.34, text: 0 },
    high: { line: 0.28, muted: 0.2, text: 0 }
};

/** Every colour the page uses, for one side of a theme. */
export function colours(
    id: AnyTheme,
    asked: boolean,
    level: keyof typeof LEVELS,
    accent = "",
    code: AnyTheme = id,
    mine?: Own
) {
    const [bg, sideBg, ink, own] = id === "own" && mine ? mine[asked ? "dark" : "light"] : sideOf(id, asked);
    // The user can also pick a bright background for the dark side.
    const dark = id === "own" ? luminance(bg) < 0.18 : asked;
    const { line, muted, text } = LEVELS[level];
    const picked = accent || own;
    const hover = mix(bg, ink, dark ? 0.09 : 0.07);
    const bubble = mix(mix(bg, ink, dark ? 0.02 : 0.04), picked, dark ? 0.14 : 0.1);
    // The surface that is closest to the text decides how strong the text must be.
    const surfaces = [hover, sideBg, bubble].sort((a, b) => luminance(a) - luminance(b));
    const worst = surfaces[dark ? 2 : 0];

    const main = readable(
        level === "high" ? mix(ink, dark ? "#ffffff" : "#000000", 0.6) : mix(ink, bg, text),
        worst,
        7
    );

    const strong = readable(picked, worst, 4.5);

    const syntax = THEMES[code === "own" ? "ember" : code][dark ? "dark" : "light"]
        .slice(4)
        .map((c) => readable(c, sideBg, 4.5));

    return {
        bg,
        side: sideBg,
        raised: dark ? mix(bg, ink, 0.05) : mix(bg, "#ffffff", 0.7),
        hover,
        bubble,
        line: mix(bg, ink, line),
        text: main,
        muted: readable(mix(main, bg, muted), worst, 4.5),
        accent: strong,
        "on-accent": contrast(strong, "#ffffff") >= 4.5 ? "#ffffff" : "#14120f",
        danger: readable(dark ? "#e8746c" : "#b3322c", worst, 4.5),
        warn: mix(bg, "#dfa000", dark ? 0.16 : 0.13),
        k: syntax[0],
        s: syntax[1],
        n: syntax[2],
        f: syntax[3],
        t: syntax[4],
        c: syntax[5]
    };
}

/** For charts. OpenUI starts from the middle of the list, so the two that differ most are there. */
export function chartColours(id: AnyTheme, dark: boolean, accent = "", mine?: Own): string[] {
    const c = colours(id, dark, "normal", accent, id, mine);

    return [...new Set([c.n, c.t, c.accent, c.s, c.f, c.k])];
}
