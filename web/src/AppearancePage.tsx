import type { ReactNode } from "react";
import { ACCENTS, CONTRASTS, DENSITIES, FONTS, FULL_WIDTH, MESSAGES, MODES, PALETTES, readAppearance, SEND_KEYS, THINKING, type Appearance } from "./appearance";
import { Choice, Field, Slider, Switch } from "./ui";

function Group({ title, children }: { title: string; children: ReactNode }) {
  return <section className="group"><h3>{title}</h3>{children}</section>;
}

export function AppearancePage({ look, onChange }: { look: Appearance; onChange: (next: Appearance) => void }) {
  const set = <K extends keyof Appearance>(key: K) => (value: Appearance[K]) => onChange({ ...look, [key]: value });
  return (
    <div className="page">
      <Group title="Colour">
        <Choice label="Theme" options={MODES} value={look.mode} onChange={set("mode")} />
        <div className="field" role="radiogroup" aria-label="Palette">
          <span>Palette</span>
          <div className="palettes">
            {Object.entries(PALETTES).map(([id, p]) => (
              <button key={id} type="button" role="radio" aria-checked={look.palette === id} onClick={() => set("palette")(id as Appearance["palette"])}
                style={{ "--hue": p.hue, "--tint": p.tint, "--dark": p.dark } as React.CSSProperties}>
                <i /><span>{p.name}</span>
              </button>
            ))}
          </div>
        </div>
        <div className="field" role="radiogroup" aria-label="Accent colour">
          <span>Accent colour</span>
          <div className="swatches">
            {Object.entries(ACCENTS).map(([name, colour]) => (
              <button key={name} type="button" role="radio" aria-checked={look.accent.toLowerCase() === colour} aria-label={name} title={name}
                style={{ background: colour }} onClick={() => set("accent")(colour)} />
            ))}
            <input type="color" aria-label="Another accent colour" title="Another colour" value={look.accent} onChange={(e) => set("accent")(e.target.value)} />
          </div>
        </div>
        <Choice label="Contrast" options={CONTRASTS} value={look.contrast} onChange={set("contrast")} />
      </Group>
      <Group title="Text">
        <Field label="Font">
          <select value={look.font} onChange={(e) => set("font")(e.target.value as Appearance["font"])}>
            {Object.entries(FONTS).map(([id, f]) => <option key={id} value={id}>{f.name}</option>)}
          </select>
        </Field>
        {look.font === "custom" && <Field label="Font name"><input value={look.fontName} placeholder="For example: Verdana" spellCheck={false} onChange={(e) => set("fontName")(e.target.value)} /></Field>}
        <Field label="Code font"><input value={look.codeFont} placeholder="Cascadia Code" spellCheck={false} onChange={(e) => set("codeFont")(e.target.value)} /></Field>
        <Slider label="Text size" value={look.size} min={12} max={22} show={(v) => `${v} px`} onChange={set("size")} />
      </Group>
      <Group title="Layout">
        <Slider label="Width of the chat" value={look.width} min={560} max={FULL_WIDTH} step={20} show={(v) => (v >= FULL_WIDTH ? "Full" : `${v} px`)} onChange={set("width")} />
        <Slider label="Width of the chat list" value={look.sidebar} min={200} max={480} step={10} show={(v) => `${v} px`} onChange={set("sidebar")} />
        <Slider label="Rounded corners" value={look.radius} min={0} max={24} show={(v) => `${v} px`} onChange={set("radius")} />
        <Choice label="Spacing" options={DENSITIES} value={look.density} onChange={set("density")} />
        <Switch label="Group chats by date" checked={look.groupChats} onChange={set("groupChats")} />
      </Group>
      <Group title="Messages">
        <Choice label="Your messages" options={MESSAGES} value={look.messages} onChange={set("messages")} />
        <Choice label="While the model thinks" options={THINKING} value={look.thinking} onChange={set("thinking")} />
        <Switch label="Show the model's name above replies" checked={look.showModel} onChange={set("showModel")} />
        <Switch label="Show tokens and speed below replies" checked={look.showStats} onChange={set("showStats")} />
        <Choice label="Send with" options={SEND_KEYS} value={look.sendKey} onChange={set("sendKey")} />
        <Switch label="Animations" checked={look.motion} onChange={set("motion")} />
      </Group>
      <Group title="Your own CSS">
        <Field label="Added after the app's styles" hint={<>If it hides something you need, open the app at <code>/?safe</code>, which leaves it out.</>}>
          <textarea rows={5} className="code" value={look.css} spellCheck={false} placeholder=".message { … }" onChange={(e) => set("css")(e.target.value)} />
        </Field>
      </Group>
      <div><button type="button" onClick={() => onChange({ ...readAppearance(null), css: look.css })}>Back to the original look</button></div>
    </div>
  );
}
