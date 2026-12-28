import { isValidElement, memo, useContext, useState, type ComponentPropsWithoutRef } from "react";
import ReactMarkdown, { defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import { localImageUrl, localPath } from "./localImages";
import { Code } from "./Code";
import { goToHeading } from "./headings";
import { MenuContext } from "./ContextMenu";
import { tableMenu } from "./dataMenu";
import { AskContext } from "./look";
import { TagChip } from "./TagChip";
import { TAG } from "./tags";

function Pre({ children }: ComponentPropsWithoutRef<"pre">) {
    const { className = "", children: code } = isValidElement<ComponentPropsWithoutRef<"code">>(children)
        ? children.props
        : {};

    return <Code code={String(code ?? "").replace(/\n$/, "")} label={className.match(/language-(\S+)/)?.[1] ?? ""} />;
}

function Picture({ src, alt }: ComponentPropsWithoutRef<"img">) {
    const [failed, setFailed] = useState<string | null>(null);

    if (typeof src !== "string" || !src) {
        return <span className="hint">[image: {alt || "no address"}]</span>;
    }

    if (failed) {
        return (
            <span className="hint">
                [image: {alt || src}. {failed}]
            </span>
        );
    }

    const onError = () => {
        if (!localPath(src)) {
            return setFailed("It could not be loaded.");
        }

        fetch(src)
            .then((r) => r.json())
            .then(
                (r) => setFailed(r.error),
                () => setFailed("It could not be loaded.")
            );
    };

    return <img src={src} alt={alt ?? ""} loading="lazy" tabIndex={0} title="Open large" onError={onError} />;
}

function DataTable({ children }: ComponentPropsWithoutRef<"table">) {
    const openMenu = useContext(MenuContext);
    const ask = useContext(AskContext);

    return (
        <div className="table-scroll" tabIndex={0}>
            <table onContextMenu={(e) => openMenu(e, tableMenu(e.target as Element, ask))}>{children}</table>
        </div>
    );
}

const MARK = "#tag=";

const components = {
    pre: Pre,
    // One with only a # leads to a place in the same text. The address of the page stays as it is: it says which chat is open.
    a: ({ href, children, id }: ComponentPropsWithoutRef<"a">) =>
        href?.startsWith(MARK) ? (
            <TagChip id={href.slice(MARK.length)} />
        ) : href?.startsWith("#") ? (
            <a
                id={id}
                href={href}
                onClick={(e) => {
                    e.preventDefault();
                    goToHeading(e.currentTarget, href);
                }}
            >
                {children}
            </a>
        ) : (
            <a href={href} title={href} target="_blank" rel="noopener noreferrer">
                {children}
            </a>
        ),
    img: Picture,
    table: DataTable
};

interface Node {
    type: string;
    value?: string;
    url?: string;
    children?: Node[];
}

/** Ids of pictures become links that `a` above shows as such. What is no picture of this chat stays text. */
function remarkTags() {
    const walk = (node: Node): void => {
        if (!node.children || node.type === "link") {
            return;
        }

        node.children = node.children.flatMap((child): Node[] => {
            if (child.type !== "text" || !child.value?.includes("#")) {
                walk(child);
                return [child];
            }

            const out: Node[] = [];
            const text = child.value;

            let from = 0;

            for (const m of text.matchAll(TAG)) {
                if (m.index > from) {
                    out.push({ type: "text", value: text.slice(from, m.index) });
                }

                out.push({ type: "link", url: MARK + m[0].slice(1), children: [{ type: "text", value: m[0] }] });
                from = m.index + m[0].length;
            }

            if (from < text.length) {
                out.push({ type: "text", value: text.slice(from) });
            }

            return out;
        });
    };

    return walk;
}

const plugins = [remarkGfm, remarkTags];
const urlTransform = (url: string, key: string) => (key === "src" && localImageUrl(url)) || defaultUrlTransform(url);

/** Raw HTML from the model is shown as text, and react-markdown drops unsafe link schemes. */
export const Markdown = memo(function Markdown({ text }: { text: string }) {
    return (
        <div className="markdown">
            <ReactMarkdown remarkPlugins={plugins} components={components} urlTransform={urlTransform}>
                {text}
            </ReactMarkdown>
        </div>
    );
});
