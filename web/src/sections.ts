import type { IconName } from "./icons";

export type SectionInfo = { title: string; about: string; icon: IconName; /** Other names for the whole group; a search for them shows all of it. */ words?: string; /** Has something a chat can set for itself. */ chat?: boolean };

/** All groups of settings, in the order they are on the page. A group finds its icon and its second line here. */
export const SECTIONS: Record<string, SectionInfo[]> = {
  General: [
    { title: "LM Studio connection", icon: "bolt", words: "url", about: "Where LM Studio runs and how to sign in to it." },
    { title: "Model and prompt", icon: "box", chat: true, about: "Which model answers, and what it is told before the chat starts." },
    { title: "Sampling", icon: "sliders", words: "creativity randomness", chat: true, about: "How freely the model writes, and how much. An empty field uses the value set in LM Studio." },
    { title: "Thinking and tool calls", icon: "steps", words: "steps collapse fold", chat: true, about: "How the model's work is folded away and summed up." },
    { title: "Replies", icon: "chats", words: "generative", chat: true, about: "Charts and tables in replies, and what happens after one." },
    { title: "Long chats", icon: "layers", words: "compact shorten notes context", chat: true, about: "What the model gets of a chat that grows, before its context is full." },
    { title: "Approval of tool calls", icon: "shieldCheck", words: "auto approve permission judge jev system one typesafe yolo", chat: true, about: "Who decides whether a call may run that would otherwise ask you." },
    { title: "When it needs you", icon: "bell", words: "notification sound alert question approval timeout", chat: true, about: "How you hear that something waits for your answer, and for how long it does." },
    { title: "Limits and images", icon: "gauge", words: "timeout pictures", chat: true, about: "How far one reply may go, and which pictures it may use." },
  ],
  Appearance: [
    { title: "Colours and theme", icon: "palette", words: "color palette", about: "The look of the app, its code blocks and its charts." },
    { title: "Fonts and text", icon: "text", words: "typography", about: "Typefaces, and how large everything is." },
    { title: "Size and layout", icon: "sidebar", words: "spacing", about: "How much room the chat and the text box take." },
    { title: "Message display", icon: "eye", about: "What is shown around each message, and how you send one." },
    { title: "Custom styles", icon: "code", words: "advanced", about: "Your own CSS, and the way back to the original look." },
  ],
  Extensions: [
    { title: "Tools", icon: "tools", words: "mcp servers permissions", chat: true, about: "Programs the model can call, and what each one is allowed to do." },
    { title: "Monitor", icon: "pulse", words: "gpu speed log", about: "What the monitor page may read, and how often it measures." },
  ],
  /** Each plugin that is on follows with a section of its own. */
  Plugins: [
    { title: "Plugins", icon: "plugin", words: "extensions", chat: true, about: "Turn plugins on and off. Each one that is on gets a section of its own below." },
  ],
  People: [
    { title: "Users", icon: "user", words: "sign in account password share permission", about: "Who uses CalHarness on this computer." },
  ],
  About: [
    { title: "About CalHarness", icon: "info", words: "version commit hash release build", about: "Which version is running, and where it keeps your data." },
  ],
};
/** What there is for someone who does not run the app. */
export const OPEN_TO_ALL = ["Appearance", "People", "About"];
const ALL = new Map(Object.values(SECTIONS).flat().map((s) => [s.title, s]));
export const sectionInfo = (title: string) => ALL.get(title);
