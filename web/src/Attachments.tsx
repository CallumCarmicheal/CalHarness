import { useContext } from "react";
import { LibraryContext } from "./LibraryView";
import { MadePreview } from "./Extras";
import { Icon } from "./icons";
import type { Attachment, MadePart } from "./types";
import { IconButton, Picture } from "./ui";

const size = ({ text, size }: { text: string; size?: number }) => { if (size) return `${size.toLocaleString()} characters`; const lines = text.split("\n").length; return `${text.length.toLocaleString()} character${text.length === 1 ? "" : "s"}${lines > 1 ? ` in ${lines.toLocaleString()} lines` : ""}`; };

/** Files on a message, or waiting to be sent when `onRemove` is given. */
export function Attachments({ files, onRemove, onPutBack }: { files: (Attachment | MadePart)[]; onRemove?: (index: number) => void; /** Turns a text file into ordinary text of the message. */ onPutBack?: (index: number) => void }) {
  const openItem = useContext(LibraryContext);
  if (!files.length) return null;
  const made = files.find((f) => f.type === "image" && f.made);
  return (
    <ul className="attachments" aria-label="Attached files">
      {files.map((file, i) => file.type === "made" ? (
        <li key={`${file.extra}${file.ref ?? ""}`} className="image" title={file.tag && `#${file.tag}`}><MadePreview part={file} />{file.ref && <small className="named-only"><Icon name="hash" size={12} />Reference</small>}{onRemove && <IconButton icon="close" size={12} label={`Remove ${file.name || "image"}`} onClick={() => onRemove(i)} />}</li>
      ) : (
        <li key={file.id ?? i} className={file.type} title={onRemove && file.type === "image" ? file.name : undefined}>
          {file.type === "image"
            ? <Picture src={file.url} alt={file.name || "Attached image"} />
            : onRemove
              ? <span className="file-name" title={file.text.slice(0, 600)}><b>{file.name}</b><small>{size(file)}</small></span>
              : !file.text && file.size ? <span className="file-name"><b>{file.name}</b><small>{size(file)}</small></span>
              : <details><summary>{file.name} <small>{size(file)}</small></summary><pre tabIndex={0}>{file.text}</pre>
                {!!file.size && file.size > file.text.length && file.id && <p className="hint">This is the start, as the model got it. <button type="button" className="link" onClick={() => openItem(file.id!)}>Open the whole text</button></p>}</details>}
          {onPutBack && file.type === "file" && <button type="button" className="link" onClick={() => onPutBack(i)}>Put in the message</button>}
          {onRemove && <IconButton icon="close" size={12} label={`Remove ${file.name || "image"}`} onClick={() => onRemove(i)} />}
        </li>
      ))}
      {made?.type === "image" && !onRemove && (
        <li className="made-from"><button type="button" className="link" title="Go to where it was made" onClick={() => document.querySelector(`[data-message-id="${made.made!.message}"]`)?.scrollIntoView({ block: "start", behavior: "smooth" })}><Icon name="up" size={13} />{made.name || "Where it was made"}</button></li>
      )}
    </ul>
  );
}
