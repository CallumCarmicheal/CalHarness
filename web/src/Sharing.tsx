import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import type { Shown } from "./SharedPage";
import { Choice, Confirm, CopyButton, Dialog, Field, Group, IconButton, Switch, type ConfirmRequest } from "./ui";
import { People, useMe } from "./Users";

export type Link = { token: string; kind: "chat" | "file"; target: string; name: string; access: "open" | "login" | "password"; options: Shown; messages: number; /** Sub-agents that are in it. */ agents: number; created_at: number; updated_at: number; expires_at: number | null; over: boolean; /** Its address for the whole internet, while there is one. */ public: string | null; /** Why that does not open on this computer. */ trouble?: string };
type Kind = "workspace" | "folder" | "chat" | "file";

const ACCESS = { open: "Anyone with the link", login: "Signed-in users", password: "With a password" };
const THINKING = { on: "Shown", off: "Hidden" };
const TOOLS: Record<Shown["tools"], string> = { full: "Everything", summaries: "Each, without contents", summary: "One summary", none: "Hidden" };
const TOOL_HINTS: Record<Shown["tools"], string> = {
  full: "Every tool call, with what the tool was given and what came back.", summaries: "Which tools were used and how it went, but not what went in or came out.",
  summary: "One line for all the work before an answer.", none: "Only the answers. Pictures that a tool made are still shown.",
};
const DAYS = { "": "Never", 1: "After a day", 7: "After a week", 30: "After 30 days", 365: "After a year" };
const START: Shown = { thinking: true, tools: "full", notes: true, versions: false, raw: false, agents: false };
const remembered = (): Shown => { try { return { ...START, ...JSON.parse(localStorage.getItem("shared-options") ?? "{}") }; } catch { return START; } };
const addressOf = (l: Link) => `${location.origin}/s/${l.token}`;
const day = (at: number) => new Date(at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

/** How many sub-agents a chat has. */
function useAgents(chat: string): number {
  const [count, setCount] = useState(0);
  useEffect(() => { if (chat) api<unknown[]>("GET", `/chats/${chat}/agents`).then((a) => setCount(a.length), () => {}); }, [chat]);
  return count;
}

function WhatToShow({ value, agents, onChange }: { value: Shown; agents: number; onChange: (next: Shown) => void }) {
  return (
    <>
      <Choice label="Thinking" options={THINKING} value={value.thinking ? "on" : "off"} onChange={(v) => onChange({ ...value, thinking: v === "on" })} />
      <div><Choice label="Tool calls" options={TOOLS} value={value.tools} onChange={(tools) => onChange({ ...value, tools })} /><p className="hint">{TOOL_HINTS[value.tools]}</p></div>
      {agents > 0 && <Switch label={agents === 1 ? "Its sub-agent" : `Its ${agents} sub-agents`} hint="The whole chat of each, to open from where it was started and from a list at the top. What you choose here counts for them too." checked={!!value.agents} onChange={(on) => onChange({ ...value, agents: on })} />}
      <Switch label="Notes of compactions" hint="Where the chat was compacted, with what the model kept of the messages before. They can repeat what you hide above, such as the result of a tool." checked={value.notes !== false} onChange={(notes) => onChange({ ...value, notes })} />
      <Switch label="Previous and next versions" hint="Other versions of replies and messages, to page through. Without it, only the ones on screen now." checked={value.versions} onChange={(versions) => onChange({ ...value, versions })} />
      <Switch label="Raw data" hint="The source text of each message, its numbers, attached files in full, and facts that were sent along. What is hidden above stays hidden." checked={value.raw} onChange={(raw) => onChange({ ...value, raw })} />
    </>
  );
}

/** Everything about letting others see something. */
export function ShareDialog({ kind, id, name, onClose }: { kind: Kind; id: string; name: string; onClose: () => void }) {
  const { alone } = useMe();
  const tabs = [...(kind === "chat" || kind === "file" ? ["link" as const] : []), ...(kind === "chat" ? ["file" as const] : []), ...(kind !== "file" && !alone ? ["people" as const] : [])];
  const [tab, setTab] = useState(tabs[0]);
  const names = { link: "Link", file: "HTML or PDF", people: "People here" };
  return (
    <Dialog title={`Share “${name}”`} className="share-dialog" onClose={onClose}>
      {tabs.length > 1 && <div className="share-tabs" role="tablist">{tabs.map((t) => <button key={t} type="button" role="tab" aria-selected={t === tab} onClick={() => setTab(t)}><Icon name={t === "link" ? "link" : t === "file" ? "save" : "user"} size={15} />{names[t]}</button>)}</div>}
      {tab === "link" && kind !== "workspace" && kind !== "folder" && <Links kind={kind} id={id} />}
      {tab === "file" && <AsFile id={id} />}
      {tab === "people" && kind !== "file" && <People kind={kind} id={id} />}
    </Dialog>
  );
}

function LinkRow({ link: l, onChange, onError, named = false }: { link: Link; onChange: (links: Link[]) => void; onError: (text: string) => void; /** Says what it is to. */ named?: boolean }) {
  const [confirm, setConfirm] = useState<ConfirmRequest | null>(null);
  const [busy, setBusy] = useState(false);
  const [opening, setOpening] = useState(false);
  const { computer } = useMe();
  const publish = (on: boolean, again = false) => { setOpening(on); act(api<{ links: Link[] }>("POST", `/links/${l.token}/public`, { on, again }).finally(() => setOpening(false))); };
  const act = (work: Promise<{ links: Link[] }>) => { setBusy(true); void work.then((r) => onChange(r.links), (e: Error) => onError(e.message)).finally(() => setBusy(false)); };
  const facts = [ACCESS[l.access], ...(l.kind === "chat" ? [`${l.messages} message${l.messages === 1 ? "" : "s"} as of ${day(l.updated_at)}`, ...(l.agents ? [`${l.agents} sub-agent${l.agents === 1 ? "" : "s"}`] : [])] : []), l.over ? "Over" : l.expires_at ? `Until ${day(l.expires_at)}` : ""].filter(Boolean);
  return (
    <li className={l.over ? "over" : ""}>
      <Icon name={l.access === "open" ? "link" : l.access === "login" ? "user" : "lock"} size={16} />
      <span>{named && <b>{l.name ?? "Deleted"}</b>}<a href={addressOf(l)} target="_blank" rel="noreferrer">{addressOf(l)}</a><small>{facts.join(", ")}</small>
        {opening && <small role="status">Opening a way in through Cloudflare. The first time takes a minute…</small>}
      </span>
      <CopyButton label="Copy the link" text={() => addressOf(l)} />
      {computer && l.access !== "login" && !l.over && !l.public && <IconButton icon="globe" size={15} label="Open it to the internet for a while" disabled={busy} onClick={() => setConfirm({
        title: "Open this link to the internet?", action: "Open it",
        text: `${l.access === "password" ? "Whoever has the address and the password can read it from anywhere." : "Whoever has the address can read it from anywhere, without a password."} Only this link can be reached, not CalHarness itself. It goes through Cloudflare, with an address that ends when you stop it or CalHarness closes. The first time, Cloudflare's program for it is downloaded (about 60 MB).`,
        run: () => publish(true),
      })} />}
      {l.kind === "chat" && <IconButton icon="retry" size={15} label={l.public ? "Update it to the chat as it is now, for both addresses" : "Update it to the chat as it is now"} disabled={busy} onClick={() => act(api("PATCH", `/links/${l.token}`, { update: true }))} />}
      <IconButton icon="trash" size={15} label="Take the link back" disabled={busy} onClick={() => setConfirm({ title: "Take this link back?", action: "Take back", text: `It stops working at once, for everyone who has it.${l.public ? " So does its address on the internet." : ""}`, run: () => act(api("DELETE", `/links/${l.token}`)) })} />
      {l.public && <div className="public-link">
        <Icon name="globe" size={16} />
        <a href={l.public} target="_blank" rel="noreferrer">{l.public.replace("https://", "")}</a>
        <CopyPublic address={l.public} />
        <button type="button" className="new-address" disabled={busy} title="For when this address does not work" onClick={() => setConfirm({ title: "Get a new address?", action: "New address", text: "The tunnel is opened again with another address. The one there is now stops working, also for other links that are open to the internet.", run: () => publish(true, true) })}>New address</button>
        <button type="button" className="stop-public" disabled={busy} onClick={() => setConfirm({ title: "Close this address?", action: "Close it", text: "Nobody can open the link from the internet any more. If you open it again later, it can get another address, so you would have to send that to everyone again.", run: () => publish(false) })}><Icon name="stop" size={13} />Stop</button>
        {l.trouble && <small role="status">{l.trouble}</small>}
      </div>}
      {confirm && <Confirm request={confirm} onClose={() => setConfirm(null)} />}
    </li>
  );
}

function CopyPublic({ address }: { address: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => { if (copied) { const timer = setTimeout(() => setCopied(false), 1500); return () => clearTimeout(timer); } }, [copied]);
  return <button type="button" className="copy-public" aria-label="Copy the public address" onClick={() => void navigator.clipboard.writeText(address).then(() => setCopied(true), () => {})}><Icon name={copied ? "check" : "copy"} size={14} />{copied ? "Copied" : "Copy"}</button>;
}

function Links({ kind, id }: { kind: "chat" | "file"; id: string }) {
  const { alone } = useMe();
  const [links, setLinks] = useState<Link[]>([]);
  const [error, setError] = useState("");
  const [access, setAccess] = useState<Link["access"]>("open");
  const [password, setPassword] = useState("");
  const [days, setDays] = useState("");
  const [shown, setShown] = useState(remembered);
  const [made, setMade] = useState("");
  const agents = useAgents(kind === "chat" ? id : "");
  useEffect(() => { api<{ links: Link[] }>("GET", `/links?kind=${kind}&target=${id}`).then((r) => setLinks(r.links), (e: Error) => setError(e.message)); }, [kind, id]);
  const make = () => {
    setError("");
    if (kind === "chat") localStorage.setItem("shared-options", JSON.stringify(shown));
    api<{ token: string; links: Link[] }>("POST", "/links", { kind, target: id, access, password: access === "password" ? password : undefined, days: days ? Number(days) : null, options: shown }).then(async (r) => {
      setLinks(r.links);
      setPassword("");
      const copied = await navigator.clipboard.writeText(`${location.origin}/s/${r.token}`).then(() => true, () => false);
      setMade(copied ? "The link is made and copied." : "The link is made.");
    }, (e: Error) => setError(e.message));
  };
  return (
    <form onSubmit={(e) => { e.preventDefault(); make(); }}>
      {links.length > 0 && <ul className="links" aria-label="Links">{links.map((l) => <LinkRow key={l.token} link={l} onChange={(all) => { setLinks(all); setMade(""); }} onError={setError} />)}</ul>}
      {links.length > 0 && <h3>Another link</h3>}
      <Choice label="Who can open it" options={ACCESS} value={access} onChange={setAccess} />
      {access === "login" && <p className="hint">{alone ? "Nobody has to sign in here yet, so for now this is the same as anyone. Set up accounts in the settings, under Users." : "Everyone with an account on this CalHarness."}</p>}
      {access === "password" && <Field label="Password of the link" hint="At least 4 characters. Only a bcrypt hash is kept, so it cannot be looked up later."><input type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>}
      {kind === "chat" && <WhatToShow agents={agents} value={shown} onChange={setShown} />}
      <Field label="It stops working"><select value={days} onChange={(e) => setDays(e.target.value)}>{Object.entries(DAYS).sort(([a], [b]) => Number(a) - Number(b)).map(([n, text]) => <option key={n} value={n}>{text}</option>)}</select></Field>
      <p className="hint">{kind === "chat" ? "The link shows the chat as it is now. What you write later is only shown once you update the link." : "The link shows the file as it is at that time, also after changes."} It opens on this computer. To send it to others, press the globe beside the link once it is made.</p>
      {error && <p className="outcome error" role="alert">{error}</p>}
      <footer>{made && <span className="hint" role="status">{made}</span>}<button type="submit" className="primary" disabled={access === "password" && password.length < 4}>Make a link</button></footer>
    </form>
  );
}

function AsFile({ id }: { id: string }) {
  const [shown, setShown] = useState(remembered);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const agents = useAgents(id);
  const save = async (kind: "html" | "pdf") => {
    localStorage.setItem("shared-options", JSON.stringify(shown));
    setBusy(kind);
    setError("");
    try {
      const answer = await fetch(`/api/chats/${id}/copy.${kind}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ options: shown }) });
      if (!answer.ok) throw new Error((await answer.json().catch(() => ({}))).error ?? "The file could not be made.");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(await answer.blob());
      link.download = decodeURIComponent(answer.headers.get("content-disposition")?.split("''")[1] ?? `chat.${kind}`);
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
    } catch (e) {
      setError((e as Error).message);
    }
    setBusy("");
  };
  return (
    <form onSubmit={(e) => e.preventDefault()}>
      <WhatToShow agents={agents} value={shown} onChange={setShown} />
      <p className="hint">The HTML file holds everything it needs, also the pictures, and works without CalHarness. In the PDF all that is shown is unfolded, and other versions are not in it.</p>
      {error && <p className="outcome error" role="alert">{error}</p>}
      <footer><button type="button" disabled={!!busy} onClick={() => void save("pdf")}>{busy === "pdf" ? "Printing…" : "Export as PDF"}</button><button type="button" className="primary" disabled={!!busy} onClick={() => void save("html")}>{busy === "html" ? "Writing…" : "Export as HTML"}</button></footer>
    </form>
  );
}

/** All links of this user, in the settings. */
export function LinksGroup() {
  const [links, setLinks] = useState<Link[] | null>(null);
  const [error, setError] = useState("");
  const load = () => api<{ links: Link[] }>("GET", "/links").then((r) => setLinks(r.links), (e: Error) => setError(e.message));
  useEffect(() => void load(), []);
  return (
    <Group title="Shared links">
      {error && <p className="outcome error" role="alert">{error}</p>}
      {links?.length ? <ul className="links">{links.map((l) => <LinkRow key={l.token} link={l} named onChange={() => void load()} onError={setError} />)}</ul>
        : links && <p className="hint">You have shared nothing with a link. Choose Share in the menu of a chat, or on the page of a file in the Library.</p>}
    </Group>
  );
}
