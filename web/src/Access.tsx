import { useClosing } from "./hooks";
import { useContext, useEffect, useRef, useState } from "react";
import { api } from "./api";
import { MenuContext } from "./ContextMenu";
import { Icon, type IconName } from "./icons";
import { IconButton } from "./ui";
import { effortName, effortOf } from "./efforts";
import type { Approval } from "./PlanFirst";
import type { Chat, ChatFolder, Model, Mount, ServerList, Workspace } from "./types";

type Flag = "r" | "w" | "x";

export const FLAGS: Record<Flag, { name: string; icon: IconName; hint: string }> = {
    r: { name: "Read", icon: "eye", hint: "List folders, read files and search in them" },
    w: {
        name: "Write",
        icon: "edit",
        hint: "Create and change files without asking. You are still asked about deleting, and about files such as .env"
    },
    x: {
        name: "Execute",
        icon: "terminal",
        hint: "Run commands without asking. They can reach everything on this computer that you can, also outside this folder. You are still asked about risky ones, such as deleting"
    }
};

const EACH = Object.keys(FLAGS) as Flag[];

export const accessName = (access: string) =>
    EACH.filter((f) => access.includes(f))
        .map((f) => FLAGS[f].name)
        .join(", ") || "No access";

interface Place {
    mount_id?: string | null;
    folder_id?: string | null;
}

/** What a place says about a thing, or else the nearest one above it that does: folder, folder around it, mount, workspace. */
export function inherited(
    workspace: Workspace | undefined,
    place: Place | null,
    key: "access" | "system_prompt"
): { value: string; from: string } | null {
    let folder: ChatFolder | undefined = workspace?.folders.find((f) => f.id === place?.folder_id);
    const mount = workspace?.mounts.find((m) => m.id === (folder ? folder.mount_id : place?.mount_id));

    for (let i = 0; folder && i < 20; i++) {
        if (folder[key] !== null) {
            return { value: folder[key], from: folder.name };
        }

        const up: string | null = folder.parent_id;

        folder = workspace!.folders.find((f) => f.id === up);
    }

    if (mount && mount[key] !== null) {
        return { value: mount[key], from: mount.name };
    }

    return key === "system_prompt" && workspace && workspace.system_prompt !== null
        ? { value: workspace.system_prompt, from: workspace.name }
        : null;
}

/** What a chat may do in a mount. It starts with what its place gives, and with nothing in other mounts. */
export const accessIn = (
    mount: Mount,
    chat: Chat | null,
    chosen: Record<string, string>,
    home: string | null,
    start: string
) => (chat ? chat.access : chosen)[mount.id] ?? (mount.id === home ? start : "");

const flip = (value: string, f: Flag) => EACH.filter((x) => value.includes(x) !== (x === f)).join("");

/** The same switches with room to say what they mean. */
export function FlagRows({
    value,
    label,
    onChange
}: {
    value: string;
    label: string;
    onChange: (value: string) => void;
}) {
    return (
        <div className="flag-rows" role="group" aria-label={label}>
            {EACH.map((f) => (
                <button
                    key={f}
                    type="button"
                    aria-label={FLAGS[f].name}
                    aria-description={FLAGS[f].hint}
                    aria-pressed={value.includes(f)}
                    onClick={() => onChange(flip(value, f))}
                >
                    <Icon name={FLAGS[f].icon} size={16} />
                    <span>
                        <b>{FLAGS[f].name}</b>
                        <small>{FLAGS[f].hint}</small>
                    </span>
                    <i className="toggle" />
                </button>
            ))}
        </div>
    );
}

/** Three switches of their own: none of them brings another one along. */
export function Flags({ value, label, onChange }: { value: string; label: string; onChange: (value: string) => void }) {
    return (
        <div className="flags" role="group" aria-label={label}>
            {EACH.map((f) => (
                <button
                    key={f}
                    type="button"
                    aria-pressed={value.includes(f)}
                    title={FLAGS[f].hint}
                    onClick={() => onChange(flip(value, f))}
                >
                    <Icon name={FLAGS[f].icon} size={14} />
                    {FLAGS[f].name}
                </button>
            ))}
        </div>
    );
}

