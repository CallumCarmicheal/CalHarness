import { useLayoutEffect, useRef, useState } from "react";
import { IconButton } from "./ui";

export function Composer({ chatId, running, onSend, onStop }: {
  chatId: string | null; running: boolean; onSend: (text: string) => Promise<boolean>; onStop: () => void;
}) {
  const key = `draft:${chatId ?? "new"}`;
  const [text, setText] = useState(() => sessionStorage.getItem(key) ?? "");
  const box = useRef<HTMLTextAreaElement>(null);

  useLayoutEffect(() => {
    const el = box.current!;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [text]);

  const change = (value: string) => {
    setText(value);
    if (value) sessionStorage.setItem(key, value);
    else sessionStorage.removeItem(key);
  };
  const send = async () => {
    const value = text;
    if (!value.trim() || running) return;
    change("");
    if (!(await onSend(value))) change(value);
  };

  return (
    <form className="composer" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      <textarea ref={box} id="composer" rows={1} value={text} autoFocus aria-label="Message" placeholder="Write a message"
        onChange={(e) => change(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            void send();
          }
        }} />
      {running
        ? <IconButton icon="stop" label="Stop (Esc)" className="round" onClick={onStop} />
        : <IconButton icon="send" label="Send (Enter)" className="round" type="submit" disabled={!text.trim()} size={18} />}
    </form>
  );
}
