import type { Attachment } from "./types";
import { IconButton } from "./ui";

/** Files on a message, or waiting to be sent when `onRemove` is given. */
export function Attachments({ files, onRemove }: { files: Attachment[]; onRemove?: (index: number) => void }) {
  if (!files.length) return null;
  return (
    <ul className="attachments" aria-label="Attached files">
      {files.map((file, i) => (
        <li key={i}>
          {file.type === "image"
            ? <img src={file.url} alt={file.name || "Attached image"} title={file.name} />
            : onRemove
              ? <span className="file-name" title={file.name}>{file.name}</span>
              : <details><summary>{file.name}</summary><pre tabIndex={0}>{file.text}</pre></details>}
          {onRemove && <IconButton icon="close" size={12} label={`Remove ${file.name || "image"}`} onClick={() => onRemove(i)} />}
        </li>
      ))}
    </ul>
  );
}
