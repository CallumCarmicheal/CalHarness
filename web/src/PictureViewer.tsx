import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Icon } from "./icons";
import { ATTACH } from "./LibraryView";
import { localPath } from "./localImages";
import { picturesOf } from "./tips";
import type { Attachment } from "./types";
import { IconButton } from "./ui";
import { upload } from "./upload";

type Shown = { src: string; alt: string };
type View = { k: number; x: number; y: number };
/** Pictures of replies, attachments, tool results and the Library. Not those that are a link or part of another button. */
const WHERE = ".openui-block img, .message .markdown img, .picture img";
const SMALLEST = 48; // Below that it is an icon.

function pictureAt(target: EventTarget | null): HTMLImageElement | null {
  if (!(target instanceof Element)) return null;
  const el = target.matches("button.picture") ? target.querySelector("img") : target;
  if (!(el instanceof HTMLImageElement) || !el.matches(WHERE) || el.closest("a[href], button:not(.picture)")) return null;
  return el.complete && el.naturalWidth >= SMALLEST ? el : null;
}

const nameOf = ({ src, alt }: Shown) => (localPath(src) ?? "").split(/[\\/]/).pop() || (/\.(png|jpe?g|webp|gif|avif|bmp|svg)$/i.test(alt) ? alt : `${alt.replace(/[^\p{L}\p{N} _-]+/gu, "").trim().slice(0, 60) || "Picture"}.png`);

/** Opens any picture of a chat over the whole window, with the others of the same message beside it. */
export function PictureViewer({ onAsk, blind, onError }: { /** Missing where the user may not write. */ onAsk?: (text: string, files: Attachment[], context?: string) => Promise<boolean>; blind: boolean; onError: (text: string) => void }) {
  const [open, setOpen] = useState<{ all: Shown[]; at: number; mine: boolean } | null>(null);
  useEffect(() => {
    const show = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent && (!(e.target instanceof HTMLImageElement) || (e.key !== "Enter" && e.key !== " "))) return;
      if (e instanceof MouseEvent && (e.button || e.ctrlKey || e.metaKey || e.shiftKey)) return;
      const el = pictureAt(e.target);
      if (!el) return;
      e.preventDefault();
      e.stopPropagation(); // The gallery of the visual replies has a window of its own.
      const around = el.closest("article.message, .made-all, .openui-block, .attachments") ?? el.parentElement!;
      const all: Shown[] = picturesOf(el).map((src) => ({ src: new URL(src, location.href).href, alt: el.alt })); // Of a reference, all it stands for.
      if (!all.length) for (const img of around.querySelectorAll<HTMLImageElement>(WHERE)) {
        if ((pictureAt(img) || (!img.complete && img.loading === "lazy")) && !all.some((s) => s.src === img.src)) all.push({ src: img.src, alt: img.alt });
      }
      setOpen({ all, at: Math.max(0, all.findIndex((s) => s.src === el.src)), mine: !!el.closest(".composer") });
    };
    document.addEventListener("click", show, true);
    document.addEventListener("keydown", show, true);
    return () => { document.removeEventListener("click", show, true); document.removeEventListener("keydown", show, true); };
  }, []);
  return open && <Spotlight {...open} onAsk={open.mine ? undefined : onAsk} blind={blind} onError={onError} onAt={(at) => setOpen({ ...open, at })} onClose={() => setOpen(null)} />;
}

