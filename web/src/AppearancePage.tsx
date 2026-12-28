import { useContext, useState, type ReactNode } from "react";
import {
    ACCENTS,
    BACKDROPS,
    COMPOSER_WIDTHS,
    COMPOSERS,
    CONTRASTS,
    DENSITIES,
    FONTS,
    FULL_WIDTH,
    isDark,
    JUMP_LIMITS,
    MESSAGES,
    MODES,
    PLAIN_LOOKS,
    PLAIN_SIDES,
    readAppearance,
    restored,
    SEND_KEYS,
    themeValues,
    THINKING,
    WIDTHS,
    type Appearance,
    type LookSection
} from "./appearance";
import { ColourPicker } from "./ColourPicker";
import { RAINBOWS, roundOf } from "./rainbow";
import { NumberBox } from "./fields";
import { still } from "./appearance";
import { nameOfTheme, sideOf, THEMES, type AnyTheme, type OwnSide, type ThemeId } from "./themes";
import { DeviceLook, LookChip, LookPlaceContext, OwnLook } from "./LookPlace";
import { ShareLook } from "./ShareLook";
import { Choice, Confirm, Field, Group, Part, Slider, Switch } from "./ui";

/** How the model's work is shown. Also part of the settings about thinking. */
export function StepsSettings({ look, onChange }: { look: Appearance; onChange: (next: Appearance) => void }) {
    return (
        <>
            <LookChip />
            <Switch
                label="Compact reasoning and tool calls into “Worked”"
                hint="Off shows each step in the text, one quiet line at a time."
                checked={look.steps === "grouped"}
                onChange={(on) => onChange({ ...look, steps: on ? "grouped" : "shown" })}
            />
            <Choice
                label="While the model thinks"
                options={THINKING}
                value={look.thinking}
                onChange={(thinking) => onChange({ ...look, thinking })}
            />
        </>
    );
}

/** The quick version beside the chat, to compare looks with a chat open. */
export function AppearancePage({
    look,
    onChange,
    onAll
}: {
    look: Appearance;
    onChange: (next: Appearance) => void;
    onAll: () => void;
}) {
    return (
        <div className="page">
            <div>
                <button type="button" onClick={onAll}>
                    All settings
                </button>
            </div>
            <AppearanceGroups look={look} onChange={onChange}>
                <Group title="Thinking and tool calls">
                    <StepsSettings look={look} onChange={onChange} />
                </Group>
            </AppearanceGroups>
        </div>
    );
}

/** How many themes show at first. The chosen one and one's own are always among them. */
const FEW = 9;

/** Pictures of the themes to pick from. */
export function Themes({
    label,
    value,
    look,
    only,
    onPick
}: {
    label: string;
    value: AnyTheme;
    look: Appearance;
    /** Shown in that light, whatever the page is in. */
    only?: "light" | "dark";
    onPick: (id: AnyTheme) => void;
}) {
    const [whole, setWhole] = useState(false);

    const all = [...Object.keys(THEMES), "own"] as AnyTheme[];
    const first = all.slice(0, FEW - 1);

    if (!first.includes(value) && value !== "own") {
        first[FEW - 2] = value;
    }

    const shown = whole ? all : [...first, "own" as const];

    return (
        <div className="field" role="radiogroup" aria-label={label}>
            <span>{label}</span>
            <div className="palettes">
                {shown.map((id) => (
                    <button
                        key={id}
                        type="button"
                        role="radio"
                        aria-checked={value === id}
                        onClick={() => onPick(id)}
                        style={
                            {
                                colorScheme: only,
                                ...themeValues({
                                    theme: id,
                                    darkTheme: "",
                                    own: look.own,
                                    codeTheme: "",
                                    accent: "",
                                    contrast: "normal"
                                })
                            } as React.CSSProperties
                        }
                    >
                        <i>
                            <b />
                            <b />
                            <b />
                            <b />
                            <b />
                        </i>
                        <span>{nameOfTheme(id)}</span>
                    </button>
                ))}
            </div>
            <button type="button" className="more-themes" aria-expanded={whole} onClick={() => setWhole(!whole)}>
                {whole ? "Show fewer" : `Show all ${all.length} themes`}
            </button>
        </div>
    );
}

const PARTS = ["Background", "Side bars", "Text", "Accent"];

