import { createContext, useContext } from "react";
import { LibraryContext } from "./LibraryView";
import { MadePreview, WriteContext } from "./Extras";
import { Icon } from "./icons";
import { EditContext } from "./tags";
import { roughly, shareOf, tokensOf } from "./tokens";
import type { Attachment, MadePart, MarkPart, WholeFlags } from "./types";
import { IconButton, Picture } from "./ui";

/** How long a text may be to go along as it is, the context of the model in use, and a way to change files that were sent. */
export const WholeContext = createContext<{
    limit: number;
    length?: number | null;
    change?: (message: string, file: string, flags: WholeFlags) => void;
}>({ limit: 60_000 });

type TextFile = Extract<Attachment, { type: "file" }>;

const lengthOf = (f: TextFile) => f.size ?? f.text.length;
/** What a longer one has in its message, as in server/attachments.py. */
const START = 4000;

/** Characters of a file that go along. */
export const goesAlong = (f: { length: number; whole?: boolean }, limit: number) =>
    f.whole || f.length <= Math.max(limit, START) ? f.length : START;

/** The size of a text for the model, whether all of it goes along, and the pin that keeps it there. */
function Whole({ file, onFlag }: { file: TextFile; onFlag?: (flags: WholeFlags) => void }) {
    const { limit, length } = useContext(WholeContext);
    const chars = lengthOf(file);
    const tokens = tokensOf({ kind: "text", size: chars });

    const long = file.whole
        ? chars > Math.max(limit, START)
        : goesAlong({ length: chars }, limit) < chars || !!file.size;

    const share = shareOf(tokens, length);

    return (
        <span className={`whole-file ${file.whole ? "on" : ""}`}>
            <small>
                {roughly(tokens)} tokens{share && `, ${share}`}
                {long && !file.whole && ". Only the start goes along."}
                {file.whole && !onFlag && (file.keep ? ". Whole, and kept." : ". Whole.")}
            </small>
            {onFlag && (
                <span>
                    {(long || file.whole) && (
                        <button
                            type="button"
                            className="link"
                            aria-pressed={!!file.whole}
                            title={
                                file.whole
                                    ? "The model gets all of it, word for word. Click to send only the start again."
                                    : "The model gets all of it, word for word, however long it is"
                            }
                            onClick={() => onFlag({ whole: !file.whole })}
                        >
                            {file.whole && <Icon name="check" size={12} />}Whole in the chat
                        </button>
                    )}
                    <button
                        type="button"
                        className="link"
                        aria-pressed={!!file.keep}
                        title={
                            file.keep
                                ? "It stays word for word through every compaction. Click to let it go with the old messages."
                                : "Pin this file: all of it stays in the chat, also after compaction"
                        }
                        onClick={() => onFlag({ keep: !file.keep })}
                    >
                        <Icon name="pin" size={12} />
                        {file.keep ? "Kept whole" : "Keep whole"}
                    </button>
                </span>
            )}
            {file.newer && (
                <small role="status">
                    Changed in the Library since. The model still has the version from here.
                    {onFlag && (
                        <>
                            {" "}
                            <button
                                type="button"
                                className="link"
                                title="The model reads the chat again from there"
                                onClick={() => onFlag({ newest: true })}
                            >
                                Use the new version
                            </button>
                        </>
                    )}
                </small>
            )}
        </span>
    );
}

const size = ({ text, size }: { text: string; size?: number }) => {
    if (size) {
        return `${size.toLocaleString()} characters`;
    }

    const lines = text.split("\n").length;

    return `${text.length.toLocaleString()} character${text.length === 1 ? "" : "s"}${lines > 1 ? ` in ${lines.toLocaleString()} lines` : ""}`;
};

/** The files of an unsent message, with whether the model gets how one picture was made. */
export const withPrompt = <T extends Attachment | MadePart | MarkPart>(
    files: T[],
    id: string | undefined,
    told: boolean
) => files.map((f) => (f.type === "image" && f.id === id ? { ...f, told } : f));

/** On a picture whose file says how it was made. Off at first, as a model can go by the prompt in place of the picture. */
function PromptMark({
    file,
    onTell
}: {
    file: Extract<Attachment, { type: "image" }>;
    onTell?: (on: boolean) => void;
}) {
    const start = file.prompt!.length > 300 ? `${file.prompt!.slice(0, 300)}…` : file.prompt!;
    const state = file.told ? "The model gets the prompt" : "The model does not get the prompt";

    return (
        <button
            type="button"
            className="prompt-mark"
            aria-pressed={!!file.told}
            aria-label={`Give the model the prompt of ${file.name || "this picture"}`}
            title={`${state}${onTell ? (file.told ? ". Press to leave it out" : ". Press to give it") : ""}\n\n${start}`}
            disabled={!onTell}
            onClick={() => onTell?.(!file.told)}
        >
            <Icon name="info" size={13} />
            {file.told && <span>Prompt</span>}
        </button>
    );
}