/** Beside the model below the message box: what this chat may do in the mounts of its workspace. */
export function AccessButton({
    workspace,
    chat,
    place,
    home,
    chosen,
    onChange,
    onSettings
}: {
    /** Where the chat is, or where a new one goes. */
    place: Place | null;
    /** The mount the chat is in. */
    home: string | null;
    workspace: Workspace | undefined;
    chat: Chat | null;
    /** For a chat that does not exist yet. */
    chosen: Record<string, string>;
    onChange: (mount: string, access: string) => void;
    onSettings: () => void;
}) {
    const [open, setOpen] = useState(false);
    /** The one whose switches are shown. Undefined: the one of the chat. */
    const [shown, setShown] = useState<string | null>();
    const [tools, setTools] = useState<ServerList["servers"][number] | null>(null);
    const ref = useRef<HTMLDivElement>(null);

    useClosing(open, ref, () => setOpen(false));

    useEffect(() => {
        if (!open) {
            return;
        }

        api<ServerList>("GET", "/servers").then(
            (l) => setTools(l.servers.find((s) => s.id === "files") ?? null),
            () => {}
        );
    }, [open]);

    const mounts = workspace?.mounts ?? [];
    /** Folders that are no mounts and were opened to this chat. Their id is the path. */
    const own = Object.entries(chat ? chat.access : chosen).filter(([id]) => /[\\/]/.test(id));

    if (!mounts.length && !own.length) {
        return null;
    }

    const all = mounts.map((m) => accessIn(m, chat, chosen, home, inherited(workspace, place, "access")?.value ?? ""));

    const given = [
        ...mounts.map((m, i) => ({ name: m.name, access: all[i] })),
        ...own.map(([path, access]) => ({ name: path, access }))
    ].filter((m) => m.access);

    const rows = [
        ...mounts.map((m, i) => ({ id: m.id, name: m.name, path: m.path, access: all[i], mount: true })),
        ...own.map(([path, access]) => ({
            id: path,
            name: path.split(/[\\/]/).filter(Boolean).pop() ?? path,
            path,
            access,
            mount: false
        }))
    ].sort((a, b) => Number(b.id === home) - Number(a.id === home));

    const words = !given.length
        ? "Asks for access"
        : given.every((m) => m.access === given[0].access)
          ? accessName(given[0].access)
          : "Mixed access";

    return (
        <div className="access" ref={ref}>
            <button
                type="button"
                className="access-button"
                aria-expanded={open}
                aria-label={`Access to mounts: ${words}`}
                data-tip={
                    given.length
                        ? `What this chat may do\n${given.map((m) => `${m.name}: ${accessName(m.access)}`).join("\n")}`
                        : "This chat has no access yet. The model asks you when it needs a folder."
                }
                onClick={() => setOpen(!open)}
            >
                <Icon name="disk" size={15} />
                <span>{words}</span>
                <i aria-hidden="true">
                    {EACH.map((f) => (
                        <b key={f} className={given.some((m) => m.access.includes(f)) ? "on" : ""}>
                            {f}
                        </b>
                    ))}
                </i>
            </button>
            {open && (
                <section className="popover" role="dialog" aria-label="Access to mounts">
                    <header>
                        <h3>What this chat may do</h3>
                        <IconButton icon="close" size={14} label="Close" onClick={() => setOpen(false)} />
                    </header>
                    <ul>
                        {rows.map((r) => {
                            const unfolded =
                                (shown === undefined ? (rows.find((x) => x.id === home) ?? rows[0]).id : shown) ===
                                r.id;

                            return (
                                <li key={r.id} className={unfolded ? "open" : ""}>
                                    <div className="access-row">
                                        <button
                                            type="button"
                                            aria-expanded={unfolded}
                                            title={r.path}
                                            onClick={() => setShown(unfolded ? null : r.id)}
                                        >
                                            <Icon name={r.mount ? "disk" : "folder"} size={16} />
                                            <span>
                                                <b>{r.name}</b>
                                                <small>
                                                    {[
                                                        r.id === home
                                                            ? "This chat's mount"
                                                            : r.mount
                                                              ? ""
                                                              : "Opened to this chat",
                                                        r.access ? accessName(r.access) : "Asks first"
                                                    ]
                                                        .filter(Boolean)
                                                        .join(" · ")}
                                                </small>
                                            </span>
                                            <Icon name={unfolded ? "up" : "down"} size={12} />
                                        </button>
                                        {!r.mount && (
                                            <IconButton
                                                icon="close"
                                                size={13}
                                                label={`Close ${r.path} again`}
                                                onClick={() => onChange(r.id, "")}
                                            />
                                        )}
                                    </div>
                                    {unfolded && (
                                        <>
                                            <code>{r.path}</code>
                                            <FlagRows
                                                label={`Access to ${r.mount ? r.name : r.path}`}
                                                value={r.access}
                                                onChange={(access) => onChange(r.id, access)}
                                            />
                                        </>
                                    )}
                                </li>
                            );
                        })}
                    </ul>
                    {tools && !tools.enabled && (
                        <p className="hint">
                            The tools for files are off.{" "}
                            <button
                                type="button"
                                className="link"
                                onClick={() =>
                                    void api("PATCH", "/servers/files", { enabled: true }).then(
                                        () => setTools({ ...tools, enabled: true }),
                                        () => {}
                                    )
                                }
                            >
                                Turn them on
                            </button>
                        </p>
                    )}
                    <p className="hint">
                        What is off is asked for when the model needs it.{" "}
                        <button
                            type="button"
                            className="link"
                            onClick={() => {
                                setOpen(false);
                                onSettings();
                            }}
                        >
                            What new chats start with
                        </button>
                    </p>
                </section>
            )}
        </div>
    );
}

