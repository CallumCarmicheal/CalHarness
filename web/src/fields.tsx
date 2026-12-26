import { useEffect, useRef, useState, type ChangeEvent, type ComponentPropsWithoutRef, type KeyboardEvent } from "react";

type Text = { value: string | number; onSave: (value: string) => void };

/** Saves when the reader is done with a field, not on every letter. */
function useText({ value, onSave }: Text) {
  const [text, setText] = useState(String(value));
  const state = useRef({ text, value: String(value), onSave, valid: true });
  Object.assign(state.current, { text, value: String(value), onSave });
  const commit = () => {
    const { text, value, onSave, valid } = state.current;
    if (text !== value && valid) onSave(text);
  };
  useEffect(() => setText(String(value)), [value]);
  useEffect(() => commit, []); // Closing the window with a half-finished field saves it too.
  return {
    value: text, onBlur: commit,
    onChange: (e: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => { state.current.valid = e.target.validity.valid; setText(e.target.value); },
    onKeyDown: (e: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => { if (e.key === "Enter" && e.currentTarget.tagName === "INPUT") commit(); },
  };
}

export function Input({ value, onSave, ...rest }: Text & Omit<ComponentPropsWithoutRef<"input">, "value">) {
  return <input {...rest} {...useText({ value, onSave })} />;
}

export function Area({ value, onSave, ...rest }: Text & Omit<ComponentPropsWithoutRef<"textarea">, "value">) {
  return <textarea {...rest} {...useText({ value, onSave })} />;
}
