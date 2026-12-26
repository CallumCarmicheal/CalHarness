import type { Attachment } from "./types";
import { IconButton, Picture } from "./ui";

const size = (text: string) => { const lines = text.split("\n").length; return `${text.length.toLocaleString()} characters${lines > 1 ? ` in ${lines.toLocaleString()} lines` : ""}`; };

/** Files on a message, or waiting to be sent when `onRemove` is given. */
export function Attachments({ files, onRemove, onPutBack }: { files: Attachment[]; onRemove?: (index: number) => void; /** Turns a text file into ordinary text of the message. */ onPutBack?: (index: number) => void }) {
  if (!files.length) return null;
  return (
    <ul className="attachments" aria-label="Attached files">
      {files.map((file, i) => (
        <li key={file.id ?? i} className={file.type} title={onRemove && file.type === "image" ? file.name : undefined}>
          {file.type === "image"
            ? <Picture src={file.url} alt={file.name || "Attached image"} />
            : onRemove
              ? <span className="file-name" title={file.text.slice(0, 600)}><b>{file.name}</b><small>{size(file.text)}</small></span>
              : <details><summary>{file.name} <small>{size(file.text)}</small></summary><pre tabIndex={0}>{file.text}</pre></details>}
          {onPutBack && file.type === "file" && <button type="button" className="link" onClick={() => onPutBack(i)}>Put in the message</button>}
          {onRemove && <IconButton icon="close" size={12} label={`Remove ${file.name || "image"}`} onClick={() => onRemove(i)} />}
        </li>
      ))}
    </ul>
  );
}
