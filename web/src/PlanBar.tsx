import { useState } from "react";
import { Icon } from "./icons";
import type { Message, Part, PlanStep } from "./types";
import { IconButton } from "./ui";

export type PlanNow = { id: string; steps: PlanStep[] };
const LABEL: Record<PlanStep["state"], string> = { todo: "Not started", now: "In progress", done: "Done" };

export const planIn = (part: Part): PlanStep[] | null => (part.type === "tool" && part.server === "plan" && part.data?.steps) || null;

/** The plan of the chat as it stands: that of the last call that changed it. */
export function planOf(path: Message[]): PlanNow | null {
  for (let m = path.length - 1; m >= 0; m--) {
    const { parts } = path[m];
    for (let i = parts.length - 1; i >= 0; i--) {
      const steps = planIn(parts[i]);
      // A plan that was finished is over with the next question.
      if (steps) return steps.every((s) => s.state === "done") && path.slice(m + 1).some((later) => later.role === "user") ? null : { id: (parts[i] as { call_id: string }).call_id, steps };
    }
  }
  return null;
}

export function PlanList({ steps, live = false }: { steps: PlanStep[]; /** A reply is being written, so the step is really worked on. */ live?: boolean }) {
  return (
    <ol className="plan-list" aria-label="Plan">
      {steps.map((s) => (
        <li key={s.id} className={s.state} aria-label={`${LABEL[s.state]}: ${s.text}`} aria-current={s.state === "now" ? "step" : undefined}>
          {s.state === "now" && live ? <span className="spinner" /> : <i>{s.state === "done" && <Icon name="check" size={11} />}</i>}
          <span>{s.text}</span>
        </li>
      ))}
    </ol>
  );
}

/** Above the message box. Folded, it is one line with the step that is worked on. */
export function PlanBar({ plan, running }: { plan: PlanNow; running: boolean }) {
  const [folded, setFolded] = useState(() => localStorage.getItem("plan") === "folded");
  // Taken away until the model changes the plan again.
  const [hidden, setHidden] = useState(() => sessionStorage.getItem("plan-hidden"));
  if (hidden === plan.id) return null;
  const done = plan.steps.filter((s) => s.state === "done").length, all = plan.steps.length;
  const now = plan.steps.find((s) => s.state === "now");
  return (
    <section className="queue-bar plan-bar" aria-label="Plan">
      <header>
        <button type="button" className="fold-queue" aria-expanded={!folded} onClick={() => { setFolded(!folded); localStorage.setItem("plan", folded ? "" : "folded"); }}>
          <Icon name="steps" size={14} /><b>{done === all ? "All done" : `${done} of ${all} done`}</b>
          <progress max={all} value={done} aria-hidden />
          <span>{folded && now ? now.text : ""}</span>
        </button>
        <IconButton icon="close" size={13} label="Hide the plan" onClick={() => { setHidden(plan.id); sessionStorage.setItem("plan-hidden", plan.id); }} />
      </header>
      {!folded && <PlanList steps={plan.steps} live={running} />}
    </section>
  );
}
