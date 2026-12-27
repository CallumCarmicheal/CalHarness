import { useEffect, useRef, useState } from "react";
import { api } from "./api";
import { Diff } from "./Diff";
import { mergeRequest, nameOf, type How, type OwnText, type OwnTextsOf, type Wanted } from "./telling";
import { Icon } from "./icons";
import { Choice, Dialog } from "./ui";

const HOW: Record<How, string> = { "": "As it is", before: "Something before", after: "Something after", replace: "My own text" };
const MARK: Record<How, string> = { "": "", before: "Something before", after: "Something after", replace: "Replaced" };
/** What was typed and not saved. It is here again when the window is, until the page is loaded anew. */
const unsaved = new Map<string, { how: How; text: string }>();

function One({ of, text: t, start, onSaved, onMerge }: { of: OwnTextsOf; text: OwnText; start?: string; onSaved: (all: OwnTextsOf) => void; onMerge: (request: string) => void }) {
  const place = `${of.source} ${t.key}`;
  const [draft, setDraft] = useState(() => (start !== undefined ? { how: "replace" as How, text: start } : unsaved.get(place) ?? { how: t.how, text: t.text }));
  const [diff, setDiff] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const changed = draft.how !== t.how || (draft.how !== "" && draft.text !== t.text);
  useEffect(() => { if (changed) unsaved.set(place, draft); else unsaved.delete(place); }, [changed, draft, place]);
  useEffect(() => setDiff(null), [draft]);
  const put = (body: object, then: { how: How; text: string }) => {
    setBusy(true);
    api<OwnTextsOf>("PUT", `/texts/${encodeURIComponent(of.source)}`, { key: t.key, ...body }).then((all) => { unsaved.delete(place); setDraft(then); setError(""); onSaved(all); }, (e: Error) => setError(e.message)).finally(() => setBusy(false));
  };
  const compare = () => void api<{ changes: string }>("POST", `/texts/${encodeURIComponent(of.source)}`, { key: t.key, ...draft }).then((r) => { setDiff(r.changes); setError(""); }, (e: Error) => setError(e.message));
  // The original is there to start from, instead of an empty box.
  const pick = (how: How) => setDraft((d) => ({ how, text: how === "replace" && !d.text.trim() ? t.original ?? "" : how !== "replace" && d.text === t.original ? "" : d.text }));
  if (t.original === null) return (
    <div className="own-text-body">
      <p className="hint">{of.kind === "plugin" ? "The plugin" : "The server"} has no such text now, so yours is not used. It counts again if the text comes back.</p>
      <pre className="own-text-shown" tabIndex={0}>{t.text}</pre>
      <div className="look-buttons"><button type="button" disabled={busy} onClick={() => put({ how: "" }, { how: "", text: "" })}>Remove mine</button></div>
      {error && <p className="outcome error" role="alert">{error}</p>}
    </div>
  );
  return (
    <div className="own-text-body">
      {t.changes !== undefined && (
        <section className="own-text-news" aria-label="The original has changed">
          <h4><Icon name="warning" size={15} />The original has changed since you wrote yours</h4>
          <Diff text={t.changes} />
          <p className="hint">{t.how !== "replace" ? "Yours still stands around the new original." : t.merged != null ? "Your changes and the new ones are in different places, so they can be put together." : "Both changed the same places, so somebody has to decide. Yours is used until then."}</p>
          <div className="look-buttons">
            {t.how === "replace" && t.merged != null && <button type="button" onClick={() => setDraft({ how: "replace", text: t.merged! })}>Merge</button>}
            {t.how === "replace" && <button type="button" onClick={() => onMerge(mergeRequest(of, t))}>Merge in a chat</button>}
            {t.how === "replace" && <button type="button" disabled={busy} onClick={() => put({ how: "" }, { how: "", text: "" })}>Take the new original</button>}
            <button type="button" disabled={busy} onClick={() => put({ seen: true }, draft)}>{t.how === "replace" ? "Leave mine" : "Seen"}</button>
          </div>
        </section>
      )}
      <Choice label="How" options={HOW} value={draft.how} onChange={pick} />
      {draft.how !== "" && <textarea aria-label="Your text" rows={draft.how === "replace" ? 12 : 4} value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} />}
      {draft.how !== "replace" && <><b className="own-text-title">The original</b><pre className="own-text-shown" tabIndex={0}>{t.original || "Empty"}</pre></>}
      {diff !== null && <Diff text={diff} />}
      {changed && <p className="hint">Saving changes the start of what the model reads, so each chat is read again once.</p>}
      <div className="look-buttons">
        <button type="button" className="primary" disabled={!changed || busy || (draft.how !== "" && !draft.text.trim())} onClick={() => put(draft, draft.how ? draft : { how: "", text: "" })}>Save</button>
        {changed && <button type="button" onClick={() => setDraft({ how: t.how, text: t.text })}>Discard</button>}
        {(draft.how === "replace" || changed) && <button type="button" onClick={compare}>Compare with the original</button>}
      </div>
      {error && <p className="outcome error" role="alert">{error}</p>}
      {t.earlier.length > 0 && <details className="own-text-earlier"><summary>Earlier versions of yours ({t.earlier.length})</summary><ul>{t.earlier.map((e, i) => (
        <li key={i}><span><small>{new Date(e.at).toLocaleString()} · {MARK[e.how]}</small><span className="own-text-start">{e.text.slice(0, 160)}</span></span><button type="button" onClick={() => setDraft({ how: e.how, text: e.text })}>Bring back</button></li>))}</ul></details>}
    </div>
  );
}

