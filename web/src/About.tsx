import { useEffect, useState } from "react";
import { api } from "./api";
import { CopyButton, Group } from "./ui";

type About = { version: string; commit: string; date: string; changed: boolean; release: boolean; python: string; data: string };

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
    </Group>
  );
}
