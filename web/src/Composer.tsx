import { useContext, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { Attachments } from "./Attachments";
import { ContextBreakdown, short } from "./ContextBreakdown";
import { MenuContext, type MenuItem } from "./ContextMenu";
import { upload } from "./upload";
import type { Attachment, ChatSize } from "./types";
import { IconButton } from "./ui";

const CHARS_PER_TOKEN = 3.7;
const IMAGE_TOKENS = 1000;

function Meter({ size, draft, onDetails }: { size: ChatSize | null; draft: number; onDetails: () => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false);
    document.addEventListener("mousedown", away);
    return () => document.removeEventListener("mousedown", away);
  }, [open]);
  if (!size?.context_length || !size.room) return null;
  const mine = Math.round(draft * size.scale);
  const used = size.tokens + mine;
  const over = used > size.room;
  const near = used > size.room * 0.85;
  const label = `About ${used.toLocaleString()} of ${size.context_length.toLocaleString()} tokens`;
  return (
    <div className={`meter ${near ? "near" : ""}`} ref={ref}
      onKeyDown={(e) => { if (open && e.key === "Escape") { e.stopPropagation(); setOpen(false); ref.current?.querySelector("button")?.focus(); } }}>
      <span role="meter" aria-label="Context used" aria-valuemin={0} aria-valuemax={size.context_length} aria-valuenow={Math.min(used, size.context_length)} aria-valuetext={label}
        style={{ "--done": `${Math.min(100, (used / size.context_length) * 100)}%` } as React.CSSProperties} />
      <small>
        {size.left_out > 0 ? "The oldest messages are left out. " : over ? "Too long: the oldest messages will be left out. " : near ? "Almost full. " : ""}
        {short(used)} / {short(size.context_length)}
      </small>
      <button type="button" aria-label="Show what fills the context" title={`${label}. Click to see what fills it.`} aria-expanded={open} onClick={() => setOpen(!open)} />
      {open && (
        <section className="popover" role="dialog" aria-label="Context">
          <h3>Context</h3>
          <ContextBreakdown size={size} draft={mine} onDetails={() => { setOpen(false); onDetails(); }} />
        </section>
      )}
    </div>
  );
}

function savedFiles(key: string): Attachment[] {
  try {
    return JSON.parse(sessionStorage.getItem(key) ?? "[]") as Attachment[];
  } catch {
    return [];
  }
}

export function Composer({ chatId, running, blind, size, sendKey, children, onSend, onStop, onError, onDetails, onLook }: {
  chatId: string | null; running: boolean; blind: boolean; size: ChatSize | null;
  sendKey: "enter" | "ctrl"; onSend: (text: string, files: Attachment[]) => Promise<boolean>; onStop: () => void; onError: (text: string) => void; onDetails: () => void; /** The menu for how this box looks. */ onLook: MenuItem[]; children: ReactNode;
}) {
  const openMenu = useContext(MenuContext);
  const key = `draft:${chatId ?? "new"}`;
  const [text, setText] = useState(() => sessionStorage.getItem(key) ?? "");
  const [files, setFiles] = useState(() => savedFiles(`files:${key}`));
  const [uploading, setUploading] = useState(0);
  const [dragging, setDragging] = useState(false);
  const box = useRef<HTMLTextAreaElement>(null);
  const picker = useRef<HTMLInputElement>(null);

  useLayoutEffect(() => {
    const el = box.current!;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [text]);
  useEffect(() => {
    try {
      if (files.length) sessionStorage.setItem(`files:${key}`, JSON.stringify(files));
      else sessionStorage.removeItem(`files:${key}`);
    } catch {
      // Too large to keep over a reload. It is still attached.
    }
  }, [files, key]);

  const change = (value: string) => {
    setText(value);
    if (value) sessionStorage.setItem(key, value);
    else sessionStorage.removeItem(key);
  };
  const add = async (list: File[]) => {
    setUploading((n) => n + list.length);
    for (const file of list) {
      try {
        const part = await upload(file);
        setFiles((old) => [...old, part]);
      } catch (error) {
        onError((error as Error).message);
      }
      setUploading((n) => n - 1);
    }
  };
  const addRef = useRef(add);
  addRef.current = add;

  // Files can be dropped anywhere. Without this the browser would leave the app to open them.
  useEffect(() => {
    let leaving: number | undefined;
    const over = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes("Files")) return;
      e.preventDefault();
      setDragging(true);
      clearTimeout(leaving);
      leaving = window.setTimeout(() => setDragging(false), 300);
    };
    const drop = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes("Files")) return;
      e.preventDefault();
      setDragging(false);
      if (!document.querySelector("dialog[open]")) void addRef.current([...e.dataTransfer.files]);
    };
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      clearTimeout(leaving);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, []);

  const ready = (!!text.trim() || files.length > 0) && !uploading;
  const send = async () => {
    if (!ready || running) return;
    const [oldText, oldFiles] = [text, files];
    change("");
    setFiles([]);
    if (!(await onSend(oldText, oldFiles))) {
      change(oldText);
      setFiles(oldFiles);
    }
  };
  const draft = text.length / CHARS_PER_TOKEN
    + files.reduce((n, f) => n + (f.type === "image" ? IMAGE_TOKENS : f.text.length / CHARS_PER_TOKEN), 0);

  return (
      <form className={`composer ${dragging ? "dragging" : ""}`} onContextMenu={(e) => openMenu(e, onLook)} onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <Attachments files={files} onRemove={(at) => setFiles(files.filter((_, i) => i !== at))} />
        {blind && files.some((f) => f.type === "image") && <p className="hint">This model cannot see images. It is only told their names.</p>}
        {uploading > 0 && <p className="hint" role="status">Adding {uploading === 1 ? "a file" : `${uploading} files`}…</p>}
        <textarea ref={box} id="composer" rows={1} value={text} autoFocus aria-label="Message" placeholder={dragging ? "Drop to attach" : "Write a message"}
          onChange={(e) => change(e.target.value)}
          onPaste={(e) => {
            // Copied cells and pages come with a picture of themselves; their text is what is wanted.
            if (!e.clipboardData.files.length || e.clipboardData.types.includes("text/plain")) return;
            e.preventDefault();
            void add([...e.clipboardData.files]);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (sendKey === "enter" ? !e.shiftKey : e.ctrlKey || e.metaKey) && !e.nativeEvent.isComposing) {
              e.preventDefault();
              void send();
            }
          }} />
        <div className="composer-row">
          <input ref={picker} type="file" multiple hidden aria-label="Files to attach"
            onChange={(e) => { void add([...(e.target.files ?? [])]); e.target.value = ""; }} />
          <IconButton icon="clip" label="Attach images or text files" className="attach" onClick={() => picker.current!.click()} />
          {children}
          <Meter size={size} draft={Math.round(draft)} onDetails={onDetails} />
          {running
            ? <IconButton icon="stop" label="Stop (Esc)" className="round" onClick={onStop} />
            : <IconButton icon="send" label={sendKey === "enter" ? "Send (Enter)" : "Send (Ctrl+Enter)"} className="round" type="submit" disabled={!ready} size={18} />}
        </div>
      </form>
  );
}
