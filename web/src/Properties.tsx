import { useState } from "react";
import { api } from "./api";
import { accessName, FlagRows, inherited } from "./Access";
import { Area, Input } from "./fields";
import { Icon } from "./icons";
import { useMe } from "./Users";
import type { Chat, Workspace } from "./types";
import { CopyButton, Dialog, Group, Switch } from "./ui";
import { placeName } from "./Workspaces";

interface MemorySwitchable {
    memory_inherit: boolean;
    memory_contribute: boolean;
}

/** Whether a mount, a folder or a chat gets the memories above it, and may add to them. */
function MemorySwitches({
    kind,
    of,
    workspace,
    onSave,
    onShow
}: {
    kind: "mount" | "folder" | "chat";
    of: MemorySwitchable;
    workspace: Workspace;
    onSave: (changes: Partial<MemorySwitchable>) => void;
    onShow?: () => void;
}) {
    const all = kind === "chat" ? "This chat" : `This ${kind} and everything in it`;

    return (
        <Group
            title="Memories"
            icon="bulb"
            about={`What ${kind === "chat" ? "this chat has" : "the chats here have"} in common with the rest of ${workspace.name}.`}
        >
            <Switch
                label="Inherit"
                hint={
                    of.memory_inherit
                        ? `${all} also gets what is remembered above it, up to the workspace.`
                        : `${all} keeps to itself: it knows nothing of what is remembered above it.`
                }
                checked={of.memory_inherit}
                onChange={(memory_inherit) => onSave({ memory_inherit })}
            />
            <Switch
                label="Contribute"
                hint={
                    !of.memory_inherit
                        ? "Nothing is saved above it while it does not inherit."
                        : of.memory_contribute
                          ? "The model may also save, change and forget what is remembered above it."
                          : "The model reads what is remembered above it, and saves only here."
                }
                checked={of.memory_inherit && of.memory_contribute}
                disabled={!of.memory_inherit}
                onChange={(memory_contribute) => onSave({ memory_contribute })}
            />
            {!workspace.memory_on && <p className="hint">Memories are switched off in this workspace.</p>}
            {onShow && (
                <button type="button" onClick={onShow}>
                    Show the memories
                </button>
            )}
        </Group>
    );
}

/** What there is to say about one chat. Its model, tools and prompt are in its settings. */
export function ChatProperties({
    chat,
    workspace,
    onChanged,
    onMemories,
    onClose
}: {
    chat: Chat;
    workspace: Workspace;
    onChanged: () => void;
    /** Only for the open chat: the page of memories has no other one. */
    onMemories?: () => void;
    onClose: () => void;
}) {
    const [error, setError] = useState("");

    const save = (changes: object) =>
        void api("PATCH", `/chats/${chat.id}`, changes).then(
            () => {
                setError("");
                onChanged();
            },
            (e: Error) => setError(e.message)
        );

    return (
        <Dialog title="Properties of the chat" className="properties" wide onClose={onClose}>
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <div className="properties-head">
                <Icon name="chats" size={24} />
                <Input key={chat.title} aria-label="Name" value={chat.title} onSave={(title) => save({ title })} />
            </div>
            <dl>
                <dt>In</dt>
                <dd>{[workspace.name, placeName(workspace, chat)].filter(Boolean).join(" / ")}</dd>
                <dt>Started</dt>
                <dd>{new Date(chat.created_at).toLocaleString()}</dd>
                <dt>Last changed</dt>
                <dd>{new Date(chat.updated_at).toLocaleString()}</dd>
            </dl>
            <MemorySwitches kind="chat" of={chat} workspace={workspace} onSave={save} onShow={onMemories} />
            <footer>
                <button type="button" className="primary" onClick={onClose}>
                    Done
                </button>
            </footer>
        </Dialog>
    );
}

const plural = (n: number, what: string) => `${n.toLocaleString()} ${what}${n === 1 ? "" : "s"}`;

