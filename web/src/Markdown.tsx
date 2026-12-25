import { memo, useRef, type ComponentPropsWithoutRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { CopyButton } from "./ui";

function Pre(props: ComponentPropsWithoutRef<"pre">) {
  const ref = useRef<HTMLPreElement>(null);
  return (
    <div className="code-block">
      <pre ref={ref} tabIndex={0}>{props.children}</pre>
      <CopyButton label="Copy code" text={() => ref.current?.textContent ?? ""} />
    </div>
  );
}

const components = {
  pre: Pre,
  a: ({ href, children }: ComponentPropsWithoutRef<"a">) => (
    <a href={href} title={href} target="_blank" rel="noopener noreferrer">{children}</a>
  ),
  img: ({ src, alt }: ComponentPropsWithoutRef<"img">) => <img src={src} alt={alt ?? ""} loading="lazy" />,
  table: ({ children }: ComponentPropsWithoutRef<"table">) => (
    <div className="table-scroll" tabIndex={0}><table>{children}</table></div>
  ),
};
const plugins = [remarkGfm];

/** Raw HTML from the model is shown as text, and react-markdown drops unsafe link schemes. */
export const Markdown = memo(function Markdown({ text }: { text: string }) {
  return <ReactMarkdown remarkPlugins={plugins} components={components}>{text}</ReactMarkdown>;
});
