import { useEffect, useState } from "react";
import { api } from "./api";
import { Diff } from "./Diff";
import { Icon } from "./icons";
import type { Chat, Rewrite } from "./types";
import { Choice, Dialog, IconButton } from "./ui";

const KINDS = { mine: "My messages", replies: "Replies", thoughts: "Thoughts and their summaries", notes: "Notes of a compaction", title: "The title", files: "Attached texts" };
type Kind = keyof typeof KINDS;
type Item = { n: number; message_id: string; who: string; state: "" | "touched" | "words" | "same" | "changed" | "failed"; note: string; start: string; size: number; changes: string };
type Shown = Rewrite & { items: Item[] };
/** One in each line: "Forge -> Comfy". */
const asLines = (words: Rewrite["words"]) => (words ?? []).map(([a, b]) => `${a} -> ${b}`).join("\n");
const asWords = (lines: string) => lines.split("\n").flatMap((l) => { const at = l.match(/^\s*(.+?)\s*(?:->|→)\s*(.*?)\s*$/); return at ? [[at[1], at[2]]] : []; });
const lasts = (seconds: number) => (seconds < 60 ? "less than a minute" : seconds < 5400 ? `about ${Math.round(seconds / 60)} minute${Math.round(seconds / 60) === 1 ? "" : "s"}` : `about ${Math.round(seconds / 3600)} hours`);

/** What to change, and where. The chat itself stays as it is. */
export function RewriteDialog({ chat, start, onClose, onMade }: { chat: Chat; /** Typed after the command. */ start: string; onClose: () => void; onMade: (fork: string) => void }) {
  const [way, setWay] = useState<"model" | "find">("model");
  const [text, setText] = useState(start);
  const [find, setFind] = useState({ find: "", with: "", words: false, case: false });
  const [what, setWhat] = useState<ReadonlySet<Kind>>(new Set(["mine", "replies", "thoughts", "notes", "title"]));
  const [found, setFound] = useState<{ places: number; texts: number } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const body = () => ({ what: [...what], ...(way === "find" ? { find } : { instruction: text }) });
  const count = way === "find" && find.find ? JSON.stringify(body()) : "";
  useEffect(() => {
    setFound(null);
    if (!count) return;
    let now = true;
    const wait = setTimeout(() => api<{ places: number; texts: number }>("POST", `/chats/${chat.id}/rewrite`, { ...JSON.parse(count), count: true }).then((r) => { if (now) setFound(r); }, () => {}), 250);
    return () => { now = false; clearTimeout(wait); };
  }, [count, chat.id]);
  const go = () => { setBusy(true); api<Chat>("POST", `/chats/${chat.id}/rewrite`, body()).then((made) => onMade(made.id), (e: Error) => { setError(e.message); setBusy(false); }); };
  return (
    <Dialog title="Fork with edits" onClose={onClose} wide className="rewrite">
      <form className="fields" onSubmit={(e) => { e.preventDefault(); go(); }}>
        <p className="hint">This makes a copy of the chat and changes the copy. You see each change before it counts. What tools were called with and what they gave stays as it was.</p>
        <Choice label="How" options={{ model: "By the model", find: "Find and replace" }} value={way} onChange={setWay} />
        {way === "model" ? <textarea autoFocus aria-label="What to change" rows={4} maxLength={4000} placeholder="Replace and rewrite all C++ code in this chat with C#" value={text} onChange={(e) => setText(e.target.value)} /> : <>
          <input autoFocus type="text" aria-label="Find" placeholder="Find" value={find.find} onChange={(e) => setFind({ ...find, find: e.target.value })} />
          <input type="text" aria-label="Replace with" placeholder="Replace with" value={find.with} onChange={(e) => setFind({ ...find, with: e.target.value })} />
          <div className="kinds">
            <label><input type="checkbox" checked={find.words} onChange={(e) => setFind({ ...find, words: e.target.checked })} />Whole words</label>
            <label><input type="checkbox" checked={find.case} onChange={(e) => setFind({ ...find, case: e.target.checked })} />Upper and lower case as typed</label>
          </div>
          {found && <p className="hint" role="status">{found.places ? `${found.places} place${found.places === 1 ? "" : "s"} in ${found.texts} text${found.texts === 1 ? "" : "s"}` : "Nothing has these words"}</p>}
        </>}
        <fieldset className="kinds" aria-label="What may change">{(Object.keys(KINDS) as Kind[]).map((k) => (
          <label key={k}><input type="checkbox" checked={what.has(k)} onChange={(e) => { const next = new Set(what); if (e.target.checked) next.add(k); else next.delete(k); setWhat(next); }} />{KINDS[k]}</label>))}</fieldset>
        {way === "model" && <p className="hint">The model first goes through the whole chat and says what is touched, and by which rules. Nothing is rewritten before you have seen that.</p>}
        {error && <p className="outcome error" role="alert">{error}</p>}
        <div className="look-buttons"><button type="submit" className="primary" disabled={busy || !what.size || (way === "find" ? !found?.places : !text.trim())}>{way === "find" ? "Fork and show the changes" : "Fork and look through it"}</button><button type="button" onClick={onClose}>Cancel</button></div>
      </form>
    </Dialog>
  );
}