/** Everything about one mount, or one folder that sorts chats. */
export function PropertiesDialog({
    workspace,
    id,
    chats,
    general,
    onWorkspaces,
    onExplore,
    onMemories,
    onRemove,
    onClose
}: {
    workspace: Workspace;
    /** Of the mount or the folder. */
    id: string;
    chats: Chat[];
    /** The system prompt of all chats. */
    general: string;
    onWorkspaces: (all: Workspace[]) => void;
    onExplore: (mount: string) => void;
    onMemories: () => void;
    onRemove: () => void;
    onClose: () => void;
}) {
    const [error, setError] = useState("");

    const { computer } = useMe();
    const mine = workspace.level === "own" && computer;

    const mount = workspace.mounts.find((m) => m.id === id);
    const folder = workspace.folders.find((f) => f.id === id);
    const it = mount ?? folder;

    if (!it) {
        return null;
    }

    const save = (changes: object) =>
        void api<{ workspaces: Workspace[] }>("PATCH", `/${mount ? "mounts" : "folders"}/${id}`, changes).then(
            (r) => {
                onWorkspaces(r.workspaces);
                setError("");
            },
            (e: Error) => setError(e.message)
        );

    // Without what this one says itself.
    const above = folder ? { mount_id: folder.mount_id, folder_id: folder.parent_id } : null;
    const home = workspace.mounts.find((m) => m.id === folder?.mount_id);

    const access = inherited(workspace, above, "access");
    const prompt = inherited(workspace, above, "system_prompt") ?? { value: general, from: "the general settings" };

    const inside = new Set([id]);

    for (const _ of workspace.folders) {
        for (const f of workspace.folders) {
            if (inside.has(f.parent_id ?? f.mount_id ?? "")) {
                inside.add(f.id);
            }
        }
    }

    const count = chats.filter(
        (c) => !c.parent_id && (inside.has(c.folder_id ?? "") || (!!mount && c.mount_id === id))
    ).length;

    const kind = mount ? "mount" : "folder";

    return (
        <Dialog
            title={mount ? "Properties of the mount" : "Properties of the folder"}
            className="properties"
            wide
            onClose={onClose}
        >
            {error && (
                <p className="outcome error" role="alert">
                    {error}
                </p>
            )}
            <div className="properties-head">
                <Icon name={mount ? "disk" : "folder"} size={24} />
                <Input
                    key={it.name}
                    aria-label="Name"
                    maxLength={100}
                    value={it.name}
                    onSave={(name) => save({ name })}
                />
            </div>
            <dl>
                {mount && (
                    <>
                        <dt>On this computer</dt>
                        <dd>
                            <code>{mount.path}</code>
                            <CopyButton text={() => mount.path} label="Copy the path" />
                            {computer && (
                                <button type="button" onClick={() => onExplore(id)}>
                                    <Icon name="popOut" size={13} />
                                    Open
                                </button>
                            )}
                        </dd>
                    </>
                )}
                <dt>In</dt>
                <dd>{[workspace.name, above && placeName(workspace, above)].filter(Boolean).join(" / ")}</dd>
                <dt>Holds</dt>
                <dd>
                    {plural(count, "chat")}
                    {inside.size > 1 && `, ${plural(inside.size - 1, "folder")}`}
                </dd>
            </dl>
            {mine && (mount || home) && (
                <Group
                    title="What new chats may do"
                    icon="shield"
                    about={
                        mount
                            ? "Chats that are here already keep what they have. Change it for one chat below its message box."
                            : `In the mount ${home!.name}. Chats that are here already keep what they have.`
                    }
                >
                    {folder && (
                        <Switch
                            label="Its own access"
                            hint={
                                folder.access === null
                                    ? `Now as ${access?.from ?? home!.name}: ${accessName(access?.value ?? "")}`
                                    : `Without it: ${accessName(access?.value ?? "")}, as ${access?.from ?? home!.name}`
                            }
                            checked={folder.access !== null}
                            onChange={(on) => save({ access: on ? (access?.value ?? "") : null })}
                        />
                    )}
                    {it.access !== null && (
                        <FlagRows label="New chats may" value={it.access} onChange={(next) => save({ access: next })} />
                    )}
                </Group>
            )}
            {mine && folder && !home && (
                <p className="hint">
                    This folder is in no mount, so its chats ask when they need a folder of this computer.
                </p>
            )}
            {(folder || mine) && (
                <Group title="System prompt" icon="text" about="What the model is told at the start of the chats here.">
                    <Switch
                        label="Its own system prompt"
                        hint={
                            it.system_prompt === null
                                ? `Now the one of ${prompt.from}${prompt.value.trim() ? "" : ", which is empty"}. A change counts for the chats here from their next message.`
                                : `For all chats in this ${kind}, in place of the one of ${prompt.from}. A chat with its own keeps it.`
                        }
                        checked={it.system_prompt !== null}
                        onChange={(on) => save({ system_prompt: on ? prompt.value : null })}
                    />
                    {it.system_prompt !== null && (
                        <Area
                            aria-label={`System prompt of this ${kind}`}
                            rows={6}
                            value={it.system_prompt}
                            onSave={(system_prompt) => save({ system_prompt })}
                        />
                    )}
                </Group>
            )}
            {(folder || mine) && (
                <MemorySwitches kind={kind} of={it} workspace={workspace} onSave={save} onShow={onMemories} />
            )}
            <footer>
                <button type="button" className="danger" onClick={onRemove}>
                    {mount ? "Take out of the workspace" : "Remove the folder"}
                </button>
                <button type="button" className="primary" onClick={onClose}>
                    Done
                </button>
            </footer>
        </Dialog>
    );
}
