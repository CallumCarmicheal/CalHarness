import type { IconName } from "./icons";

export interface SectionInfo {
    title: string;
    about: string;
    icon: IconName;
    /** Other names for the whole group; a search for them shows all of it. */
    words?: string;
    /** Sub-headings, in order. */
    parts?: string[];
    /** Has something a chat can set for itself. */
    chat?: boolean;
    /** Only about chats, so nothing of it is in General. */
    chats?: boolean;
    /** Has no defaults for chats: what it says in general is what they start from. */
    plain?: boolean;
    /** Also for someone who does not run the app. */
    all?: boolean;
}

/** All groups of settings, in the order they are on the page. A group finds its icon and its second line here. */
export const SECTIONS: Record<string, SectionInfo[]> = {
    Model: [
        {
            title: "Model server",
            icon: "bolt",
            words: "lm studio strata connection url address openai api",
            about: "Where the program runs that has your models, and how to sign in to it."
        },
        {
            title: "Model and prompt",
            icon: "box",
            words: "agents.md claude.md project instructions",
            chat: true,
            chats: true,
            about: "Which model answers, and what it is told before the chat starts."
        },
        {
            title: "Sampling",
            icon: "sliders",
            words: "creativity randomness",
            chat: true,
            chats: true,
            about: "How freely the model writes, and how much. An empty field uses the value set in the model server."
        },
        {
            title: "Long chats",
            icon: "layers",
            words: "compact shorten notes context limit",
            chat: true,
            chats: true,
            about: "What the model gets of a chat that grows, before its context is full."
        }
    ],
    Replies: [
        {
            title: "Visual replies",
            icon: "chart",
            words: "generative openui images pictures",
            chat: true,
            about: "Charts, tables and pictures in replies."
        },
        {
            title: "After a reply",
            icon: "chats",
            words: "background",
            chat: true,
            about: "What the model does once it has answered, and how it goes on when you ask it to."
        },
        {
            title: "Thinking and tool calls",
            icon: "steps",
            words: "steps collapse fold",
            chat: true,
            about: "How the model's work is folded away and summed up."
        }
    ],
    "Tools and files": [
        {
            title: "Tools",
            icon: "tools",
            words: "mcp servers permissions extensions",
            chat: true,
            plain: true,
            about: "Programs the model can call, and what each one is allowed to do."
        },
        {
            title: "Web search",
            icon: "globe",
            words: "internet searxng duckduckgo exa browse pages privacy",
            about: "Whether the model may search the web and read pages, and who is asked."
        },
        {
            title: "Approval of tool calls",
            icon: "shieldCheck",
            words: "auto approve permission judge jev system one typesafe yolo",
            chat: true,
            about: "Who decides whether a call may run that would otherwise ask you."
        },
        {
            title: "When it needs you",
            icon: "bell",
            words: "notification sound alert question approval timeout",
            chat: true,
            about: "How you hear that something waits for your answer, and for how long it does."
        },
        {
            title: "Files",
            icon: "folder",
            words: "undo revert restore ssd disk clean up library summary summaries tags describe idle",
            chat: true,
            about: "Taking back what the model changed, and what happens to files nothing uses."
        },
        {
            title: "Goals",
            icon: "check",
            words: "goal autonomous until done check verify turns minutes",
            chat: true,
            chats: true,
            about: "How long a chat works on a goal by itself, and who says that it is reached. /goal sets one."
        },
        {
            title: "Limits",
            icon: "gauge",
            words: "timeout steps",
            chat: true,
            chats: true,
            about: "How far the tools may go in one reply."
        }
    ],
    Appearance: [
        {
            title: "Where it counts",
            icon: "layers",
            words: "workspace own different separate shared look theme per colour color",
            all: true,
            about: "One look for everything, or another one for this workspace."
        },
        {
            title: "Colours and theme",
            icon: "palette",
            words: "color palette dark light own custom background backdrop pattern dots grid glow rings scales mouse light",
            all: true,
            parts: ["Theme", "Accent", "Code and contrast", "Behind the chat"],
            about: "The look of the app, its code blocks and its charts."
        },
        {
            title: "Fonts and text",
            icon: "text",
            words: "typography",
            all: true,
            about: "Typefaces, and how large everything is."
        },
        {
            title: "Size and layout",
            icon: "sidebar",
            words: "spacing",
            all: true,
            parts: ["Chat", "Text box", "Chat list", "Shape"],
            about: "How much room the chat and the text box take."
        },
        {
            title: "Message display",
            icon: "eye",
            all: true,
            parts: ["Your messages", "Marks", "Replies", "Writing", "Movement"],
            about: "What is shown around each message, and how you send one."
        },
        {
            title: "Custom styles",
            icon: "code",
            words: "advanced",
            all: true,
            about: "Your own CSS, and the way back to the original look."
        },
        {
            title: "Share your look",
            icon: "share",
            words: "export import copy paste json theme customisation customization",
            all: true,
            about: "Copy how CalHarness looks for you as JSON, or paste what somebody else copied."
        }
    ],
    /** Each plugin that is on follows with a section of its own. */
    Plugins: [
        {
            title: "Plugins",
            icon: "plugin",
            words: "extensions",
            chat: true,
            plain: true,
            about: "Turn plugins on and off. Each one that is on gets a section of its own below."
        }
    ],
    CalHarness: [
        {
            title: "Name of this server",
            icon: "edit",
            words: "title rename public tab browser brand instance linked",
            about: "What stands in the tab of the browser and above the sign-in."
        },
        {
            title: "Monitor",
            icon: "pulse",
            words: "gpu speed log",
            about: "What the monitor page may read, and how often it measures."
        },
        {
            title: "Your account",
            icon: "user",
            words: "users sign in name email browsers admin center password share permission people",
            all: true,
            about: "Your name, how you sign in, and where."
        },
        {
            title: "Shared links",
            icon: "link",
            words: "share public url password export",
            all: true,
            about: "Chats and files that others can open with a link."
        },
        {
            title: "HTTPS",
            icon: "shieldCheck",
            words: "ssl tls certificate lan network secure trust encryption self-signed",
            all: true,
            about: "An encrypted way in for other devices in your network, and how they come to trust it."
        },
        {
            title: "About CalHarness",
            icon: "info",
            words: "version commit hash release build",
            all: true,
            about: "Which version is running, and where it keeps your data."
        }
    ]
};

const ALL = new Map(
    Object.values(SECTIONS)
        .flat()
        .map((s) => [s.title, s])
);

export const sectionInfo = (title: string) => ALL.get(title);
