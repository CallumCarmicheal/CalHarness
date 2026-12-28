import { useState } from "react";
import { api } from "./api";
import { accessName, FlagRows, inherited } from "./Access";
import { Area, Input } from "./fields";
import { Icon } from "./icons";
import { useMe } from "./Users";
import type { Chat, Workspace } from "./types";
import { CopyButton, Dialog, Group, Switch } from "./ui";
import { placeName } from "./Workspaces";

const plural = (n: number, what: string) => `${n.toLocaleString()} ${what}${n === 1 ? "" : "s"}`;

/** Everything about one mount, or one folder that sorts chats. */
export function PropertiesDialog({
    workspace,
    id,
    chats,
    general,
    onWorkspaces,
    onExplore,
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
