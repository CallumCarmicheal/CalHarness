"""The colours of the page, for the terminal. THEMES is a copy of the list in web/src/themes.ts, and tests/test_tui.py compares them."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from textual.theme import Theme

# Name, then the light and the dark side: background, side background, text, accent, and the code colours for keyword, string, number, function, type, comment.
THEMES: dict[str, tuple[str, str, str]] = {
    "ember": (
        "Ember",
        "fbf8f2 f3eee4 2b2620 b0591f a8501a 5d7220 8a6410 1f7a6d 7c4f96 8c8271",
        "100f0d 0b0a09 e8dfcf d98a4f e2925c a9bd6f d9b25f 6fb8ad c7a5d8 857b6b",
    ),
    "graphite": (
        "Graphite",
        "fcfcfc f3f3f3 1c1c1c 147a62 9a3fa5 3d7a2a a05a08 1f62b0 14756b 7a7a7a",
        "212121 1a1a1a ececec 4dbb9d d08fd6 9ccc8a e0b070 7fb4ea 6fc7bd 8a8a8a",
    ),
    "black": (
        "Black",
        "ffffff f5f5f5 111111 147a62 9a3fa5 3d7a2a a05a08 1f62b0 14756b 7a7a7a",
        "000000 000000 ededed 4dbb9d d08fd6 9ccc8a e0b070 7fb4ea 6fc7bd 8a8a8a",
    ),
    "claude": (
        "Claude",
        "faf9f5 f0eee6 1f1e1d c6613f b04f2c 4f7038 8a5f14 2f6a9a 7a4f95 83827d",
        "262624 1f1e1d f5f4ed d97757 e08b6d a9c08f d9b47c 8fb8d9 c5a6d6 91908a",
    ),
    "codex": (
        "Codex",
        "ffffff f7f7f7 0d0d0d 0169cc b5267b 1a7f4b a05a08 0169cc 7a3fc0 7a7a7a",
        "181818 111111 f0f0f0 339cff f28bc4 7fd6a0 f0b469 6fb7ff c39bf5 8a8a8a",
    ),
    "github": (
        "GitHub",
        "ffffff f6f8fa 1f2328 0969da cf222e 0a3069 0550ae 8250df 953800 59636e",
        "0d1117 010409 e6edf3 2f81f7 ff7b72 a5d6ff 79c0ff d2a8ff ffa657 8b949e",
    ),
    "vscode": (
        "VS Code",
        "ffffff f8f8f8 3b3b3b 005fb8 0000ff a31515 098658 795e26 267f99 008000",
        "1f1f1f 181818 cccccc 0078d4 569cd6 ce9178 b5cea8 dcdcaa 4ec9b0 6a9955",
    ),
    "ayu": (
        "Ayu",
        "fcfcfc f3f4f5 5c6166 f29718 fa8d3e 86b300 a37acc f2ae49 399ee6 8a9199",
        "0b0e14 07090d bfbdb6 e6b450 ff8f40 aad94c d2a6ff ffb454 59c2ff 6c7380",
    ),
    "mirage": (
        "Ayu Mirage",
        "fcfcfc f3f4f5 5c6166 f29718 fa8d3e 86b300 a37acc f2ae49 399ee6 8a9199",
        "1f2430 1a1f29 cccac2 ffcc66 ffad66 d5ff80 dfbfff ffd173 73d0ff 6e7c8f",
    ),
    "onedark": (
        "One",
        "fafafa eaeaeb 383a42 4078f2 a626a4 50a14f 986801 4078f2 c18401 a0a1a7",
        "282c34 21252b abb2bf 61afef c678dd 98c379 d19a66 61afef e5c07b 7f848e",
    ),
    "dracula": (
        "Dracula",
        "fffbeb f5f0dc 1f1f1f 644ac9 a3144d 846e15 644ac9 14710a 036a96 6c664b",
        "282a36 21222c f8f8f2 bd93f9 ff79c6 f1fa8c bd93f9 50fa7b 8be9fd 6272a4",
    ),
    "nord": (
        "Nord",
        "eceff4 e5e9f0 2e3440 5e81ac 3b6ea5 5a7d3a 8b5a85 2f7f95 38807d 6b7890",
        "2e3440 272c36 e5e9f0 88c0d0 81a1c1 a3be8c b48ead 88c0d0 8fbcbb 7b88a1",
    ),
    "catppuccin": (
        "Catppuccin",
        "eff1f5 e6e9ef 4c4f69 8839ef 8839ef 40a02b fe640b 1e66f5 df8e1d 7c7f93",
        "1e1e2e 181825 cdd6f4 cba6f7 cba6f7 a6e3a1 fab387 89b4fa f9e2af 9399b2",
    ),
    "tokyo": (
        "Tokyo Night",
        "e1e2e7 d5d6db 343b58 2e7de9 9854f1 587539 b15c00 2e7de9 007197 848cb5",
        "1a1b26 16161e c0caf5 7aa2f7 bb9af7 9ece6a ff9e64 7aa2f7 2ac3de 565f89",
    ),
    "gruvbox": (
        "Gruvbox",
        "fbf1c7 f2e5bc 3c3836 af3a03 9d0006 79740e 8f3f71 427b58 b57614 7c6f64",
        "282828 1d2021 ebdbb2 fe8019 fb4934 b8bb26 d3869b 8ec07c fabd2f 928374",
    ),
    "solarized": (
        "Solarized",
        "fdf6e3 eee8d5 475b62 268bd2 859900 2aa198 d33682 268bd2 b58900 93a1a1",
        "002b36 00212b a9b7b7 268bd2 859900 2aa198 d33682 268bd2 b58900 657b83",
    ),
    "rosepine": (
        "Rosé Pine",
        "faf4ed f2e9e1 575279 b4637a 907aa9 ea9d34 d7827e 286983 56949f 9893a5",
        "191724 14121e e0def4 ebbcba c4a7e7 f6c177 ebbcba 9ccfd8 31748f 6e6a86",
    ),
    "everforest": (
        "Everforest",
        "fdf6e3 f4f0d9 5c6a72 8da101 f85552 8da101 df69ba 35a77c dfa000 939f91",
        "2d353b 232a2e d3c6aa a7c080 e67e80 a7c080 d699b6 83c092 dbbc7f 859289",
    ),
    "monokai": (
        "Monokai",
        "fafaf5 f0f0e8 2c2c26 5f8a00 c2185b 8a7a12 7044c4 4f7d00 13788c 80806e",
        "272822 1e1f1c f8f8f2 a6e22e f92672 e6db74 ae81ff a6e22e 66d9ef 88846f",
    ),
    "kanagawa": (
        "Kanagawa",
        "f2ecbc e7dba0 545464 4d699b 624c83 6f894e b35b79 4d699b 597b75 8a8980",
        "1f1f28 16161d dcd7ba 7e9cd8 957fb8 98bb6c d27e99 7e9cd8 7aa89f 727169",
    ),
    "nightowl": (
        "Night Owl",
        "fbfbfb f0f0f0 403f53 2aa298 994cc3 c96765 aa0982 4876d6 0c969b 989fb1",
        "011627 01111d d6deeb 7fdbca c792ea ecc48d f78c6c 82aaff ffcb8b 637777",
    ),
    "material": (
        "Material",
        "fafafa eeeeee 455a64 6182b8 7c4dff 6f9a3c f76d47 6182b8 39adb5 90a4ae",
        "292d3e 242837 d0d4e8 c792ea c792ea c3e88d f78c6c 82aaff ffcb6b 676e95",
    ),
    "synthwave": (
        "Synthwave",
        "fdf4ff f5e6fa 3a2450 c2259c b0209a 8f6400 c04a10 0a7f94 7a3fd0 8a7a9c",
        "262335 1e1a2b f4eefc ff7edb fede5d ff8b39 f97e72 36f9f6 fe4450 848bbd",
    ),
    "flexoki": (
        "Flexoki",
        "fffcf0 f2f0e5 100f0f 24837b 66800b 24837b 5e409d bc5215 205ea6 878580",
        "100f0f 1c1b1a cecdc3 3aa99f 879a39 3aa99f 8b7ec8 da702c 4385be 878580",
    ),
    "carbon": (
        "Carbon",
        "ffffff f4f4f4 161616 0f62fe a2191f 198038 8a3ffc 0f62fe 007d79 6f6f6f",
        "161616 0f0f0f f2f4f8 78a9ff ee5396 42be65 be95ff 82cfff 3ddbd9 6f6f6f",
    ),
    "vesper": (
        "Vesper",
        "fdfaf5 f4efe6 211d18 b4621a b4621a 2c7d68 a5471c 9a6a1c 3a6f8a 8b857b",
        "101010 0a0a0a ececec ffc799 c8c8c8 99ffe4 ffc799 ffc799 a0c8e0 8b8b8b",
    ),
    "ocean": (
        "Ocean",
        "f3f9fc e4f0f6 12303f 0b7fa5 0b6f9a 1f7f5c b3591c 2563b0 6a4fae 6f8894",
        "071a24 05131b d3e6ee 38bdd8 5cc3f0 7fd8a8 f3b27a 86b5ff c3a8f5 64808d",
    ),
    "forest": (
        "Forest",
        "f5f8f1 e7eee0 1f2d20 3b7a3f 2f6f4a 6f7a16 a5601a 1f7470 7a5a2a 7c8a78",
        "0f1711 0b110d d6e2d2 7cc47f 8fcf9b d3d27a e6a96b 7ccabf d9b98a 72826f",
    ),
    "sakura": (
        "Sakura",
        "fff6f8 fce8ee 40252e c8456f b8325f 5f7d2a b35a18 7a4bb0 26788a 9a7d87",
        "1d1418 160f12 f2dfe5 f58bab f58bab b7d08a f2b683 c9a6f2 86cfdc 8d717b",
    ),
    "lavender": (
        "Lavender",
        "f9f7ff eeeafb 2b2544 6d4fd0 6d4fd0 2f7f5f b0541f 2b68c4 a03c8c 8a83a3",
        "16131f 110e18 e3def4 a994ff b79cff 9fd8ae f0b27c 8cbcff f09bd2 7a738f",
    ),
    "coffee": (
        "Coffee",
        "f7f1e8 ebe1d2 35271c 8b5a2b 8b4a24 5f7328 a0601a 2f6d72 7c4a6a 8f7f6c",
        "1c1612 15100d e8dccb d2a06d d99a66 b0bf78 e2b56c 86bdb6 cfa0ba 87786a",
    ),
}
OLD = {"slate": "nord", "midnight": "tokyo", "mocha": "claude", "plum": "rosepine"}
LEVELS = {"soft": (0.09, 0.42, 0.1), "normal": (0.14, 0.34, 0.0), "high": (0.28, 0.2, 0.0)}  # Line, muted, text.


def _channels(colour: str) -> list[int]:
    return [int(colour[i : i + 2], 16) for i in (1, 3, 5)]


def mix(a: str, b: str, share: float) -> str:
    return "#" + "".join(f"{int(x + (y - x) * share + 0.5):02x}" for x, y in zip(_channels(a), _channels(b)))


def luminance(colour: str) -> float:
    r, g, b = (v / 255 / 12.92 if v / 255 <= 0.04045 else ((v / 255 + 0.055) / 1.055) ** 2.4 for v in _channels(colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    x, y = sorted((luminance(a), luminance(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def readable(colour: str, on: str, wanted: float) -> str:
    """Moves a colour away from the background until it can be read there."""
    end, out, step = "#ffffff" if luminance(on) < 0.18 else "#000000", colour, 1
    while contrast(out, on) < wanted and step <= 20:
        out = mix(colour, end, step * 0.05)
        step += 1
    return out


def is_colour(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 7
        and value[0] == "#"
        and all(c in "0123456789abcdefABCDEF" for c in value[1:])
    )


def colours(id: str, dark: bool, level: str = "normal", accent: str = "", own: dict | None = None) -> dict[str, str]:
    """The same steps as colours() of the page."""
    known = THEMES.get(id, THEMES["ember"])
    sides = [f"#{c}" for c in known[2 if dark else 1].split()]
    mine = (own or {}).get("dark" if dark else "light") if id == "own" else None
    if isinstance(mine, list):
        sides = [m if is_colour(m) else s for m, s in zip([*mine[:4], *sides[len(mine[:4]) :]], sides)]
        dark = luminance(sides[0]) < 0.18
    bg, side, ink, usual = sides[:4]
    line, muted, text = LEVELS.get(level, LEVELS["normal"])
    picked = accent if is_colour(accent) else usual
    hover = mix(bg, ink, 0.09 if dark else 0.07)
    bubble = mix(mix(bg, ink, 0.02 if dark else 0.04), picked, 0.14 if dark else 0.1)
    worst = sorted((hover, side, bubble), key=luminance)[2 if dark else 0]
    main = readable(
        mix(ink, "#ffffff" if dark else "#000000", 0.6) if level == "high" else mix(ink, bg, text), worst, 7
    )
    return {
        "bg": bg,
        "side": side,
        "raised": mix(bg, ink, 0.05) if dark else mix(bg, "#ffffff", 0.7),
        "hover": hover,
        "bubble": bubble,
        "line": mix(bg, ink, line),
        "text": main,
        "muted": readable(mix(main, bg, muted), worst, 4.5),
        "accent": readable(picked, worst, 4.5),
        "danger": readable("#e8746c" if dark else "#b3322c", worst, 4.5),
        "good": readable("#7fb069" if dark else "#4b7a2f", worst, 4.5),
        **dict(zip("ksnftc", (readable(c, side, 4.5) for c in sides[4:]))),
        "dark": "1" if dark else "",
    }


# The groups of what the model gets, in the order of ContextBreakdown.tsx, so that each has the same colour in both.
GROUPS = [
    "Your messages",
    "Replies",
    "Tool calls and results",
    "Tools",
    "Files",
    "Images",
    "Visual instructions",
    "Your system prompt",
    "App instructions",
    "Plugins",
    "Notes from tool servers",
    "Draft",
    "",
    "Thoughts",
    "Pinned messages",
    "Whole files",
]


def tone(group: str, c: dict[str, str]) -> str:
    if own := {"Compaction": "#d6409f", "System": "#7c8a9e"}.get(group):
        return own
    at = GROUPS.index(group) if group in GROUPS else 0
    return mix(c["bg"], c[("accent", "f", "n", "t", "s", "k")[at % 6]], (1, 0.55, 0.3)[at // 6])


# The options of a prompt mixer, in the order of ui.css of Forge.
BANDS = ("#3b82f6", "#f59e0b", "#a855f7", "#22c55e", "#ec4899", "#06b6d4", "#f97316", "#84cc16")


def band(n: int, c: dict[str, str]) -> tuple[str, str]:
    """The colours of an option: as it always is, and with a background while one is at it."""
    fill = BANDS[n % len(BANDS)]
    worst = sorted((c["hover"], c["side"]), key=luminance)[1 if c["dark"] else 0]
    back = mix(c["bg"], fill, 0.45)
    return readable(fill, worst, 4.5), f"{readable(c['text'], back, 4.5)} on {back}"


def from_account(look: object) -> dict:
    """What the page saved, as far as a terminal can show it. It can be from another version, so everything is checked."""
    s = look if isinstance(look, dict) else {}
    theme = s.get("theme") or OLD.get(str(s.get("palette"))) or s.get("palette")

    def valid(t):
        return t == "own" or t in THEMES

    return {
        "theme": theme if valid(theme) else "ember",
        "dark_theme": s["darkTheme"] if s.get("darkTheme") and valid(s["darkTheme"]) else "",
        "mode": s["mode"] if s.get("mode") in ("light", "dark") else "auto",
        "accent": s["accent"] if is_colour(s.get("accent")) else "",
        "contrast": s["contrast"] if s.get("contrast") in LEVELS else "normal",
        "own": s["own"] if isinstance(s.get("own"), dict) else None,
        "group": s.get("groupChats") is not False,
        "send": "ctrl" if s.get("sendKey") == "ctrl" else "enter",
        "paste": int(max(0, min(400_000, s["pasteLimit"]))) if type(s.get("pasteLimit")) in (int, float) else 4000,
    }


def theme_for(c: dict[str, str]) -> Theme:
    """Textual works its own colours out of these. The names of the page are there as variables too: $bg, $side, $muted and so on."""
    from textual.theme import Theme  # Only here: "calharness start" has to work without what the terminal needs.

    return Theme(
        name="calharness",
        primary=c["accent"],
        secondary=c["f"],
        accent=c["accent"],
        foreground=c["text"],
        background=c["bg"],
        surface=c["raised"],
        panel=c["side"],
        success=c["good"],
        warning=c["n"],
        error=c["danger"],
        dark=bool(c["dark"]),
        variables={
            **{
                name: c[name] for name in ("bg", "side", "raised", "hover", "bubble", "line", "muted", "danger", "good")
            },
            **{f"code-{k}": c[k] for k in "ksnftc"},
            "ink": c["text"],
            "strong": c["accent"],
            "border": c["accent"],
            "border-blurred": c["line"],
            "block-cursor-background": c["hover"],
            "block-cursor-foreground": c["text"],
            "block-cursor-text-style": "none",
            "block-cursor-blurred-background": c["hover"],
            "block-cursor-blurred-foreground": c["text"],
            "block-hover-background": c["raised"],
            "input-cursor-background": c["accent"],
            "input-cursor-foreground": c["bg"],
            "input-selection-background": mix(c["bg"], c["accent"], 0.35),
            "screen-selection-background": mix(c["bg"], c["accent"], 0.35),
            "link-color": c["accent"],
            "link-style": "underline",
            "link-color-hover": c["text"],
            "link-background-hover": c["hover"],
            "scrollbar": c["line"],
            "scrollbar-hover": c["muted"],
            "scrollbar-active": c["accent"],
            "scrollbar-background": c["bg"],
            "scrollbar-background-hover": c["bg"],
            "scrollbar-background-active": c["bg"],
            "scrollbar-corner-color": c["bg"],
            "markdown-h1-color": c["text"],
            "markdown-h1-text-style": "bold",
            "markdown-h2-color": c["text"],
            "markdown-h2-text-style": "bold",
            "markdown-h3-color": c["text"],
            "markdown-h3-text-style": "bold",
            "markdown-h4-color": c["muted"],
            "markdown-h4-text-style": "bold",
            "markdown-h5-color": c["muted"],
            "markdown-h5-text-style": "bold",
            "markdown-h6-color": c["muted"],
            "markdown-h6-text-style": "none",
        },
    )
