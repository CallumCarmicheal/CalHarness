import { isValidElement, memo, useState, type ComponentPropsWithoutRef } from "react";
import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import { localImageUrl, localPath } from "./localImages";
import { Code } from "./Code";

function Pre({ children }: ComponentPropsWithoutRef<"pre">) {
  const { className = "", children: code } = isValidElement<ComponentPropsWithoutRef<"code">>(children) ? children.props : {};
  return <Code code={String(code ?? "").replace(/\n$/, "")} label={className.match(/language-(\S+)/)?.[1] ?? ""} />;
}

function Picture({ src, alt }: ComponentPropsWithoutRef<"img">) {
  const [failed, setFailed] = useState<string | null>(null);
  if (typeof src !== "string" || !src) return <span className="hint">[image: {alt || "no address"}]</span>;
  if (failed) return <span className="hint">[image: {alt || src}. {failed}]</span>;
  const onError = () => {
    if (!localPath(src)) return setFailed("It could not be loaded.");
    fetch(src).then((r) => r.json()).then((r) => setFailed(r.error), () => setFailed("It could not be loaded."));
  };
  return <img src={src} alt={alt ?? ""} loading="lazy" onError={onError} />;
}

const components = {
  pre: Pre,
  a: ({ href, children }: ComponentPropsWithoutRef<"a">) => (
    <a href={href} title={href} target="_blank" rel="noopener noreferrer">{children}</a>
  ),
  img: Picture,
  table: ({ children }: ComponentPropsWithoutRef<"table">) => (
    <div className="table-scroll" tabIndex={0}><table>{children}</table></div>
  ),
};
const plugins = [remarkGfm];
const urlTransform = (url: string, key: string) => (key === "src" && localImageUrl(url)) || defaultUrlTransform(url);

/** Raw HTML from the model is shown as text, and react-markdown drops unsafe link schemes. */
export const Markdown = memo(function Markdown({ text }: { text: string }) {
  return <div className="markdown"><ReactMarkdown remarkPlugins={plugins} components={components} urlTransform={urlTransform}>{text}</ReactMarkdown></div>;
});
