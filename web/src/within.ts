import type { ChatFolder, Workspace } from "./types";

/** The folders from the outermost one down to this one. */
export function wayTo(workspace: Workspace | undefined, folder: string | null | undefined): ChatFolder[] {
    const way: ChatFolder[] = [];

    for (let f = workspace?.folders.find((x) => x.id === folder); f && !way.includes(f);) {
        const parent = f.parent_id;

        way.unshift(f);
        f = workspace!.folders.find((x) => x.id === parent);
    }

    return way;
}

/** Whether something lies in this folder or mount, however deep. */
export const isUnder = (
    workspace: Workspace,
    at: { mount_id: string | null; folder_id: string | null },
    place: string
): boolean => at.mount_id === place || wayTo(workspace, at.folder_id).some((f) => f.id === place);
