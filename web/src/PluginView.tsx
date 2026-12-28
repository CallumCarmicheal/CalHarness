import type { ReactNode } from "react";
import OpenUIBlock from "./OpenUIBlock";
import type { MessageActions } from "./MessageView";
import { blockId, useLibrary, viewOf } from "./pluginUi";
import type { Message, Plugin } from "./types";

/** A code block that a plugin shows with its own components. What the plugin cannot read is shown as code. */
export default function PluginView({
    message,
    label,
    code,
    id: given,
    actions,
    plugins,
    children
}: {
    message: Message;
    /** For a block that is no part of the text. */
    id?: string;
    label: string;
    code: string;
    actions: MessageActions;
    plugins: Plugin[];
    children: ReactNode;
}) {
    const { waiting } = useLibrary(plugins);
    const made = waiting ? null : viewOf(plugins, label, code);

    if (!made) {
        return children;
    }

    const id = given ?? (message.status === "streaming" ? "writing" : blockId(label, code));

    return (
        <OpenUIBlock
            key={id}
            message={message}
            id={id}
            code={made}
            source={code}
            closed={message.status !== "streaming"}
            actions={actions}
            plugins={plugins}
        />
    );
}