/** Four colours for each side. The rest is worked out from them, and what cannot be read is moved until it can. */
function OwnTheme({ look, onChange }: { look: Appearance; onChange: (next: Appearance) => void }) {
    const start = (id: ThemeId) =>
        onChange({ ...look, own: { light: sideOf(id, false), dark: sideOf(id, true) }, accent: "" });

    return (
        <div className="own-theme" role="group" aria-label="Your own theme">
            {(["light", "dark"] as const).map((side) => (
                <div key={side}>
                    <b>{side === "light" ? "When it is light" : "When it is dark"}</b>
                    {PARTS.map((part, i) => (
                        <div key={part}>
                            <ColourPicker
                                label={`${part}, ${side}`}
                                value={look.own[side][i]}
                                saved={look.colours}
                                onSaved={(colours) => onChange({ ...look, colours })}
                                onChange={(colour) =>
                                    onChange({
                                        ...look,
                                        accent: i === 3 ? "" : look.accent,
                                        own: {
                                            ...look.own,
                                            [side]: look.own[side].map((c, n) => (n === i ? colour : c)) as OwnSide
                                        }
                                    })
                                }
                            />
                            <span>{part}</span>
                            <code>{look.own[side][i]}</code>
                        </div>
                    ))}
                </div>
            ))}
            <Field
                label="Start from"
                hint="Replaces the colours above. Text is made stronger where it would be hard to read, and code has the colours chosen below."
            >
                <select value="" onChange={(e) => start(e.target.value as ThemeId)}>
                    <option value="" disabled>
                        Pick a theme
                    </option>
                    {(Object.keys(THEMES) as ThemeId[]).map((id) => (
                        <option key={id} value={id}>
                            {THEMES[id].name}
                        </option>
                    ))}
                </select>
            </Field>
        </div>
    );
}

const STILL = (look: Appearance) =>
    `It stands still now, because animations are turned off ${look.motion ? "in Windows" : "under Message display"}.`;