/** Files on a message, or waiting to be sent when `onRemove` is given. */
export function Attachments({
    files,
    onRemove,
    onPutBack,
    onFlag
}: {
    files: (Attachment | MadePart | MarkPart)[];
    onFlag?: (file: Attachment, flags: WholeFlags) => void;
    onRemove?: (index: number) => void;
    /** Turns a text file into ordinary text of the message. */
    onPutBack?: (index: number) => void;
}) {
    const openItem = useContext(LibraryContext);
    const write = useContext(WriteContext);
    const editor = useContext(EditContext);

    if (!files.length) {
        return null;
    }

    const made = files.find((f) => f.type === "image" && f.made);

    const remove = (name: string | undefined, index: number) =>
        onRemove && (
            <IconButton icon="close" size={12} label={`Remove ${name || "image"}`} onClick={() => onRemove(index)} />
        );

    return (
        <ul className="attachments" aria-label="Attached files">
            {files.map((file, i) =>
                file.type === "whole" ? (
                    <li key={file.id} className="file">
                        <span className="file-name">
                            <b>{file.name}</b>
                            <small>{file.keep ? "Whole, and kept" : "Whole in the chat"}</small>
                        </span>
                        {onRemove && (
                            <IconButton
                                icon="close"
                                size={12}
                                label={`Send only the start of ${file.name}`}
                                onClick={() => onRemove(i)}
                            />
                        )}
                    </li>
                ) : file.type === "made" ? (
                    <li key={`${file.extra}${file.ref ?? ""}`} className="image" title={file.tag && `#${file.tag}`}>
                        <MadePreview part={file} />
                        {file.ref && (
                            <small className="named-only">
                                <Icon name="hash" size={12} />
                                Reference
                            </small>
                        )}
                        {remove(file.name, i)}
                    </li>
                ) : (
                    <li
                        key={file.id ?? i}
                        className={file.type}
                        title={onRemove && file.type === "image" ? file.name : undefined}
                    >
                        {file.type === "image" ? (
                            !onRemove && file.tag && (write || editor) ? (
                                <span className="one-of">
                                    <Picture src={file.url} alt={file.name || "Attached image"} />
                                    <span>
                                        {write && (
                                            <IconButton
                                                icon="hash"
                                                size={15}
                                                label={`Name it in your message\n#${file.tag}`}
                                                aria-label={`Name ${file.name || "this picture"} in your message`}
                                                onClick={() =>
                                                    write({
                                                        message: "",
                                                        extra: file.tag!,
                                                        tag: file.tag!,
                                                        as: "reference"
                                                    })
                                                }
                                            />
                                        )}
                                        {editor && (
                                            <IconButton
                                                icon="edit"
                                                size={15}
                                                label={editor.label}
                                                title={editor.hint}
                                                aria-label={`Edit ${file.name || "this picture"}`}
                                                onClick={() => editor.edit(file.tag!)}
                                            />
                                        )}
                                    </span>
                                </span>
                            ) : (
                                <Picture src={file.url} alt={file.name || "Attached image"} />
                            )
                        ) : onRemove ? (
                            <span className="file-name" title={file.text.slice(0, 600)}>
                                <b>{file.name}</b>
                                <small>{size(file)}</small>
                            </span>
                        ) : !file.text && file.size ? (
                            <span className="file-name">
                                <b>{file.name}</b>
                                <small>{size(file)}</small>
                            </span>
                        ) : (
                            <details>
                                <summary>
                                    {file.name} <small>{size(file)}</small>
                                </summary>
                                <pre tabIndex={0}>{file.text}</pre>
                                {!!file.size && file.size > file.text.length && file.id && (
                                    <p className="hint">
                                        This is the start, as the model got it.{" "}
                                        <button type="button" className="link" onClick={() => openItem(file.id!)}>
                                            Open the whole text
                                        </button>
                                    </p>
                                )}
                            </details>
                        )}
                        {file.type === "image" && file.prompt && (
                            <PromptMark
                                file={file}
                                onTell={onFlag && file.id ? (told) => onFlag(file, { told }) : undefined}
                            />
                        )}
                        {file.type === "file" && (onFlag || file.whole) && (
                            <Whole
                                file={file}
                                onFlag={onFlag && file.id ? (flags) => onFlag(file, flags) : undefined}
                            />
                        )}
                        {onPutBack && file.type === "file" && !file.named && (
                            <button type="button" className="link" onClick={() => onPutBack(i)}>
                                Put in the message
                            </button>
                        )}
                        {remove(file.name, i)}
                    </li>
                )
            )}
            {made?.type === "image" && !onRemove && (
                <li className="made-from">
                    <button
                        type="button"
                        className="link"
                        title="Go to where it was made"
                        onClick={() =>
                            document
                                .querySelector(`[data-message-id="${made.made!.message}"]`)
                                ?.scrollIntoView({ block: "start", behavior: "smooth" })
                        }
                    >
                        <Icon name="up" size={13} />
                        {made.name || "Where it was made"}
                    </button>
                </li>
            )}
        </ul>
    );
}
