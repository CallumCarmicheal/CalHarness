import { useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
import { Icon, type IconName } from "./icons";

type IconButtonProps = { icon: IconName; label: string; size?: number } & ButtonHTMLAttributes<HTMLButtonElement>;

export function IconButton({ icon, label, size, className = "", ...rest }: IconButtonProps) {
  return (
    <button type="button" className={`icon-button ${className}`} aria-label={label} title={label} {...rest}>
      <Icon name={icon} size={size} />
    </button>
  );
}

export function Dialog({ title, onClose, children, wide }: {
  title: string; onClose: () => void; children: ReactNode; wide?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog ref={ref} className={wide ? "wide" : ""} aria-label={title}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="dialog-body">
        <header>
          <h2>{title}</h2>
          <IconButton icon="close" label="Close" onClick={onClose} />
        </header>
        {children}
      </div>
    </dialog>
  );
}

export type ConfirmRequest = { title: string; text: string; action: string; safe?: boolean; run: () => void };

export function Confirm({ request, onClose }: { request: ConfirmRequest; onClose: () => void }) {
  return (
    <Dialog title={request.title} onClose={onClose}>
      <p className="confirm-text">{request.text}</p>
      <footer>
        <button type="button" autoFocus onClick={onClose}>Cancel</button>
        <button type="button" className={request.safe ? "primary" : "danger"} onClick={() => { onClose(); request.run(); }}>{request.action}</button>
      </footer>
    </Dialog>
  );
}

export function Menu({ icon, label, items, size = 12, below }: {
  icon: IconName; label: string; size?: number; below?: boolean; items: { label: string; onSelect: () => void }[];
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    ref.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    const away = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (!open) return;
    const options = [...ref.current!.querySelectorAll<HTMLElement>("[role=menuitem]")];
    const at = options.indexOf(document.activeElement as HTMLElement);
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step) options[(at + step + options.length) % options.length]?.focus();
    else if (e.key === "Escape") {
      setOpen(false);
      ref.current!.querySelector("button")?.focus();
    } else return;
    e.preventDefault();
    e.stopPropagation();
  };
  return (
    <span className={`menu ${below ? "below" : ""}`} ref={ref} onKeyDown={onKeyDown}>
      <IconButton icon={icon} label={label} size={size} aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(!open)} />
      {open && (
        <div role="menu" aria-label={label}>
          {items.map((item) => (
            <button key={item.label} type="button" role="menuitem"
              onClick={() => { setOpen(false); item.onSelect(); }}>{item.label}</button>
          ))}
        </div>
      )}
    </span>
  );
}

export function CopyButton({ text, label = "Copy" }: { text: () => string; label?: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1500);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <IconButton icon={copied ? "check" : "copy"} label={copied ? "Copied" : label}
      onClick={() => navigator.clipboard.writeText(text()).then(() => setCopied(true), () => {})} />
  );
}

/** A titled set of settings. The settings dialog finds it by its title. */
export function Group({ title, children }: { title: string; children: ReactNode }) {
  return <section className="group" data-section={title}><h3>{title}</h3>{children}</section>;
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>;
}

export function Switch({ label, hint, checked, disabled, onChange }: {
  label: string; hint?: string; checked: boolean; disabled?: boolean; onChange: (on: boolean) => void;
}) {
  const id = useId();
  return (
    <div className={`switch-row ${disabled ? "disabled" : ""}`}>
      <label htmlFor={id}>{label}</label>
      <input id={id} type="checkbox" role="switch" checked={checked} disabled={disabled} aria-describedby={hint && `${id}-hint`} onChange={(e) => onChange(e.target.checked)} />
      {hint && <small id={`${id}-hint`}>{hint}</small>}
    </div>
  );
}

/** A few options side by side. Radio buttons underneath, so the arrow keys work. */
export function Choice<T extends string>({ label, options, value, onChange }: {
  label: string; options: Record<T, string>; value: T; onChange: (value: T) => void;
}) {
  const name = useId();
  return (
    <fieldset className="choice">
      <legend>{label}</legend>
      <div>
        {(Object.entries(options) as [T, string][]).map(([id, text]) => (
          <label key={id}><input type="radio" name={name} checked={value === id} onChange={() => onChange(id)} /><span>{text}</span></label>
        ))}
      </div>
    </fieldset>
  );
}

export function Slider({ label, value, min, max, step = 1, show, onChange }: {
  label: string; value: number; min: number; max: number; step?: number; show: (value: number) => string; onChange: (value: number) => void;
}) {
  return (
    <label className="field slider">
      <span>{label}<output>{show(value)}</output></span>
      <input type="range" aria-label={label} aria-valuetext={show(value)} min={min} max={max} step={step} value={value}
        style={{ "--done": `${((value - min) / (max - min)) * 100}%` } as React.CSSProperties} onChange={(e) => onChange(e.target.valueAsNumber)} />
    </label>
  );
}

/** An image that opens large. */
export function Picture({ src, alt }: { src: string; alt: string }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" className="picture" title="Open large" onClick={() => setOpen(true)}><img src={src} alt={alt} /></button>
      {open && <Dialog title={alt} onClose={() => setOpen(false)} wide><img className="large" src={src} alt={alt} /></Dialog>}
    </>
  );
}