const TITLE = { scan: "Looks through the chat", ready: "Ready to rewrite", work: "Rewrites the chat", review: "Changes to look at", done: "Rewritten" };

/** Above the message box of the fork. */
export function RewriteBar({ rewrite, may, onOpen, onDo, onSource }: { rewrite: Rewrite; may: boolean; onOpen: () => void; onDo: (method: string, body?: object) => void; onSource: () => void }) {
  const works = rewrite.phase === "scan" || rewrite.phase === "work", halted = works && !!rewrite.paused;
  return (
    <section className="queue-bar rewrite-bar plan-bar" aria-label="Fork with edits">
      <header>
        <button type="button" className="fold-queue" disabled={works || rewrite.phase === "done"} onClick={onOpen}>
          {works && !halted ? <span className="spinner" /> : <Icon name={halted ? "pause" : rewrite.phase === "done" ? "check" : "edit"} size={14} />}
          <b>{halted ? "Paused" : TITLE[rewrite.phase]}</b>
          {works && <progress max={rewrite.total || 1} value={rewrite.done} aria-hidden />}
          <span>{works ? `${rewrite.done} of ${rewrite.total}${!halted && rewrite.left ? `, ${lasts(rewrite.left)} left` : ""}${halted && !["user", "restart"].includes(rewrite.paused) ? ` · ${rewrite.paused}` : ""}` : rewrite.instruction}</span>
        </button>
        {rewrite.phase === "done" && <button type="button" className="link" onClick={onSource}>The original</button>}
        {may && (rewrite.phase === "ready" || rewrite.phase === "review") && <button type="button" onClick={onOpen}>{rewrite.phase === "ready" ? "Look and start" : "Look at them"}</button>}
        {may && works && <IconButton icon={halted ? "play" : "pause"} size={13} label={halted ? "Go on" : "Pause"} onClick={() => onDo("PATCH", { action: halted ? "go" : "pause" })} />}
        {may && <IconButton icon="close" size={13} label={rewrite.phase === "done" ? "Hide this" : "Stop and keep the copy as it is"} onClick={() => onDo("DELETE")} />}
      </header>
    </section>
  );
}