/** Every text that the model gets from a plugin or an MCP server, and what the user wants to say instead. */
export function OwnTexts({ wanted, onClose, onMerge, onChanged }: { wanted: Wanted; onClose: () => void; onMerge: (request: string) => void; onChanged: () => void }) {
  const [all, setAll] = useState<OwnTextsOf | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<ReadonlySet<string>>(new Set(wanted.key ? [wanted.key] : []));
  const [words, setWords] = useState("");
  const list = useRef<HTMLUListElement>(null);
  useEffect(() => {
    api<OwnTextsOf>("GET", `/texts/${encodeURIComponent(wanted.source)}`).then((found) => {
      setAll(found);
      if (!wanted.key) setOpen(new Set(found.texts.filter((t) => t.changes !== undefined).slice(0, 1).map((t) => t.key)));
      else if (!found.texts.some((t) => t.key === wanted.key)) setError("There is no such text any more.");
      requestAnimationFrame(() => list.current?.querySelector("[aria-expanded=true]")?.scrollIntoView({ block: "nearest" }));
    }, (e: Error) => setError(e.message));
  }, [wanted]);
  const shown = all?.texts.filter((t) => !words.trim() || `${nameOf(t.key)} ${t.result}`.toLowerCase().includes(words.trim().toLowerCase())) ?? [];
  return (
    <Dialog title={all ? `What ${all.name} tells the model` : "What the model is told"} onClose={onClose} wide className="own-texts">
      <p className="hint">Put something before or after a text, or write your own. {all?.kind === "server" ? "The server" : "The plugin"} itself is not changed, so a new version does not overwrite yours. Names and permissions of tools stay as they are.</p>
      {error && <p className="outcome error" role="alert">{error}</p>}
      {(all?.texts.length ?? 0) > 12 && <input type="search" aria-label="Find a text" placeholder="Find a text" value={words} onChange={(e) => setWords(e.target.value)} />}
      <ul ref={list}>{shown.map((t) => {
        const is = open.has(t.key), typed = unsaved.has(`${all!.source} ${t.key}`);
        return (
          <li key={t.key} className={t.key.split("/").length > 2 ? "inner" : ""}>
            <button type="button" className="fold" aria-expanded={is} onClick={() => { const next = new Set(open); if (is) next.delete(t.key); else next.add(t.key); setOpen(next); }}>
              <Icon name={is ? "down" : "right"} size={13} /><strong>{nameOf(t.key)}</strong>
              {!is && <span className="own-text-start">{t.result.slice(0, 160)}</span>}
              {typed && !is && <em>Not saved</em>}{t.changes !== undefined && <em className="news">Original changed</em>}{t.how && <em>{MARK[t.how]}</em>}
              <small>~{t.tokens.toLocaleString()} tokens</small>
            </button>
            {is && <One of={all!} text={t} start={t.key === wanted.key ? wanted.draft : undefined} onSaved={(next) => { setAll(next); onChanged(); }} onMerge={onMerge} />}
          </li>
        );
      })}</ul>
      {all && !shown.length && <p className="hint">{words ? "Nothing has these words." : "It tells the model nothing."}</p>}
    </Dialog>
  );
}

/** The button that opens it, for the settings. */
export function OwnTextsButton({ source, state, onOpen }: { source: string; state?: { own: number; changed: number }; onOpen: (wanted: Wanted) => void }) {
  return (
    <div className="own-texts-button">
      <button type="button" onClick={() => onOpen({ source })}>What the model is told…</button>
      <small className={state?.changed ? "news" : ""}>{state?.changed ? `The original of ${state.changed === 1 ? "one of your texts" : `${state.changed} of your texts`} has changed` : state?.own ? `${state.own} of your own` : "Read it, add to it or write your own"}</small>
    </div>
  );
}
