import { useEffect, useState } from "react";

interface Node {
    type: string;
    value?: string;
    properties?: { className?: string[] };
    children?: Node[];
}

export type Highlighted = { nodes: Node[]; language: string } | null;
type Highlight = (code: string, label: string, guess: boolean) => Highlighted;

/** Longer code stays plain, since colouring it on every new word would make typing lag. */
const LIMIT = 60_000;

/** What to look for in a block without a label. More choices only make the guess worse. */
const GUESS = [
    "python",
    "javascript",
    "typescript",
    "json",
    "bash",
    "powershell",
    "csharp",
    "cpp",
    "java",
    "go",
    "rust",
    "sql",
    "xml",
    "css",
    "yaml",
    "php",
    "ruby",
    "lua"
];

const NAMES: Record<string, string> = {
    javascript: "JavaScript",
    typescript: "TypeScript",
    csharp: "C#",
    cpp: "C++",
    xml: "HTML",
    css: "CSS",
    scss: "SCSS",
    sql: "SQL",
    json: "JSON",
    yaml: "YAML",
    php: "PHP",
    bash: "Bash",
    powershell: "PowerShell",
    ini: "INI",
    graphql: "GraphQL",
    objectivec: "Objective-C",
    vbnet: "VB.NET",
    glsl: "GLSL",
    latex: "LaTeX",
    plaintext: "Text",
    dos: "Batch"
};

let ready: Highlight | null = null;
let loading: Promise<void> | null = null;

async function load() {
    const { lowlight } = await import("./languages");

    ready = (code, label, guess) => {
        if (code.length > LIMIT) {
            return null;
        }

        if (label) {
            return lowlight.registered(label)
                ? { nodes: lowlight.highlight(label, code).children as Node[], language: label }
                : null;
        }

        if (!guess || code.trim().length < 12) {
            return null;
        }

        const found = lowlight.highlightAuto(code, { subset: GUESS });

        return (found.data?.relevance ?? 0) >= 5 && found.data?.language
            ? { nodes: found.children as Node[], language: found.data.language }
            : null;
    };
}

/** The highlighter is loaded when the first code block appears. */
export function useHighlight(): Highlight | null {
    const [, refresh] = useState(0);

    useEffect(() => {
        if (ready) {
            return;
        }

        let shown = true;

        (loading ??= load()).then(
            () => shown && refresh(1),
            () => {}
        );

        return () => {
            shown = false;
        };
    }, []);

    return ready;
}

export const languageName = (id: string) => NAMES[id] ?? id.charAt(0).toUpperCase() + id.slice(1);
export type { Node };
