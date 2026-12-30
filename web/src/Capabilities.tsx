import { effortName, EFFORTS } from "./efforts";
import { NumberBox } from "./fields";
import { Icon } from "./icons";

/** What a model can do. */
export interface Capabilities {
    vision: boolean | null;
    context_length: number | null;
    /** The levels of its thinking. "none" is an answer without it. */
    efforts: string[];
}

const ORDER = Object.keys(EFFORTS);
const place = (level: string) => (ORDER.includes(level) ? ORDER.indexOf(level) : ORDER.length);
const yes = (can: boolean | null) => (can === null ? "not known" : can ? "yes" : "no");

/** What an administrator says that a model can do, over what the model server tells. */
export function ModelCapabilities({
    name,
    told,
    own,
    onChange
}: {
    name: string;
    told: Capabilities;
    own: Partial<Capabilities>;
    /** Undefined goes back to what the model server tells. */
    onChange: (change: Partial<Capabilities>) => void;
}) {
    const now: Capabilities = {
        vision: own.vision ?? told.vision,
        context_length: own.context_length ?? told.context_length,
        efforts: own.efforts ?? told.efforts
    };

    const levels = [...new Set([...ORDER, ...told.efforts, ...now.efforts])];
    const changed = own.vision !== undefined || own.context_length !== undefined || own.efforts !== undefined;

    const setLevels = (efforts: string[]) =>
        onChange({ efforts: [...new Set(efforts)].sort((a, b) => place(a) - place(b)) });

    const short = [
        now.vision && "Images",
        now.context_length && `${Math.round(now.context_length / 1000)}K`,
        now.efforts.length > 0 && `Reasoning: ${now.efforts.map(effortName).join(", ")}`
    ].filter(Boolean);

    return (
        <details className="capabilities">
            <summary aria-label={`Capabilities of ${name}`}>
                <Icon name="down" size={13} />
                <span>Capabilities</span>
                <small>
                    {short.join(" · ") || "Nothing known"}
                    {changed && " (set by hand)"}
                </small>
            </summary>
            <div>
                <label>
                    <span>Sees images</span>
                    <select
                        aria-label={`${name} sees images`}
                        value={own.vision === undefined ? "" : own.vision ? "yes" : "no"}
                        onChange={(e) => onChange({ vision: e.target.value ? e.target.value === "yes" : undefined })}
                    >
                        <option value="">As the server says: {yes(told.vision)}</option>
                        <option value="yes">Yes</option>
                        <option value="no">No</option>
                    </select>
                </label>
                <label>
                    <span>Context in tokens</span>
                    <NumberBox
                        aria-label={`Context of ${name} in tokens`}
                        placeholder={
                            told.context_length
                                ? `${told.context_length.toLocaleString()}, says the server`
                                : "Not known"
                        }
                        min={256}
                        max={10_000_000}
                        whole
                        optional
                        value={own.context_length ?? undefined}
                        onSave={(context_length) => onChange({ context_length })}
                    />
                </label>
                <div role="group" aria-label={`Reasoning levels of ${name}`}>
                    <span>Reasoning levels</span>
                    <span className="levels">
                        {levels.map((level) => (
                            <button
                                key={level}
                                type="button"
                                data-tip={level}
                                aria-pressed={now.efforts.includes(level)}
                                onClick={() =>
                                    setLevels(
                                        now.efforts.includes(level)
                                            ? now.efforts.filter((l) => l !== level)
                                            : [...now.efforts, level]
                                    )
                                }
                            >
                                {effortName(level)}
                            </button>
                        ))}
                        <input
                            aria-label={`Another reasoning level of ${name}`}
                            placeholder="Another"
                            maxLength={20}
                            pattern="[A-Za-z0-9_\-]+"
                            onKeyDown={(e) => {
                                const box = e.currentTarget;
                                const level = box.value.trim().toLowerCase();

                                if (e.key === "Enter" && level && box.validity.valid) {
                                    setLevels([...now.efforts, level]);
                                    box.value = "";
                                }
                            }}
                        />
                        {own.efforts !== undefined && (
                            <button type="button" className="back" onClick={() => onChange({ efforts: undefined })}>
                                As the server says
                            </button>
                        )}
                    </span>
                </div>
            </div>
        </details>
    );
}