function Spotlight({ all, at, blind, onAsk, onAt, onClose, onError }: { all: Shown[]; at: number; blind: boolean; onAsk?: (text: string, files: Attachment[], context?: string) => Promise<boolean>; onAt: (at: number) => void; onClose: () => void; onError: (text: string) => void }) {
  const now = all[at];
  const dialog = useRef<HTMLDialogElement>(null), stage = useRef<HTMLDivElement>(null), field = useRef<HTMLTextAreaElement>(null);
  const [size, setSize] = useState<{ src: string; w: number; h: number } | null>(null);
  const [room, setRoom] = useState({ w: 0, h: 0 });
  const [view, setView] = useState<View | null>(null); // Null fits it into the window.
  const [asking, setAsking] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const fingers = useRef(new Map<number, { x: number; y: number }>());
  const moved = useRef(false);

  useEffect(() => { const el = dialog.current!; el.showModal(); return () => el.close(); }, []);
  useLayoutEffect(() => {
    const el = stage.current!;
    const look = () => setRoom({ w: el.clientWidth, h: el.clientHeight });
    const watch = new ResizeObserver(look);
    look();
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  useEffect(() => { setView(null); setSaid(""); }, [at]);
  useEffect(() => { if (asking) field.current?.focus(); }, [asking]);
  useEffect(() => { if (!said) return; const timer = setTimeout(() => setSaid(""), 2500); return () => clearTimeout(timer); }, [said]);

  const known = size?.src === now.src ? size : null;
  const fit = known ? Math.min(1, room.w / known.w, room.h / known.h) : 1;
  const { k, x, y } = view ?? { k: fit, x: 0, y: 0 };
  /** Goes to a size and keeps what is at the point where it is. The point counts from the middle. */
  const zoom = (to: number, px = 0, py = 0) => {
    if (!known) return;
    const next = Math.min(Math.max(to, fit), Math.max(8, fit));
    setView(next <= fit * 1.001 ? null : within({ k: next, x: px - (px - x) * (next / k), y: py - (py - y) * (next / k) }));
  };
  const within = (v: View): View => {
    const most = (full: number, free: number) => Math.max(0, (full * v.k - free) / 2);
    const mx = most(known!.w, room.w), my = most(known!.h, room.h);
    return { k: v.k, x: Math.min(mx, Math.max(-mx, v.x)), y: Math.min(my, Math.max(-my, v.y)) };
  };
  const zoomRef = useRef(zoom);
  zoomRef.current = zoom;
  const kRef = useRef(k);
  kRef.current = k;
  const point = (e: { clientX: number; clientY: number }) => {
    const box = stage.current!.getBoundingClientRect();
    return [e.clientX - box.left - box.width / 2, e.clientY - box.top - box.height / 2] as const;
  };
  useEffect(() => {
    // Not passive, so that the page behind does not scroll or zoom.
    const el = stage.current!;
    const wheel = (e: WheelEvent) => { e.preventDefault(); zoomRef.current(kRef.current * Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.0016)), ...point(e)); };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, []);

  const move = (e: React.PointerEvent) => {
    const old = fingers.current.get(e.pointerId);
    if (!old) return;
    const others = [...fingers.current].filter(([id]) => id !== e.pointerId).map(([, p]) => p);
    if (!moved.current && Math.hypot(e.clientX - old.x, e.clientY - old.y) < 4) return;
    moved.current = true;
    fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (others.length) {
      const gap = (p: { x: number; y: number }) => Math.hypot(p.x - others[0].x, p.y - others[0].y) || 1;
      zoom(k * (gap({ x: e.clientX, y: e.clientY }) / gap(old)), ...point({ clientX: (e.clientX + others[0].x) / 2, clientY: (e.clientY + others[0].y) / 2 }));
    } else if (view && known) setView(within({ k, x: x + e.clientX - old.x, y: y + e.clientY - old.y }));
  };
  const lift = (e: React.PointerEvent) => {
    const here = fingers.current.delete(e.pointerId);
    if (!here || moved.current || fingers.current.size) return;
    if (!(e.target instanceof HTMLImageElement)) return onClose();
    if (view) setView(null);
    else zoom(fit < 1 ? 1 : 2, ...point(e));
  };
  const step = (by: number) => all.length > 1 && onAt((at + by + all.length) % all.length);

  const file = async () => {
    const blob = await fetch(now.src).then((r) => { if (!r.ok) throw new Error(); return r.blob(); }).catch(() => { throw new Error("The picture could not be fetched from where it is."); });
    return upload(new File([blob], nameOf(now), { type: blob.type || "image/png" }));
  };
  const path = localPath(now.src);
  const attach = async (send: boolean) => {
    if (busy || (send && !text.trim())) return;
    setBusy(true);
    try {
      const part = await file();
      if (!send) window.dispatchEvent(new CustomEvent(ATTACH, { detail: part }));
      else if (!(await onAsk!(text.trim(), [part], path ? `The attached picture is this file: ${path}` : undefined))) return setBusy(false);
      onClose();
    } catch (error) {
      setBusy(false);
      onError((error as Error).message);
      setSaid((error as Error).message);
    }
  };
  const copy = async () => {
    try {
      // The clipboard takes PNG only.
      const png = createImageBitmap(await (await fetch(now.src)).blob()).then((bitmap) => {
        const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
        canvas.getContext("2d")!.drawImage(bitmap, 0, 0);
        return canvas.convertToBlob({ type: "image/png" });
      });
      await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
      setSaid("Picture copied");
    } catch { setSaid("The picture could not be copied"); }
  };

  return (
    <dialog ref={dialog} className="spotlight" aria-label={now.alt || "Picture"}
      onCancel={(e) => { e.preventDefault(); if (asking) setAsking(false); else onClose(); }}
      onKeyDown={(e) => {
        const typing = e.target instanceof HTMLTextAreaElement;
        if (e.key === "Escape" || !typing) e.stopPropagation(); // Nothing behind it is meant.
        if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
        const run = { ArrowLeft: () => step(-1), ArrowRight: () => step(1), "+": () => zoom(k * 1.4), "=": () => zoom(k * 1.4), "-": () => zoom(k / 1.4), "0": () => setView(null), "1": () => zoom(1), f: () => onAsk && setAsking(true) }[e.key];
        if (run) { e.preventDefault(); run(); }
      }}>
      <header>
        <div><b>{now.alt || nameOf(now)}</b>
          <small title={path ?? undefined}>{[all.length > 1 && `${at + 1} of ${all.length}`, known && `${known.w} × ${known.h}`, path && nameOf(now)].filter(Boolean).join(" · ")}</small></div>
        <span role="status">{said}</span>
        <button type="button" className="zoom" title={view ? "Fit into the window (0)" : "Show at its real size (1)"} disabled={!known || (!view && fit === 1)} onClick={() => (view ? setView(null) : zoom(1))}>{Math.round(k * 100)}%</button>
        {path && <IconButton icon="link" label="Copy the path" onClick={() => void navigator.clipboard.writeText(path).then(() => setSaid("Path copied"))} />}
        <IconButton icon="copy" label="Copy the picture" onClick={() => void copy()} />
        <a className="icon-button" href={now.src} download={nameOf(now)} aria-label="Save the picture" title="Save the picture"><Icon name="save" /></a>
        <IconButton icon="close" label="Close (Esc)" autoFocus onClick={onClose} />
      </header>
      <div ref={stage} className={`stage-of-one ${view ? "large" : ""}`}
        onPointerDown={(e) => { if (e.button) return; if (!fingers.current.size) moved.current = false; fingers.current.set(e.pointerId, { x: e.clientX, y: e.clientY }); }}
        onPointerMove={move} onPointerUp={lift} onPointerCancel={(e) => fingers.current.delete(e.pointerId)} onPointerLeave={(e) => fingers.current.delete(e.pointerId)}>
        <img key={now.src} src={now.src} alt={now.alt} draggable={false} onLoad={(e) => setSize({ src: now.src, w: e.currentTarget.naturalWidth || 800, h: e.currentTarget.naturalHeight || 600 })}
          style={known ? { width: known.w * k, height: known.h * k, transform: `translate(${x}px, ${y}px)` } : { visibility: "hidden" }} />
      </div>
      {all.length > 1 && <>
        <IconButton icon="left" size={22} className="turn before" label="Previous picture (←)" onClick={() => step(-1)} />
        <IconButton icon="right" size={22} className="turn after" label="Next picture (→)" onClick={() => step(1)} />
      </>}
      <footer>
        {all.length > 1 && <div className="film" role="group" aria-label="Pictures of this message">
          {all.map((p, i) => <button key={p.src} type="button" aria-pressed={i === at} aria-label={`${i + 1}. ${p.alt || "Picture"}`} ref={(el) => { if (i === at) el?.scrollIntoView({ block: "nearest", inline: "nearest" }); }} onClick={() => onAt(i)}><img src={p.src} alt="" /></button>)}
        </div>}
        {onAsk && (asking ? (
          <form onSubmit={(e) => { e.preventDefault(); void attach(true); }}>
            <textarea ref={field} rows={2} value={text} aria-label="Follow-up about this picture" placeholder="Ask or say something about this picture" onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); void attach(true); } }} />
            {blind && <p className="hint">This model cannot see images. It is only told the name and path.</p>}
            <div><button type="button" disabled={busy} onClick={() => void attach(false)}>Attach to my message instead</button>
              <button type="submit" className="primary" disabled={busy || !text.trim()}>{busy ? "Sending…" : "Send"}</button></div>
          </form>
        ) : <button type="button" className="follow" onClick={() => setAsking(true)}><Icon name="compose" size={15} />Follow up</button>)}
      </footer>
    </dialog>
  );
}
