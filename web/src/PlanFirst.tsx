import { Icon } from "./icons";
import type { Chat, Message, Settings } from "./types";

// Plan first: the model only looks until the user accepts its plan, see server/plan_first.py.

export type Approval = Settings["approval"];

/** Whether there is a reply that can be accepted as a plan. */
export function awaitsPlan(chat: Chat, last: Message | undefined, usual: Approval | undefined): boolean {
    return (
        (chat.overrides.approval ?? usual) === "plan" &&
        !chat.parent_id &&
        last?.role === "assistant" &&
        last.status === "done"
    );
}

/** Above the message box, once the model has answered. Writing a message instead asks for changes. */
export function PlanFirstBar({ onAccept }: { onAccept: (approval: "ask" | "auto") => void }) {
    return (
        <section className="queue-bar plan-first-bar" aria-label="Plan first">
            <Icon name="eye" size={16} />
            <p>
                <b>Plan first</b> <span>Nothing is changed until you accept. Write a message to change the plan.</span>
            </p>
            <div>
                <button
                    type="button"
                    onClick={() => onAccept("auto")}
                    data-tip="Calls that are clearly safe run by themselves"
                >
                    Accept, auto-approve
                </button>
                <button
                    type="button"
                    className="primary"
                    onClick={() => onAccept("ask")}
                    data-tip="You are asked about calls as usual"
                >
                    Accept the plan
                </button>
            </div>
        </section>
    );
}
