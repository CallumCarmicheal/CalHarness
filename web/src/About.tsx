import { useEffect, useState } from "react";
import { api } from "./api";
import { Icon } from "./icons";
import { CopyButton, Group } from "./ui";

type About = { version: string; commit: string; date: string; changed: boolean; release: boolean; python: string; data: string; started: number; can_restart: boolean };
export type Lost = { replies: number; jobs: number; temporary: number };

/** What a restart would cut off, in words. */
export const lostWords = (lost: Lost) => [[lost.replies, "reply that is being written", "replies that are being written"], [lost.jobs, "picture or other job that is running", "pictures or other jobs that are running"], [lost.temporary, "temporary chat", "temporary chats"]]
  .filter(([n]) => n).map(([n, one, more]) => `${n} ${n === 1 ? one : more}`).join(", ");

/** Starts the server again with the code as it is now. The page comes back by itself. */
function Restart({ since }: { since: number }) {
  const [state, setState] = useState<"" | "asked" | "restarting">(""), [lost, setLost] = useState<Lost | null>(null), [problem, setProblem] = useState("");
  const restart = async (force: boolean) => {
    setState("asked"); setProblem("");
    try {
      const answer = await api<{ lost?: Lost }>("POST", "/restart", { force });
      if (answer.lost) { setLost(answer.lost); setState(""); return; }
      setLost(null); setState("restarting");
      for (const until = Date.now() + 90_000; Date.now() < until;) {
        await new Promise((done) => setTimeout(done, 500));
        const now = await api<About>("GET", "/about").catch(() => null);
        if (now && now.started !== since) return location.reload();
      }
      throw new Error("CalHarness did not come back. Its window says why. Ctrl+R there tries it again.");
    } catch (e) { setState(""); setLost(null); setProblem((e as Error).message); }
  };
  const parts = lost ? lostWords(lost) : "";
  return (
    <div className="restart">
      <p>{state === "restarting" ? "Restarting. The page comes back by itself." : lost ? `This cuts off or ends: ${parts}.` : "Starts CalHarness again with the files as they are now, for example after an update. Ctrl+R in its window does the same."}</p>
      {problem && <p className="failed" role="alert">{problem}</p>}
      {lost ? <span><button type="button" onClick={() => setLost(null)}>Cancel</button><button type="button" className="danger" onClick={() => void restart(true)}>Restart anyway</button></span>
        : <button type="button" disabled={state !== ""} onClick={() => void restart(false)}><Icon name="retry" size={14} />Restart CalHarness</button>}
    </div>
  );
}

/** Which version runs, to compare with others or to put in a report. */
export function AboutGroup() {
  const [about, setAbout] = useState<About | null>(null);
  useEffect(() => { api<About>("GET", "/about").then(setAbout, () => {}); }, []);
  if (!about) return <Group title="About CalHarness"><p className="hint">…</p></Group>;
  const day = about.date && new Date(about.date).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
  const commit = about.commit ? about.commit + (about.changed ? " with changes that are not committed" : "") : "Not known";
  const rows = [["Version", about.version || "Not known"], ["Commit", commit], [about.release ? "Built" : "Committed", day], ["Runs from", about.release ? "A release" : "The source code"], ["Python", about.python], ["Your data", about.data]].filter(([, v]) => v);
  return (
    <Group title="About CalHarness">
      <div className="about">
        <dl>{rows.map(([name, value]) => <div className="fact" key={name}><dt>{name}</dt><dd>{value}</dd></div>)}</dl>
        <CopyButton label="Copy version" text={() => `CalHarness ${about.version} (${commit})${day ? `, ${about.date}` : ""}, Python ${about.python}`} />
      </div>
      {about.can_restart && <Restart since={about.started} />}
    </Group>
  );
}
