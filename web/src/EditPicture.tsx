import { lazy, Suspense, useEffect } from "react";
import type { MessageActions } from "./MessageView";
import { USE } from "./tags";
import type { Message, Plugin } from "./types";
import { Dialog } from "./ui";

const PluginView = lazy(() => import("./PluginView"));

/** Which plugin can change a picture that is there, if one can. */
export const editorOf = (plugins: Plugin[]) => plugins.find((p) => p.ready && p.ui?.picture);

/** A plugin's own block for one picture, as if the model had written it below that picture. What it makes is kept there. */
export function EditPicture({
    tag,
    message,
    plugins,
    actions,
    onClose
}: {
    tag: string;
    message: Message;
    plugins: Plugin[];
    actions: MessageActions;
    onClose: () => void;
}) {
    const own = editorOf(plugins)?.ui?.picture;

    // Something goes into the message box, which is behind this.
    useEffect(() => {
        window.addEventListener(USE, onClose);
        return () => window.removeEventListener(USE, onClose);
    }, [onClose]);

    if (!own) {
        return null;
    }

    return (
        <Dialog wide title={own.label} onClose={onClose} className="edit-picture">
            <Suspense fallback={null}>
                <PluginView
                    message={message}
                    id={`edit:${tag}`}
                    label={own.view}
                    code={`<picture>#${tag}</picture>`}
                    actions={actions}
                    plugins={plugins}
                >
                    <p className="hint">This cannot be shown. Turn the plugin off and on again in the settings.</p>
                </PluginView>
            </Suspense>
            <p className="hint">What you make here is kept in the chat, below the reply it belongs to.</p>
        </Dialog>
    );
}