/** How long the model thinks. Only there for a model that has levels. */
export function EffortButton({
    model,
    wanted,
    onChange,
    onSettings
}: {
    model: Model | undefined;
    /** What was chosen, which this model may not have. */
    wanted: string;
    onChange: (level: string) => void;
    onSettings: () => void;
}) {
    const openMenu = useContext(MenuContext);

    if (!model?.efforts?.length) {
        return null;
    }

    const level = effortOf(model, wanted);
    const name = level ? effortName(level) : "Usual";

    return (
        <button
            type="button"
            className="access-button"
            aria-haspopup="menu"
            aria-label={`Reasoning effort: ${name}`}
            data-tip={`Reasoning effort: ${name}\nHow long the model thinks before it answers. After a change it reads the chat again`}
            onClick={(e) =>
                openMenu(
                    e,
                    [
                        { heading: "Reasoning effort in this chat" },
                        ...(model.efforts!.includes("high")
                            ? []
                            : [{ label: "As the model does it", checked: !level, onSelect: () => onChange("") }]),
                        ...model.efforts!.map((id) => ({
                            label: effortName(id),
                            checked: id === level,
                            onSelect: () => onChange(id)
                        })),
                        "line",
                        { label: "For all chats", icon: "gear", onSelect: onSettings }
                    ],
                    "Reasoning effort"
                )
            }
        >
            <Icon name="bulb" size={15} />
            <span>{name}</span>
        </button>
    );
}

const WAYS: Record<Approval, { icon: IconName; name: string; short: string; menu: string; about: string }> = {
    ask: {
        icon: "shield",
        name: "Ask me",
        short: "Ask",
        menu: "Ask me",
        about: "You are asked about calls that are not allowed yet"
    },
    auto: {
        icon: "shieldCheck",
        name: "Auto-approve",
        short: "Auto",
        menu: "Auto-approve what is safe",
        about: "Calls that would ask you run by themselves when they are clearly harmless and wanted"
    },
    plan: {
        icon: "eye",
        name: "Plan first",
        short: "Plan first",
        menu: "Plan first, change nothing",
        about: "The model only looks, and writes a plan. It changes nothing until you accept it"
    }
};

/** Whether this chat asks the user about calls, lets a judge look first, or changes nothing before a plan is accepted. */
export function ApprovalButton({
    value,
    onChange,
    onSettings
}: {
    value: Approval;
    onChange: (value: Approval) => void;
    onSettings: () => void;
}) {
    const openMenu = useContext(MenuContext);
    const way = WAYS[value];

    return (
        <button
            type="button"
            className={`access-button ${value === "ask" ? "" : "auto"}`}
            aria-haspopup="menu"
            aria-label={`Tool calls: ${way.name}`}
            data-tip={`${way.name}\n${way.about}`}
            onClick={(e) =>
                openMenu(
                    e,
                    [
                        { heading: "Tool calls in this chat" },
                        ...(["ask", "auto", "plan"] as const).map((v) => ({
                            label: WAYS[v].menu,
                            checked: v === value,
                            onSelect: () => onChange(v)
                        })),
                        "line",
                        { label: "Settings of auto-approve", icon: "gear", onSelect: onSettings }
                    ],
                    "Tool calls"
                )
            }
        >
            <Icon name={way.icon} size={15} />
            <span>{way.short}</span>
        </button>
    );
}