/** First the rules and what is touched, and later the change in each text. */
export function RewriteReview({ chat, onClose, onGo, onNotice }: { chat: Chat; onClose: () => void; onGo: (message: string) => void; onNotice: (text: string) => void }) {
  const [shown, setShown] = useState<Shown | null>(null);
  const [error, setError] = useState("");
  const [rules, setRules] = useState(""), [words, setWords] = useState("");
  const [byModel, setByModel] = useState<ReadonlySet<number>>(new Set());
  const [off, setOff] = useState<ReadonlySet<number>>(new Set());
  const [hint, setHint] = useState<{ n: number; text: string } | null>(null);
  const path = `/chats/${chat.id}/rewrite`, phase = chat.rewrite?.phase;
  useEffect(() => {
    if (phase === "done" || !phase) return onClose();
    api<Shown>("GET", path).then((all) => { setShown(all); setRules(all.rules); setWords(asLines(all.words)); setByModel(new Set(all.items.filter((i) => i.state !== "words").map((i) => i.n))); setOff(new Set(all.items.filter((i) => (all.phase === "ready" ? i.state !== "touched" && i.state !== "words" : i.state !== "changed")).map((i) => i.n))); }, (e: Error) => setError(e.message));
  }, [phase, path]); // eslint-disable-line react-hooks/exhaustive-deps
  const send = (method: string, body: object, to = path) => api<{ done?: number; left?: number }>(method, to, body).catch((e: Error) => { setError(e.message); return null; });
  const ready = phase === "ready", all = shown?.items ?? [];
  const items = ready ? all : all.filter((i) => i.changes || i.state === "failed" || i.note);
  const taken = items.filter((i) => !off.has(i.n) && (ready || i.changes)).map((i) => i.n);
  const flip = (n: number, on: boolean) => { const next = new Set(off); if (on) next.delete(n); else next.add(n); setOff(next); };
  const apply = () => void send("POST", { taken }, `${path}/apply`).then((r) => { if (r) { onNotice(`${r.done} text${r.done === 1 ? "" : "s"} changed${r.left ? `, ${r.left} left alone because they are different now` : ""}.`); onClose(); } });
  return (
    <Dialog title={ready ? "What will be rewritten" : "What was rewritten"} onClose={onClose} wide className="rewrite">
      {error && <p className="outcome error" role="alert">{error}</p>}
      {(phase === "scan" || phase === "work") && <p className="hint" role="status"><span className="spinner" /> {TITLE[phase]}, {chat.rewrite!.done} of {chat.rewrite!.total}</p>}
      {ready && <label>Words the app replaces by itself, everywhere and at once. One in each line.<textarea rows={Math.min(8, Math.max(2, words.split("\n").length))} placeholder="Forge -> Comfy" value={words} onChange={(e) => setWords(e.target.value)} /></label>}
      {ready && !!shown?.words?.some((w) => w[2]) && <p className="hint">{shown.words.filter((w) => w[2]).map((w) => `${w[0]}: ${w[2]} place${w[2] === 1 ? "" : "s"}`).join(", ")}</p>}
      {ready && <label>Rules for what needs more than that, one in each line. The model goes by them in every text and adds to them.<textarea rows={Math.min(8, Math.max(3, rules.split("\n").length))} value={rules} onChange={(e) => setRules(e.target.value)} /></label>}
      {shown && <p className="hint">{ready ? `${taken.length} of ${items.length} texts are touched, and the model rewrites ${taken.filter((n) => byModel.has(n)).length} of them. In the others only the words are replaced, which takes no time.` : `${items.length ? `${taken.length} of ${items.length} changes are taken.` : "Nothing had to change."}`}</p>}
      <ul>{items.map((i) => (
        <li key={i.n}>
          <label><input type="checkbox" checked={!off.has(i.n)} disabled={!ready && !i.changes} onChange={(e) => flip(i.n, e.target.checked)} /><strong>{i.who}</strong><span>{i.start}</span>
            {ready && !off.has(i.n) && <button type="button" className="link" aria-pressed={byModel.has(i.n)} title={byModel.has(i.n) ? "Press to only replace the words" : "Press to let the model rewrite it"} onClick={(e) => { e.preventDefault(); const next = new Set(byModel); if (!next.delete(i.n)) next.add(i.n); setByModel(next); }}>{byModel.has(i.n) ? "By the model" : "Only the words"}</button>}
            {i.message_id && <IconButton icon="toEnd" size={13} label="Go to this message" onClick={(e) => { e.preventDefault(); onGo(i.message_id); }} />}</label>
          {i.note && <p className="outcome">{i.note}</p>}
          {!ready && i.changes && <Diff text={i.changes} />}
          {!ready && !shown?.find && (hint?.n === i.n ? (
            <form onSubmit={(e) => { e.preventDefault(); setHint(null); void send("PATCH", { action: "again", n: i.n, hint: hint.text }); }}>
              <input autoFocus type="text" aria-label="What to do differently here" placeholder="What to do differently here" value={hint.text} onChange={(e) => setHint({ n: i.n, text: e.target.value })} /><button type="submit">Again</button></form>
          ) : <button type="button" className="link" onClick={() => setHint({ n: i.n, text: "" })}>Differently…</button>)}
        </li>))}</ul>
      {shown && phase !== "scan" && phase !== "work" && <div className="look-buttons">
        {ready ? <button type="button" className="primary" disabled={!taken.length} onClick={() => void send("PATCH", { action: "write", rules, chosen: taken, words: asWords(words), plain: taken.filter((n) => !byModel.has(n)) }).then((r) => r && onClose())}>Rewrite {taken.length} text{taken.length === 1 ? "" : "s"}</button>
          : <button type="button" className="primary" onClick={apply}>{taken.length ? `Change ${taken.length} text${taken.length === 1 ? "" : "s"}` : "Leave all as it is"}</button>}
        <button type="button" onClick={onClose}>Later</button>
      </div>}
    </Dialog>
  );
}
