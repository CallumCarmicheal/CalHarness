import { useState, type ReactNode } from "react";
import { ACCENTS, COMPOSER_WIDTHS, COMPOSERS, CONTRASTS, DENSITIES, FONTS, FULL_WIDTH, JUMP_LIMITS, MESSAGES, MODES, PLAIN_LOOKS, PLAIN_SIDES, readAppearance, restored, SEND_KEYS, themeValues, THINKING, WIDTHS, type Appearance, type LookSection } from "./appearance";
import { NumberBox } from "./fields";
import { THEMES, type ThemeId } from "./themes";
import { Choice, Confirm, Field, Group, Slider, Switch } from "./ui";

/** How the model's work is shown. Also part of the settings about thinking. */
export function StepsSettings({ look, onChange }: { look: Appearance; onChange: (next: Appearance) => void }) {
  return (
    <>
      <Switch label="Compact reasoning and tool calls into “Worked”" hint="Off shows each step in the text, one quiet line at a time."
        checked={look.steps === "grouped"} onChange={(on) => onChange({ ...look, steps: on ? "grouped" : "shown" })} />
      <Choice label="While the model thinks" options={THINKING} value={look.thinking} onChange={(thinking) => onChange({ ...look, thinking })} />
    </>
  );
}

/** The quick version beside the chat, to compare looks with a chat open. */
export function AppearancePage({ look, onChange, onAll }: { look: Appearance; onChange: (next: Appearance) => void; onAll: () => void }) {
  return (
    <div className="page">
      <div><button type="button" onClick={onAll}>All settings</button></div>
      <AppearanceGroups look={look} onChange={onChange}>
        <Group title="Thinking and tool calls"><StepsSettings look={look} onChange={onChange} /></Group>
      </AppearanceGroups>
    </div>
  );
}

