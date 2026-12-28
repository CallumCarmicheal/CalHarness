import { useState } from "react";
import { Icon } from "./icons";
import { duration } from "./Thinking";
import type { ToolPart } from "./types";

type Auto = NonNullable<ToolPart["auto"]>;

const who = (auto: Auto) => (auto.by === "model" ? "the model" : "the server for auto-approve");

/** What the judge thought and answered. What it was sent is not kept. */
function Reasoning({ auto }: { auto: Auto }) {
    if (!auto.thought && !auto.answer) {
        return null;
    }

    return (
        <details className="auto-thought">
            <summary>What {who(auto)} thought</summary>
            {auto.thought && <p>{auto.thought}</p>}
            {auto.answer && <p>Answer: {auto.answer}</p>}
        </details>
    );
}

/** The piece of the call that is meant. It is easily overlooked in a long script. */
const Piece = ({ text }: { text?: string }) => (text ? <pre className="auto-piece">{text}</pre> : null);

/** What auto-approve made of a call: at the question to the user, and later in the opened call. See server/judge.py.
 *  `onRecommend` is there while the user is asked. */
export function AutoCheck({ auto, onRecommend }: { auto: Auto; onRecommend?: () => Promise<boolean> }) {
    const [wanted, setWanted] = useState(false);
    const kept = auto.by === "rules";
    const advice = auto.judge;
    const judge = kept ? advice : auto;
    const took = judge?.seconds ? ` (${duration(judge.seconds)})` : "";

    const recommend = async () => {
        setWanted(true);

        if (!(await onRecommend?.())) {
            setWanted(false);
        }
    };

    return (
        <div className="auto-check">
            <p>
                <Icon name={auto.ok ? "shieldCheck" : "shield"} size={15} />
                <span>
                    {auto.ok
                        ? `Approved by ${who(auto)}: `
                        : kept
                          ? "Yours to decide: "
                          : "Not approved automatically: "}
                    {auto.reason}
                    {!kept && took}
                </span>
            </p>
            <Piece text={auto.piece} />
            {onRecommend && auto.asking && (
                <p role="status">
                    <span className="spinner" />
                    The model is writing a recommendation. You can also answer now.
                </p>
            )}
            {onRecommend && auto.offer && (
                <button type="button" disabled={wanted} onClick={() => void recommend()}>
                    Get recommendation
                </button>
            )}
            {advice && (
                <>
                    <p>
                        <Icon name={advice.ok ? "shieldCheck" : "warning"} size={15} />
                        <span>
                            <b>
                                {advice.ok ? "Recommendation: allow it." : "Recommendation: do not allow it as it is."}
                            </b>{" "}
                            {advice.reason}
                            {took}
                        </span>
                    </p>
                    {advice.piece !== auto.piece && <Piece text={advice.piece} />}
                </>
            )}
            {judge && <Reasoning auto={judge} />}
        </div>
    );
}
