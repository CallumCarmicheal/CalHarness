import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from "react";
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