export function AppearanceGroups({ look, onChange, children }: { look: Appearance; onChange: (next: Appearance) => void; children?: ReactNode }) {
  const set = <K extends keyof Appearance>(key: K) => (value: Appearance[K]) => onChange({ ...look, [key]: value });
  const [asking, setAsking] = useState<LookSection | "everything" | null>(null);
  const restore = (section: LookSection) => (
    <button type="button" className="restore" aria-label={`Restore defaults: ${section}`} disabled={JSON.stringify(restored(look, section)) === JSON.stringify(look)} onClick={() => setAsking(section)}>Restore defaults</button>
  );
  return (
    <>
      {asking && <Confirm onClose={() => setAsking(null)} request={asking === "everything"
        ? { title: "Go back to the original look?", text: "All appearance settings return to their defaults. Your own CSS is kept.", action: "Restore", run: () => onChange({ ...readAppearance(null), css: look.css }) }
        : { title: `Restore “${asking}” to its defaults?`, text: asking === "Custom styles" ? "Your own CSS is deleted. This cannot be undone." : "Only this section changes. Your choices in it are lost.", action: "Restore", run: () => onChange(restored(look, asking)) }} />}
      <Group title="Colours and theme" action={restore("Colours and theme")}>
        <Choice label="Light or dark" options={MODES} value={look.mode} onChange={set("mode")} />
        <div className="field" role="radiogroup" aria-label="Theme">
          <span>Theme</span>
          <div className="palettes">
            {(Object.keys(THEMES) as ThemeId[]).map((id) => (
              <button key={id} type="button" role="radio" aria-checked={look.theme === id} onClick={() => onChange({ ...look, theme: id, accent: "" })}
                style={themeValues({ theme: id, codeTheme: "", accent: "", contrast: "normal" }) as React.CSSProperties}>
                <i><b /><b /><b /><b /><b /></i><span>{THEMES[id].name}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="field" role="radiogroup" aria-label="Accent colour">
          <span>Accent colour</span>
          <div className="swatches">
            <button type="button" className="own" role="radio" aria-checked={!look.accent} aria-label="The theme's own" title="The theme's own" onClick={() => set("accent")("")} />
            {Object.entries(ACCENTS).map(([name, colour]) => (
              <button key={name} type="button" role="radio" aria-checked={look.accent.toLowerCase() === colour} aria-label={name} title={name}
                style={{ background: colour }} onClick={() => set("accent")(colour)} />
            ))}
            <input type="color" aria-label="Another accent colour" title="Another colour" value={look.accent || "#888888"} onChange={(e) => set("accent")(e.target.value)} />
          </div>
        </div>
        <Field label="Code colours">
          <select value={look.codeTheme} onChange={(e) => set("codeTheme")(e.target.value as ThemeId | "")}>
            <option value="">Same as the theme</option>
            {(Object.keys(THEMES) as ThemeId[]).map((id) => <option key={id} value={id}>{THEMES[id].name}</option>)}
          </select>
        </Field>
        <Choice label="Contrast" options={CONTRASTS} value={look.contrast} onChange={set("contrast")} />
      </Group>
      <Group title="Fonts and text" action={restore("Fonts and text")}>
        <Field label="Font">
          <select value={look.font} onChange={(e) => set("font")(e.target.value as Appearance["font"])}>
            {Object.entries(FONTS).map(([id, f]) => <option key={id} value={id}>{f.name}</option>)}
          </select>
        </Field>
        {look.font === "custom" && <Field label="Font name"><input value={look.fontName} placeholder="For example: Verdana" spellCheck={false} onChange={(e) => set("fontName")(e.target.value)} /></Field>}
        <Field label="Code font"><input value={look.codeFont} placeholder="Cascadia Code" spellCheck={false} onChange={(e) => set("codeFont")(e.target.value)} /></Field>
        <Slider label="Text size" value={look.size} min={12} max={22} show={(v) => `${v} px`} onChange={set("size")} />
      </Group>
      <Group title="Size and layout" action={restore("Size and layout")}>
        <Choice label="Chat size" options={WIDTHS} value={String(look.width)} onChange={(v) => set("width")(Number(v))} />
        <Field label="Text box size">
          <select value={look.composerWidth} onChange={(e) => set("composerWidth")(e.target.value)}>
            {["chat", ...Object.keys(WIDTHS)].map((id) => <option key={id} value={id}>{COMPOSER_WIDTHS[id]}</option>)}
          </select>
        </Field>
        <Choice label="Text box style" options={COMPOSERS} value={look.composer} onChange={set("composer")} />
        <Slider label="Exact width of the chat" value={look.width} min={560} max={FULL_WIDTH} step={20} show={(v) => (v >= FULL_WIDTH ? "Full" : `${v} px`)} onChange={set("width")} />
        <Slider label="Width of the chat list" value={look.sidebar} min={200} max={480} step={10} show={(v) => `${v} px`} onChange={set("sidebar")} />
        <Slider label="Rounded corners" value={look.radius} min={0} max={24} show={(v) => `${v} px`} onChange={set("radius")} />
        <Choice label="Spacing" options={DENSITIES} value={look.density} onChange={set("density")} />
        <Switch label="Group chats by date" checked={look.groupChats} onChange={set("groupChats")} />
      </Group>
      <Group title="Message display" action={restore("Message display")}>
        <Choice label="Your messages" options={MESSAGES} value={look.messages} onChange={set("messages")} />
        {look.messages === "plain" && (
          <>
            <Choice label="How they stand out" options={PLAIN_LOOKS} value={look.plainLook} onChange={set("plainLook")} />
            <Choice label="Side" options={PLAIN_SIDES} value={look.plainSide} onChange={set("plainSide")} />
            <Slider label="Space around them" value={look.plainSpace} min={0} max={60} step={2} show={(v) => `${v} px`} onChange={set("plainSpace")} />
            <Switch label="Write “You” above them" checked={look.plainName} onChange={set("plainName")} />
          </>
        )}
        <Switch label="Marks to jump between messages" hint="They stand at the left edge of the chat. Point at them to see all messages of a long chat, and pick one to go there." checked={look.jumpMarks} onChange={set("jumpMarks")} />
        {look.jumpMarks && (
          <>
            <Choice label="Marks shown at once" options={JUMP_LIMITS} value={look.jumpLimit} onChange={set("jumpLimit")} />
            {look.jumpLimit === "count" && <Slider label="Number of marks" value={look.jumpCount} min={6} max={100} show={(v) => `${v}`} onChange={set("jumpCount")} />}
          </>
        )}
        <Switch label="Wrap long lines in code" hint="Every code block has a button for it too." checked={look.wrapCode} onChange={set("wrapCode")} />
        <Switch label="Show the model's name below replies" checked={look.showModel} onChange={set("showModel")} />
        <Switch label="Show tokens and speed below replies" checked={look.showStats} onChange={set("showStats")} />
        <Choice label="Send with" options={SEND_KEYS} value={look.sendKey} onChange={set("sendKey")} />
        <Field label="Attach pasted text longer than" hint="In characters. It then becomes a file with the message, which keeps the text box short. 0 always pastes into the box.">
          <NumberBox min={0} max={400000} whole value={look.pasteLimit} onSave={(v) => set("pasteLimit")(v!)} />
        </Field>
        <Switch label="Animations" checked={look.motion} onChange={set("motion")} />
      </Group>
      {children}
      <Group title="Custom styles" action={restore("Custom styles")}>
        <Field label="Your own CSS, added after the app's styles" hint={<>If it hides something you need, open the app at <code>/?safe</code>, which leaves it out.</>}>
          <textarea rows={5} className="code" value={look.css} spellCheck={false} placeholder=".message { … }" onChange={(e) => set("css")(e.target.value)} />
        </Field>
        <div><button type="button" onClick={() => setAsking("everything")}>Back to the original look</button></div>
      </Group>
    </>
  );
}