export function AppearanceGroups({
    look,
    onChange,
    children
}: {
    look: Appearance;
    onChange: (next: Appearance) => void;
    children?: ReactNode;
}) {
    const set =
        <K extends keyof Appearance>(key: K) =>
        (value: Appearance[K]) =>
            onChange({ ...look, [key]: value });

    const accent = (colour: string) => onChange({ ...look, accent: colour, rainbow: "" });
    const place = useContext(LookPlaceContext);
    const [asking, setAsking] = useState<LookSection | "everything" | null>(null);

    const restore = (section: LookSection) => (
        <span className="look-actions">
            {!(place?.device && section === "Custom styles") && <LookChip />}
            <button
                type="button"
                className="restore"
                aria-label={`Restore defaults: ${section}`}
                disabled={JSON.stringify(restored(look, section)) === JSON.stringify(look)}
                onClick={() => setAsking(section)}
            >
                Restore defaults
            </button>
        </span>
    );

    return (
        <>
            {asking && (
                <Confirm
                    onClose={() => setAsking(null)}
                    request={
                        asking === "everything"
                            ? {
                                  title: "Go back to the original look?",
                                  text: "All appearance settings return to their defaults. Your own CSS, theme and saved colours are kept.",
                                  action: "Restore",
                                  run: () =>
                                      onChange({
                                          ...readAppearance(null),
                                          css: look.css,
                                          colours: look.colours,
                                          own: look.own
                                      })
                              }
                            : {
                                  title: `Restore “${asking}” to its defaults?`,
                                  text:
                                      asking === "Custom styles"
                                          ? "Your own CSS is deleted. This cannot be undone."
                                          : "Only this section changes. Your choices in it are lost.",
                                  action: "Restore",
                                  run: () => onChange(restored(look, asking))
                              }
                    }
                />
            )}
            {place && (
                <Group title="Where it counts">
                    <OwnLook />
                    <DeviceLook />
                </Group>
            )}
            <Group title="Colours and theme" action={restore("Colours and theme")}>
                <Part of="Colours and theme" name="Theme" />
                <Choice label="Light or dark" options={MODES} value={look.mode} onChange={set("mode")} />
                <Themes
                    label={look.darkTheme ? "Theme when it is light" : "Colours"}
                    value={look.theme}
                    look={look}
                    only={look.darkTheme ? "light" : undefined}
                    onPick={(theme) => onChange({ ...look, theme, accent: "" })}
                />
                <Switch
                    label="Separate themes for light and dark"
                    checked={!!look.darkTheme}
                    onChange={(on) => set("darkTheme")(on ? look.theme : "")}
                />
                {look.darkTheme && (
                    <Themes
                        label="Theme when it is dark"
                        value={look.darkTheme}
                        look={look}
                        only="dark"
                        onPick={(darkTheme) => onChange({ ...look, darkTheme, accent: "" })}
                    />
                )}
                {(look.theme === "own" || look.darkTheme === "own") && <OwnTheme look={look} onChange={onChange} />}
                <Part of="Colours and theme" name="Accent" />
                <div className="field" role="radiogroup" aria-label="Accent colour">
                    <span>Accent colour</span>
                    <div className="swatches">
                        <button
                            type="button"
                            className="own"
                            role="radio"
                            aria-checked={!look.accent && !look.rainbow}
                            aria-label="The theme's own"
                            title="The theme's own"
                            onClick={() => accent("")}
                        />
                        {Object.entries(ACCENTS).map(([name, colour]) => (
                            <button
                                key={name}
                                type="button"
                                role="radio"
                                aria-checked={!look.rainbow && look.accent.toLowerCase() === colour}
                                aria-label={name}
                                title={name}
                                style={{ background: colour }}
                                onClick={() => accent(colour)}
                            />
                        ))}
                        {look.colours.map((colour) => (
                            <button
                                key={colour}
                                type="button"
                                role="radio"
                                aria-checked={!look.rainbow && look.accent.toLowerCase() === colour}
                                aria-label={`Your colour ${colour}`}
                                title={`Your colour ${colour}`}
                                style={{ background: colour }}
                                onClick={() => accent(colour)}
                            />
                        ))}
                        <ColourPicker
                            label="Custom colour"
                            className="other"
                            value={look.accent || sideOf(look.theme, isDark(look))[3]}
                            saved={look.colours}
                            onSaved={set("colours")}
                            onChange={accent}
                        >
                            <i />
                            Custom colour…
                        </ColourPicker>
                        <button
                            type="button"
                            className="other rainbow"
                            role="radio"
                            aria-checked={!!look.rainbow}
                            onClick={() => onChange({ ...look, rainbow: look.rainbow || "classic", accent: "" })}
                        >
                            <i />
                            Rainbow
                        </button>
                    </div>
                </div>
                {look.rainbow && (
                    <>
                        <Choice
                            label="Rainbow colours"
                            options={RAINBOWS}
                            value={look.rainbow}
                            onChange={set("rainbow")}
                        />
                        <Slider
                            label="Rainbow speed"
                            value={look.rainbowSpeed}
                            min={0}
                            max={100}
                            show={(v) => `${Math.round(roundOf(v))} s a round`}
                            onChange={set("rainbowSpeed")}
                        />
                        {still(look) && <p className="hint">{STILL(look)}</p>}
                    </>
                )}
                <Part of="Colours and theme" name="Code and contrast" />
                <Field label="Code colours">
                    <select value={look.codeTheme} onChange={(e) => set("codeTheme")(e.target.value as ThemeId | "")}>
                        <option value="">Same as the theme</option>
                        {(Object.keys(THEMES) as ThemeId[]).map((id) => (
                            <option key={id} value={id}>
                                {THEMES[id].name}
                            </option>
                        ))}
                    </select>
                </Field>
                <Choice label="Contrast" options={CONTRASTS} value={look.contrast} onChange={set("contrast")} />
                <Part of="Colours and theme" name="Behind the chat" />
                <Choice label="Pattern" options={BACKDROPS} value={look.backdrop} onChange={set("backdrop")} />
                {look.backdrop !== "none" && (
                    <Switch
                        label="Follow the mouse"
                        hint={
                            still(look)
                                ? STILL(look)
                                : look.backdrop === "glow"
                                  ? "The glow drifts after your mouse."
                                  : "The pattern lights up around your mouse."
                        }
                        checked={look.follow}
                        onChange={set("follow")}
                    />
                )}
            </Group>
            <Group title="Fonts and text" action={restore("Fonts and text")}>
                <Field label="Font">
                    <select value={look.font} onChange={(e) => set("font")(e.target.value as Appearance["font"])}>
                        {Object.entries(FONTS).map(([id, f]) => (
                            <option key={id} value={id}>
                                {f.name}
                            </option>
                        ))}
                    </select>
                </Field>
                {look.font === "custom" && (
                    <Field label="Font name">
                        <input
                            value={look.fontName}
                            placeholder="For example: Verdana"
                            spellCheck={false}
                            onChange={(e) => set("fontName")(e.target.value)}
                        />
                    </Field>
                )}
                <Field label="Code font">
                    <input
                        value={look.codeFont}
                        placeholder="Cascadia Code"
                        spellCheck={false}
                        onChange={(e) => set("codeFont")(e.target.value)}
                    />
                </Field>
                <Slider
                    label="Text size"
                    value={look.size}
                    min={12}
                    max={22}
                    show={(v) => `${v} px`}
                    onChange={set("size")}
                />
            </Group>
            <Group title="Size and layout" action={restore("Size and layout")}>
                <Part of="Size and layout" name="Chat" />
                <Choice
                    label="Chat size"
                    options={WIDTHS}
                    value={String(look.width)}
                    onChange={(v) => set("width")(Number(v))}
                />
                <Slider
                    label="Exact width of the chat"
                    value={look.width}
                    min={560}
                    max={FULL_WIDTH}
                    step={20}
                    show={(v) => (v >= FULL_WIDTH ? "Full" : `${v} px`)}
                    onChange={set("width")}
                />
                <Part of="Size and layout" name="Text box" />
                <Field label="Text box size">
                    <select value={look.composerWidth} onChange={(e) => set("composerWidth")(e.target.value)}>
                        {["chat", ...Object.keys(WIDTHS)].map((id) => (
                            <option key={id} value={id}>
                                {COMPOSER_WIDTHS[id]}
                            </option>
                        ))}
                    </select>
                </Field>
                <Choice label="Text box style" options={COMPOSERS} value={look.composer} onChange={set("composer")} />
                <Part of="Size and layout" name="Chat list" />
                <Slider
                    label="Width of the chat list"
                    value={look.sidebar}
                    min={200}
                    max={480}
                    step={10}
                    show={(v) => `${v} px`}
                    onChange={set("sidebar")}
                />
                <Switch label="Group chats by date" checked={look.groupChats} onChange={set("groupChats")} />
                <Part of="Size and layout" name="Shape" />
                <Slider
                    label="Rounded corners"
                    value={look.radius}
                    min={0}
                    max={24}
                    show={(v) => `${v} px`}
                    onChange={set("radius")}
                />
                <Choice label="Spacing" options={DENSITIES} value={look.density} onChange={set("density")} />
            </Group>
            <Group title="Message display" action={restore("Message display")}>
                <Part of="Message display" name="Your messages" />
                <Choice label="Shown as" options={MESSAGES} value={look.messages} onChange={set("messages")} />
                {look.messages === "plain" && (
                    <>
                        <Choice
                            label="How they stand out"
                            options={PLAIN_LOOKS}
                            value={look.plainLook}
                            onChange={set("plainLook")}
                        />
                        <Choice label="Side" options={PLAIN_SIDES} value={look.plainSide} onChange={set("plainSide")} />
                        <Slider
                            label="Space around them"
                            value={look.plainSpace}
                            min={0}
                            max={60}
                            step={2}
                            show={(v) => `${v} px`}
                            onChange={set("plainSpace")}
                        />
                        <Switch label="Write “You” above them" checked={look.plainName} onChange={set("plainName")} />
                    </>
                )}
                <Part of="Message display" name="Marks" />
                <Switch
                    label="Marks to jump between messages"
                    hint="They stand at the left edge of the chat. Point at them to see all messages of a long chat, and pick one to go there."
                    checked={look.jumpMarks}
                    onChange={set("jumpMarks")}
                />
                {look.jumpMarks && (
                    <>
                        <Choice
                            label="Marks shown at once"
                            options={JUMP_LIMITS}
                            value={look.jumpLimit}
                            onChange={set("jumpLimit")}
                        />
                        {look.jumpLimit === "count" && (
                            <Slider
                                label="Number of marks"
                                value={look.jumpCount}
                                min={6}
                                max={100}
                                show={(v) => `${v}`}
                                onChange={set("jumpCount")}
                            />
                        )}
                    </>
                )}
                <Part of="Message display" name="Replies" />
                <Switch
                    label="Wrap long lines in code"
                    hint="Every code block has a button for it too."
                    checked={look.wrapCode}
                    onChange={set("wrapCode")}
                />
                <Switch
                    label="Show the model's name below replies"
                    checked={look.showModel}
                    onChange={set("showModel")}
                />
                <Switch
                    label="Show tokens and speed below replies"
                    checked={look.showStats}
                    onChange={set("showStats")}
                />
                <Part of="Message display" name="Writing" />
                <Choice label="Send with" options={SEND_KEYS} value={look.sendKey} onChange={set("sendKey")} />
                <Field
                    label="Attach pasted text longer than"
                    hint="In characters. It then becomes a file with the message, which keeps the text box short. 0 always pastes into the box."
                >
                    <NumberBox
                        min={0}
                        max={400000}
                        whole
                        value={look.pasteLimit}
                        onSave={(v) => set("pasteLimit")(v!)}
                    />
                </Field>
                <Part of="Message display" name="Movement" />
                <Switch label="Animations" checked={look.motion} onChange={set("motion")} />
            </Group>
            {children}
            <Group title="Custom styles" action={restore("Custom styles")}>
                <Field
                    label="Your own CSS, added after the app's styles"
                    hint={
                        <>
                            If it hides something you need, open the app at <code>/?safe</code>, which leaves it out.
                        </>
                    }
                >
                    <textarea
                        rows={5}
                        className="code"
                        value={look.css}
                        spellCheck={false}
                        placeholder=".message { … }"
                        onChange={(e) => set("css")(e.target.value)}
                    />
                </Field>
                <div>
                    <button type="button" onClick={() => setAsking("everything")}>
                        Back to the original look
                    </button>
                </div>
            </Group>
            <ShareLook look={look} onChange={onChange} />
        </>
    );
}
