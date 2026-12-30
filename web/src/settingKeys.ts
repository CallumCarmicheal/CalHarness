import type { Settings } from "./types";

/** What each user has for themselves, by the section it is in. The same ones as config.USER_LEVEL on the server. */
export const SETTINGS_OF = {
    "Model and prompt": [
        "default_model",
        "system_prompt",
        "reasoning_effort",
        "language",
        "language_2",
        "language_2_models",
        "turn_context",
        "project_notes"
    ],
    Sampling: ["sampling"],
    "Long chats": ["send_thoughts", "compact", "compact_at", "memory_budget", "attach_limit"],
    "Visual replies": ["ui_mode", "openui_prompt", "live_html", "load_remote_images"],
    "After a reply": ["suggestions", "during_reply", "continue_mode", "recaps", "finish_jobs", "smart_titles"],
    "Thinking and tool calls": ["summaries", "summary_model", "summary_min", "summary_tokens"],
    "Approval of tool calls": ["approval"],
    "When it needs you": ["attention_sound", "answer_limit"],
    Files: [
        "undo_files",
        "library_shared",
        "library_size_colours",
        "library_size_yellow",
        "library_size_red",
        "library_token_colours",
        "library_token_yellow",
        "library_token_red"
    ],
    Goals: ["goal_check", "goal_model", "goal_turns", "goal_minutes"],
    Limits: ["max_steps", "agent_steps", "agents_at_once", "tool_timeout", "tool_result_limit"]
} as const satisfies Record<string, readonly (keyof Settings)[]>;

export type UserKey = (typeof SETTINGS_OF)[keyof typeof SETTINGS_OF][number];

/** Those that count for all chats of a user, so that no chat has its own. */
export const NOT_IN_CHATS = [
    "load_remote_images",
    "recaps",
    "finish_jobs",
    "smart_titles",
    "attention_sound",
    "library_shared",
    "library_size_colours",
    "library_size_yellow",
    "library_size_red",
    "library_token_colours",
    "library_token_yellow",
    "library_token_red",
    "language_2_models"
] as const satisfies readonly UserKey[];

export type AppKey = (typeof NOT_IN_CHATS)[number];
export type ChatKey = Exclude<UserKey, AppKey>;

export const sectionOf = new Map(
    Object.entries(SETTINGS_OF).flatMap(([section, keys]) => keys.map((key) => [key as UserKey, section] as const))
);

export const nameOfSetting: Record<UserKey, string> = {
    default_model: "Default model",
    system_prompt: "System prompt",
    reasoning_effort: "Reasoning effort",
    language: "Preferred language",
    language_2: "Second language",
    language_2_models: "Models that always take the second language",
    turn_context: "Tell the model the date and time",
    project_notes: "Instructions of the project",
    sampling: "Sampling",
    send_thoughts: "Thoughts the model gets again",
    compact: "Shorten long chats",
    compact_at: "Shorten when this full, in percent",
    memory_budget: "Tokens for memories",
    attach_limit: "Characters of an attached text",
    ui_mode: "Visual replies",
    openui_prompt: "Visual instructions",
    live_html: "Live HTML and SVG",
    load_remote_images: "Load remote images",
    suggestions: "Suggest follow-up messages",
    continue_mode: "Continue method",
    during_reply: "Messages during a reply",
    recaps: "Recaps in the chat list",
    finish_jobs: "Finish pictures that were cut off",
    smart_titles: "Smart chat titles",
    summaries: "Summaries for “Worked” sections",
    summary_model: "Model for summaries",
    summary_min: "Summarise thoughts longer than",
    summary_tokens: "Tokens read per summary",
    approval: "Calls that would ask",
    attention_sound: "Play a sound",
    answer_limit: "Seconds a tool waits for an answer",
    undo_files: "Undo changes of files",
    library_shared: "The model in “All workspaces”",
    library_size_colours: "Library: colours for sizes on the drive",
    library_size_yellow: "Library: yellow from this many GB",
    library_size_red: "Library: red from this many GB",
    library_token_colours: "Library: colours for tokens",
    library_token_yellow: "Library: yellow from this many tokens",
    library_token_red: "Library: red from this many tokens",
    goal_check: "Who says that a goal is reached",
    goal_model: "Model that checks a goal",
    goal_turns: "Turns until a goal stops",
    goal_minutes: "Minutes until a goal stops",
    max_steps: "Tool steps per reply",
    agent_steps: "Tool steps per sub-agent",
    agents_at_once: "Sub-agents at the same time",
    tool_timeout: "Seconds per tool call",
    tool_result_limit: "Characters per tool result"
};
