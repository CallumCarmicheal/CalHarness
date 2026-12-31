import type { UserKey } from "./settingKeys";

/** On the first of several steps: what they got done together. Only valid while there are that many. */
interface Worked {
    worked?: { text: string; steps: number };
}

/** The reply got too long by itself: for the model, these notes stand for it up to this part. `facts` is what the app added. */
export interface StepNote {
    text: string;
    facts: string;
    model?: string;
    at?: number;
}

export type TextPart = {
    so_far?: StepNote;
    type: "text" | "reasoning";
    text: string;
    /** How long the model thought. */
    seconds?: number;
    /** A sentence about it, made in the background. */
    summary?: string;
    /** In a copy that shows no more of it than that. */
    brief?: boolean;
} & Worked;

/** One step of the plan the model keeps, see server/plan.py. */
export interface PlanStep {
    id: number;
    text: string;
    state: "todo" | "now" | "done";
}

export type ToolPart = {
    type: "tool";
    /** In a copy that does not show what went in or came out. */
    brief?: boolean;
    call_id: string;
    name: string;
    /** What the model sent. `input` is what the real tool gets; they differ for a call through use_tool. */
    args: Record<string, unknown>;
    input?: Record<string, unknown>;
    raw?: string;
    /** What it was, such as "guide: visual-cards", if the model can get the same at any time. */
    again?: string;
    /** The user changed `input` before the call ran. */
    changed?: boolean;
    server?: string;
    tool?: string;
    status: "waiting" | "approval" | "running" | "done" | "error" | "denied" | "cancelled";
    /** What the tool wants to know first, see server/asking.py. */
    ask?: {
        text: string;
        kind: "access" | "question" | "change" | "command";
        /** The command. */
        code?: string;
        /** What changes in a file. */
        diff?: string;
        details: string[];
        /** Pictures it is about. */
        images?: string[];
        controls: AskControl[];
        /** Never offers to stop asking. */
        always?: boolean;
    };
    /** The chat the call is about, which its arguments only name by an id. */
    about?: { id: string; title: string };
    answers?: Record<string, string | string[] | boolean>;
    /** When the time to answer is over, and how many seconds there were. */
    until?: number;
    limit?: number;
    /** Nobody answered in time. */
    late?: boolean;
    /** What the tool keeps for the page. */
    data?: {
        /** A block of a plugin, shown below the call. */
        show?: { id: string; label: string; text: string };
        steps?: PlanStep[];
        /** What changed in a file. */
        diff?: string;
        /** That file, as the model names it. */
        path?: string;
        /** What a search of the web found, or the page that was read. */
        pages?: { title: string; url: string; date: string }[];
        /** A file in the Library. */
        item?: { id: string; path: string };
        /** The other chat this is about. */
        chat?: { id: string; title: string; agent?: boolean };
        /** A command that runs on in the background. */
        command?: { id: string; title: string };
    };
    /** The user always allows this tool, and is only asked because of `ask`. */
    allowed?: boolean;
    /** A judge looks at it first, see server/judge.py. */
    checking?: boolean;
    /** What came of that. "rules" never approve. */
    auto?: {
        ok: boolean;
        reason: string;
        by: "rules" | "judge" | "model";
        seconds?: number;
        /** What the model thought, and what came back when the reason does not say it. */
        thought?: string;
        answer?: string;
        /** The piece of the call it is about: the line that a rule found, or what the recommendation warns of. */
        piece?: string;
        /** The rules left it to the user, and the model writes a recommendation meanwhile. */
        asking?: boolean;
        /** The user can ask for that recommendation. */
        offer?: boolean;
        judge?: Omit<NonNullable<ToolPart["auto"]>, "asking" | "offer" | "judge">;
    };
    result?: string;
    /** The real result, when the user has edited it. */
    original?: string;
    full_length?: number;
    so_far?: StepNote;
    images?: string[];
    seconds?: number;
} & Worked;

export interface ImagePart {
    type: "image";
    /** It was finished while this reply was written, and the model got it there. */
    given?: boolean;
    url: string;
    name?: string;
    /** Its id in this chat, such as `img:3`. */
    tag?: string;
    /** How it was made, as its file says. */
    prompt?: string;
    /** The model gets that too. */
    told?: boolean;
    /** What a plugin made, and below which reply. */
    made?: { message: string; extra: string };
}

/** What a plugin still makes, for a message that waits for it. */
export interface MadePart {
    type: "made";
    message: string;
    extra: string;
    /** Only named in the text by its id. */
    ref?: boolean;
    tag?: string;
    name?: string;
    status?: Extra["status"];
    images?: string[];
}

export interface FilePart {
    type: "file";
    name: string;
    text: string;
    /** Characters of the whole text, when this is only its start. The rest is in the Library. */
    size?: number;
    /** It goes along in full, however long it is. */
    whole?: boolean;
    /** Also through every compaction. */
    keep?: boolean;
    /** It was changed in the Library since. */
    newer?: boolean;
}

/** For a file that the text of an unsent message names: it goes along in full. */
export interface MarkPart {
    type: "whole";
    id: string;
    name: string;
    keep?: boolean;
}

export interface WholeFlags {
    whole?: boolean;
    keep?: boolean;
    newest?: boolean;
    /** Of a picture: the model gets how it was made. */
    told?: boolean;
}

export type Attachment = (ImagePart | FilePart) & {
    /** It came along because the text names it, and has its place there. */
    named?: string;
    /** Stays the same for good. Older files have none. */
    id?: string;
};

export interface AskControl {
    id: string;
    kind: "choice" | "choices" | "text" | "switch";
    label: string;
    options: { value: string; label: string; hint?: string }[];
    other: boolean;
    default: unknown;
    required: boolean;
}

/** A message that waits for the reply before it. */
export interface Queued {
    id: string;
    text: string;
    attachments: (Attachment | MadePart | MarkPart)[];
    created_at: number;
    /** The chat whose model wrote it. */
    from?: ContextPart["from"] | null;
    /** It goes into the reply that is being written, at its next step. */
    soon?: boolean;
}

/** Facts the app adds for the model. `at` marks a timed fact; without it, it came with a pressed button. */
export interface ContextPart {
    type: "context";
    /** Tells the model what the user did to the plan. */
    plan_at?: number;
    /** Plan first is on or off again, or its plan was accepted. */
    plan_first?: "on" | "off" | "accepted";
    /** The app sends the model on with the goal. */
    goal?: string;
    begins?: boolean;
    turn?: number;
    /** What is still missing. */
    why?: string;
    limit?: string;
    text: string;
    /** The button that asked. */
    title?: string;
    at?: number;
    /** Only for the model. */
    quiet?: boolean;
    /** A picture was here, which the user deleted. */
    gone?: boolean;
    /** The picture that the text names. */
    tag?: string;
    /** The card in an earlier message that this is about. */
    about?: {
        message: string;
        title: string;
        text: string;
        /** Its `data-card`, when that is not the title. */
        card?: string;
        source?: string;
        image?: string;
    };
    /** The model in another chat wrote this message. */
    from?: {
        chat: string;
        title: string;
        kind: "agent" | "chat" | "result";
        /** The chat that is asked. */
        about?: { id: string; title: string };
    };
    /** What an agent in the background gave back. */
    agent?: { id: string; title: string; worked: boolean };
    /** How a command in the background ended. */
    command?: { id: string; title: string; end: string; worked: boolean };
    /** The user wrote it while the reply was being written. */
    said?: boolean;
}

/** In a copy: one line for all the work, or only the pictures it made. */
export interface WorkedPart {
    type: "worked";
    text: string;
    images: string[];
    /** It was only thinking, for so many seconds. */
    thought?: number;
}

export type Part = WorkedPart | TextPart | ToolPart | Attachment | ContextPart;

/** Something a plugin made from a reply. */
export interface Extra {
    /** Stopped or failed: the pictures are how far it got. */
    partial?: boolean;
    id: string;
    plugin: string;
    /** Its id in this chat, such as `forge:fox-snow-2`. */
    tag?: string;
    /** The component of a plugin that asked for it. */
    source?: string;
    title: string;
    label: string;
    status: "running" | "done" | "error";
    note: string;
    images: string[];
    /** One picture with all of them on it. */
    sheet?: string;
    /** Of each picture, once others from the same start were deleted. */
    numbers?: number[];
    /** How it was made. */
    data?: Record<string, string | number>;
    seconds?: number | null;
    started?: number;
    /** The pictures it was made from. One that was deleted has no address. */
    from?: {
        tag: string;
        label: string;
        url: string;
    }[];
    /** By the user. */
    stopped?: boolean;
    /** How it looked when it was stopped. */
    preview?: string;
    /** The model gets it too. */
    shared?: boolean;
    /** The user chose whether the model gets it, also before it was finished. */
    wanted?: boolean;
    /** It went into a message of the user, or into a reply that was being written. */
    attached?: boolean;
    /** Kept until it is finished, to run it again as it was. */
    again?: {
        saved?: { body?: { seed?: number } };
    } | null;
}

export interface PluginSetting {
    key: string;
    /** The most letters of a text. */
    limit?: number;
    /** Of a field that `read` can offer something for: what the button below it says. */
    load?: string;
    /** Of names without `from`, which are typed: what each has to look like, and what is said when it does not. */
    pattern?: string;
    wrong?: string;
    /** How tall the box of a long text is. */
    rows?: number;
    /** Of a list: for a choice, what is usual for each of its options. */
    usual?: Record<string, Record<string, Record<string, unknown>>>;
    /** Shown only for these options of a choice. "" is none. */
    only?: Record<string, string[]>;
    /** Only for a single chat, not in general. */
    chat?: boolean;
    /** A heading above it. */
    group?: string;
    label: string;
    type: "text" | "long" | "url" | "number" | "switch" | "choice" | "names" | "list";
    default?: unknown;
    /** These are for numbers. */
    min?: number;
    max?: number;
    step?: number;
    whole?: boolean;
    /** A bar to drag. */
    bar?: boolean;
    hint?: string;
    options?: string[];
    /** Which of the plugin's `choices` to offer. */
    from?: string;
    /** For a list: what each entry has, what one is called, and the button that reads one from a file. */
    fields?: PluginSetting[];
    item?: string;
    read?: string;
    /** What a closed entry says about itself: "{width} × {height}". A part with an empty field is left out. */
    summary?: string[];
    /** Of a list in a list: the field an entry is called by, in place of a name. */
    by?: string;
    /** For the headings of its groups. */
    colours?: Record<string, string>;
    /** The group that starts here is closed at first. */
    fold?: boolean;
    /** Pick only from the names offered. */
    pick?: boolean;
    /** A field that needs the whole row. */
    wide?: boolean;
    /** For a field of a list: the setting that counts while it is empty, or what to say then, and the switch that must be on. */
    general?: string;
    empty?: string;
    when?: string;
    /** It picks an entry of this list, by its id. Only those where `with` is on. The picked one shows `mark`. */
    of?: string;
    with?: string;
    mark?: string;
}

export interface Plugin {
    id: string;
    name: string;
    description: string;
    bundled: boolean;
    enabled: boolean;
    ready: boolean;
    error: string;
    settings: PluginSetting[];
    values: Record<string, unknown>;
    /** What the asked chat changes. */
    own: { enabled?: boolean; settings?: Record<string, unknown> };
    blocks: { labels: string[]; title?: string; actions?: { id: string; label: string; hint?: string }[] }[];
    /** Components for visual replies. Without a script the plugin is off. */
    ui: {
        script: string | null;
        style: string | null;
        /** What its blocks are called, when all of them can be folded at once. */
        folding?: string | null;
        components: string[];
        actions: {
            id: string;
            label: string;
            hint?: string;
            /** The component it is for, if not for all. */
            for?: string;
        }[];
        /** Labels of code blocks it shows in a way of its own. */
        views: string[];
        /** What it can do with a picture that is there: one of its views, for a block that names the picture. */
        picture?: {
            view: string;
            label: string;
            hint?: string;
        } | null;
        /** Further buttons at the pictures it made. A command writes a card of its own, an action makes something from it. Not where one of the facts in `unless` is known. */
        pictures?: {
            id: string;
            label: string;
            hint?: string;
            icon?: string;
            command?: string;
            action?: string;
            unless?: string[];
        }[];
    } | null;
    /** Own words of the user for what it tells the model, and how many of them the original has changed under. */
    texts: {
        own: number;
        changed: number;
    };
    /** What it makes is worth a view of its own. */
    overview: boolean;
    commands: {
        /** Puts a block into the chat, with its buttons, and asks no model. */
        shows?: boolean;
        files?: boolean;
        id: string;
        label: string;
        hint?: string;
        /** It works on a text. */
        input?: boolean;
        placeholder?: string;
    }[];
}

export interface PluginList {
    folder: string;
    plugins: Plugin[];
}

export interface Usage {
    prompt_tokens: number | null;
    completion_tokens: number;
    estimated: boolean;
    tokens_per_second: number | null;
    finish_reason: string | null;
    context_changed?: string[];
    /** Messages from the start of the chat that no longer fitted. */
    left_out?: number;
}

export interface Message {
    id: string;
    chat_id: string;
    parent_id: string | null;
    role: "user" | "assistant";
    parts: Part[];
    model: string | null;
    status: "streaming" | "done" | "stopped" | "interrupted" | "error";
    error: string | null;
    usage: Usage | null;
    undo: object | null;
    extras: Extra[] | null;
    /** What the user could say next. */
    suggestions: string[] | null;
    /** Notes for the model in place of this message and all above it. */
    compact: {
        text: string;
        model: string;
        at: number;
        auto: boolean;
        edited?: boolean;
        /** Messages they tell of that were edited since. The model gets those as they are now. */
        changed?: string[];
        /** How many of them were deleted since. */
        gone?: number;
        /** How many messages they stand for. */
        messages: number;
        before: number;
        after: number;
        /** What the model thought first. */
        thought?: string;
        seconds?: number;
    } | null;
    /** Always sent as it is. */
    pinned: boolean;
    /** The plan as the user changed it here, after the call that wrote the last one (or none). Without steps it was thrown away. */
    plan: {
        at: number;
        after: string;
        steps: PlanStep[];
    } | null;
    form_state: Record<string, Record<string, unknown>> | null;
    created_at: number;
    phase?: "waiting" | "thinking" | "writing" | "calling" | "approval" | "checking" | "tool" | "compacting" | "queued";
    /** While waiting: how far the model is with the prompt, and when that was. */
    reading?: Reading & { at: number };
    /** How full the context is, while the reply is written. */
    size?: LiveSize;
}

/** `exact` when the model server counted, which it does at the end of each step. */
export interface LiveSize {
    tokens: number;
    exact: boolean;
    context_length: number | null;
    left_out: number;
}

/** Measured in this one request, so the time left is no guess from earlier ones. */
export interface Reading {
    read: number;
    total: number;
    reused: number;
    speed: number;
    seconds_left: number;
}

export type Sampling = Partial<Record<string, number>>;

/** What the user decided about a tool. */
export type Policy = "allow" | "ask" | "deny";

/** A folder of this computer that belongs to a workspace. `access` is any of the letters r, w and x, and what new chats start with. */
export interface Mount {
    id: string;
    name: string;
    path: string;
    access: string;
    /** Null: that of the workspace. */
    system_prompt: string | null;
    /** Whether it uses the memories above it, and whether the model may write to them. */
    memory_inherit: boolean;
    memory_contribute: boolean;
}

/** What a user may do with something. */
export type Level = "read" | "interact" | "full" | "own";

export interface Person {
    id: string;
    name: string;
    /** Only of oneself, and all of them for whoever runs the app. */
    email: string | null;
    /** Runs the app. */
    admin: boolean;
    /** May use its files, programs and tool servers. */
    computer: boolean;
    has_password: boolean;
}

/** Sorts chats. What is null comes from the folder around it, or else the mount, or else the workspace. */
export interface ChatFolder {
    level?: Level;
    id: string;
    mount_id: string | null;
    parent_id: string | null;
    name: string;
    access: string | null;
    system_prompt: string | null;
    /** Whether it uses the memories above it, and whether the model may write to them. */
    memory_inherit: boolean;
    memory_contribute: boolean;
}

export type MemoryLevel = "workspace" | "mount" | "folder" | "chat";

export interface Workspace {
    /** Empty when only something in it is shared. */
    level: Level | "";
    /** Null when it is yours. */
    owner: string | null;
    has_password: boolean;
    /** What its chats use when they set nothing themselves. */
    defaults: Usual;
    /** The look this user has only there. */
    look: object | null;
    /** Its password was not given yet, or its time is over. */
    locked: boolean;
    /** Hours until the password is asked for again. */
    relock: number | null;
    /** Minutes without anyone there until it locks. */
    lock_away: number | null;
    /** Once no window is in it, or none of CalHarness is open. */
    lock_left: boolean;
    lock_closed: boolean;
    /** Seconds until it locks, and whether that is for the hours of the password or because nobody is there. */
    locks_in: number | null;
    locks_by: "time" | "away" | null;
    /** Whether its Library has "All workspaces". */
    shared_library?: number;
    /** On which levels something is remembered. */
    memory_levels: MemoryLevel[];
    memory_on: boolean;
    /** Knowledge Bases of "All workspaces" that its chats do not use. Only for its owner. */
    knowledge_off?: string[];
    id: string;
    name: string;
    system_prompt: string | null;
    mounts: Mount[];
    folders: ChatFolder[];
}

/** What a chat works towards. See server/goals.py. */
export interface Goal {
    id: string;
    text: string;
    state: "on" | "paused" | "done" | "blocked" | "limit";
    /** Why it is paused. */
    why: "" | "user" | "stopped" | "error" | "restart" | "stuck";
    /** What the last check said, the error, or which limit it was. */
    said: string;
    turns: number;
    seconds: number;
    tokens: number;
    /** This turn only sums up. */
    last: boolean;
    /** The user saw that it is over. */
    seen?: boolean;
}

/** A chat that is being rewritten, or was. See server/rewriting.py. */
export interface Rewrite {
    phase: "scan" | "ready" | "work" | "review" | "done";
    /** Why it stands still: "user", "restart" or what went wrong. */
    paused: string;
    from: { id: string; title: string };
    instruction: string;
    /** Without a model. */
    find: boolean;
    rules: string;
    done: number;
    total: number;
    /** What the app replaces by itself, and in how many places. */
    words?: [string, string, number?][];
    /** Seconds, from the speed so far. */
    left?: number;
    /** What the user said to it while it worked. */
    said?: string[];
}

export interface Chat {
    rewrite: Rewrite | null;
    goal: Goal | null;
    /** Of its workspace. Only for the open chat. */
    usual?: Usual;
    id: string;
    /** Only in memory: a chat of its own, or a question on the side of another one. */
    temporary: "" | "chat" | "aside";
    /** Only in the list. */
    level?: Level;
    /** Of an agent: the chat it works for. */
    parent_id: string | null;
    /** Only in the list, of a question that an agent asked: that agent. */
    under?: string;
    workspace_id: string;
    mount_id: string | null;
    folder_id: string | null;
    created_at: number;
    /** Of an aside: the last message it took from the other chat. */
    starts_after?: string;
    /** Why the queue waits. Empty when it does not. */
    queue_paused: "" | "user" | "stopped" | "error" | "restart" | "made";
    /** What it may do in each mount. One that is missing has the access of the mount. */
    access: Record<string, string>;
    title: string;
    system_prompt: string | null;
    model: string | null;
    ui_mode: string | null;
    sampling: Sampling;
    pinned: boolean;
    /** Whether it uses the memories above it, and whether the model may write to them. */
    memory_inherit: boolean;
    memory_contribute: boolean;
    active_leaf_id: string | null;
    updated_at: number;
    servers: string[] | null;
    /** General settings this chat changes for itself. */
    overrides: Partial<Settings> & {
        plugins?: Record<string, object>;
        /** Server -> tool -> what counts in this chat only. */
        tool_policy?: Record<string, Record<string, Policy>>;
        /** Knowledge Bases this chat does not use. */
        knowledge_off?: string[];
    };
    running?: boolean;
    needs_answer?: boolean;
    /** The tool call that waits for the user. */
    waits_for?: string | null;
    /** What it asks, and whether it is a question or a tool to allow. */
    waits_text?: string;
    waits_as?: "question" | "approval";
}

export interface Model {
    id: string;
    name: string;
    loaded: boolean | null;
    context_length: number | null;
    vision?: boolean | null;
    /** The levels of its thinking, see efforts.ts. */
    efforts?: string[];
    max_context_length?: number | null;
    /** The name to load it by, and what is loaded of it. Only where models can be loaded from here. */
    key?: string;
    instances?: { id: string; config: Record<string, unknown> }[];
    size?: number | null;
    quantization?: string | null;
    /** How it is loaded. */
    details?: {
        engine: string | null;
        architecture: string | null;
        size: number | null;
        quantization: string | null;
        config: Record<string, unknown>;
    } | null;
}

export interface ModelServer {
    id: string;
    name: string;
    /** What it can do, see server/providers/base.py. */
    features: ("load" | "at_use" | "log" | "timings" | "thinks" | "slots")[];
    load_options: string[];
    /** A build that adds to the API of the usual one. */
    patched?: boolean;
    /** Whether it can do more shows once a model is loaded. */
    unsure?: boolean;
}

export interface Status {
    /** What administrators called models, by id. */
    names?: Record<string, string>;
    /** The program that runs the models. */
    server?: ModelServer | null;
    /** What is known of the requests: how far a prompt is, and those of other apps. */
    told?: {
        timing: boolean;
        others: boolean;
    };
    /** Of the region set in the system. */
    currency?: string;
    connected: boolean;
    models: Model[];
    error: string | null;
    loading?: { key: string; name: string; since: number } | null;
}

/** What is left out is decided by the model server. */
export interface LoadOptions {
    context_length?: number;
    eval_batch_size?: number;
    num_experts?: number;
    flash_attention?: boolean;
    offload_kv_cache_to_gpu?: boolean;
}

export interface Settings {
    load_options: Record<string, LoadOptions>;
    lmstudio_url: string;
    default_model: string;
    system_prompt: string;
    sampling: Sampling;
    ui_mode: string;
    continue_mode: string;
    during_reply: string;
    load_remote_images: boolean;
    live_html: boolean;
    /** A newer version is put in place at the next start. */
    auto_update: boolean;
    update_channel: "stable" | "prerelease";
    delete_unused_files: boolean;
    /** Made pictures become JPGs by themselves. */
    compress_pictures: boolean;
    /** After this many hours. */
    compress_after: number;
    compress_quality: number;
    /** Describe the files of the Library while nothing else is to do. */
    library_summaries: boolean;
    library_idle: number;
    /** From where on something in the Library is yellow and red: GB on the drive, and tokens. */
    library_size_colours: boolean;
    library_size_yellow: number;
    library_size_red: number;
    library_token_colours: boolean;
    library_token_yellow: number;
    library_token_red: number;
    /** Whether the model may change what is in "All workspaces". */
    library_shared: "ask" | "allow" | "never";
    /** What an administrator keeps for everyone. Hidden ones are not shown. */
    fixed: Partial<Record<UserKey, "see" | "hidden">>;
    /** What counts for everyone, where this user has something else. */
    usual: Partial<Settings>;
    load_by: "admins" | "everyone";
    openui_prompt: string;
    /** By its name, such as "Welsh". Empty is none. */
    language: string;
    language_2: string;
    /** Models that always take the second. */
    language_2_models: string[];
    turn_context: boolean;
    /** Which thoughts the model gets again. */
    /** Empty: high where the model has it. */
    reasoning_effort: string;
    send_thoughts: "all" | "reply" | "none";
    image_folders: string[];
    lmstudio_token: string;
    smart_titles: boolean;
    suggestions: boolean;
    summaries: boolean;
    summary_model: string;
    summary_tokens: number;
    summary_min: number;
    recaps: boolean;
    finish_jobs: boolean;
    /** Notes in place of old messages before the context is full. */
    compact: boolean;
    compact_at: number;
    memory_budget: number;
    energy_price: number;
    energy_currency: string;
    /** Users see when "Proxy as" was used on them. */
    registration: boolean;
    show_looks: boolean;
    appearance: object;
    max_steps: number;
    agent_steps: number;
    agents_at_once: number;
    /** After how many turns or minutes a goal stops. 0 is never. */
    goal_turns: number;
    goal_minutes: number;
    /** Who says that a goal is reached. */
    goal_check: "model" | "checked" | "always";
    /** Which model checks. Empty: that of the chat. */
    goal_model: string;
    tool_timeout: number;
    tool_result_limit: number;
    attach_limit: number;
    /** Keep how to take back what the model changed in files. */
    undo_files: boolean;
    undo_mb: number;
    /** Give the model AGENTS.md of the mount a chat is in. */
    project_notes: boolean;
    /** Seconds a tool waits for the user. 0 waits for as long as it takes. */
    answer_limit: number;
    /** Whether a judge looks at a call before the user is asked. */
    approval: "ask" | "auto" | "plan";
    /** What this server is called, for those who signed in and for everybody else. */
    title: string;
    public_title: string;
    /** Everybody sees `title`. */
    titles_linked: boolean;
    /** Search engines that may be asked, by id. */
    web_engines: string[];
    /** The address of the user's own SearXNG. */
    web_searxng: string;
    judge_url: string;
    judge_key: string;
    judge_model: string;
    judge_threshold: number;
    judge_llm: string;
    judge_rules: string;
    /** Whether risky calls get a recommendation without a click. */
    judge_advice: boolean;
    attention_sound: boolean;
    monitor_log: boolean;
    monitor_seconds: number;
}

/** One file the model changed, that can be put back. */
export interface FileChange {
    message_id: string;
    call_id: string | null;
    path: string;
    undone: boolean;
}

export interface Server {
    id: string;
    title: string;
    kind: "builtin" | "mcp";
    status: string;
    error: string;
    output: string;
    config: object | null;
    enabled: boolean;
    by_default: boolean;
    use_notes: boolean;
    loading: string;
    notes: string;
    /** As with plugins. */
    texts: { own: number; changed: number };
    tokens: number;
    tools: {
        name: string;
        description: string;
        policy: string;
        /** Seconds it waits for the user. Null follows the general setting. */
        limit: number | null;
    }[];
}

export interface ServerList {
    servers: Server[];
    problem: string;
    file: string;
}

export type SentPart = { type: "text"; text: string } | { type: "image_url"; image_url: { url: string } };

export interface SentMessage {
    reasoning_content?: string;
    role: string;
    content: string | SentPart[];
    tokens: number;
    tool_call_id?: string;
    tool_calls?: { id: string; function: { name: string; arguments: string } }[];
}

export interface ChatContext {
    sections: { id: string; title: string; text: string; tokens: number }[];
    messages: SentMessage[];
    message_tokens: number;
    left_out: number;
    tools: { function: { name: string; description?: string }; tokens: number }[];
    tool_tokens: number;
    last_prompt_tokens: number | null;
    context_length: number | null;
    /** Kept free for the reply. */
    room: number | null;
    /** Which parts of the fixed start are no longer as last sent. Null before the first reply. */
    changed: string[] | null;
    options: Record<string, unknown>;
}

export interface ChatSize {
    /** Old messages become notes when it gets full. */
    compact?: boolean;
    /** A reply is being written, so this moves. */
    live?: boolean;
    tokens: number;
    context_length: number | null;
    room: number | null;
    left_out: number;
    scale: number;
    groups: {
        name: string;
        tokens: number;
        /** Of whole files: each of them. */
        files?: {
            id: string | null;
            message?: string;
            name: string;
            tokens: number;
            keep?: boolean;
            /** An article that every chat gets. */
            always?: boolean;
        }[];
    }[];
    last: {
        prompt_tokens: number | null;
        completion_tokens: number | null;
        tokens_per_second: number | null;
        time_to_first_token: number | null;
    };
}

export interface SearchHit {
    chat_id: string;
    title: string;
    messages: { id: string; role: string; snippet: string }[];
}

/** What the model does beside replies: titles, recaps, summaries. With numbers when it goes through a whole chat. */
export interface Working {
    what: string;
    done?: number;
    total?: number;
}

/** A command that runs in the background of a chat. */
export interface ChatCommand {
    id: string;
    title: string;
    since: number;
}

export interface LiveNotes {
    phase: "reading" | "thinking" | "writing";
    thought: string;
    text: string;
    messages: number;
    before: number;
    auto: boolean;
    model: string;
    /** How far the model is with the chat, when that is known. */
    reading?: Reading & { at: number };
    /** How long it had taken, and when the page was told. */
    seconds: number;
    at: number;
}

/** Something that is remembered in one chat, see server/memories.py. */
export interface Memory {
    number: number;
    text: string;
    by: "model" | "user";
    created_at: number;
    updated_at: number;
}

export type ServerEvent =
    | {
          type: "state";
          chat: Chat;
          messages: Message[];
          running: string | null;
          queue: Queued[];
          changes: FileChange[];
          memories: Memory[];
          /** The notes that are being written. */
          compacting: Omit<LiveNotes, "at"> | null;
          working: Working | null;
          commands: ChatCommand[];
      }
    | { type: "working"; working: Working | null }
    | { type: "delta"; message_id: string; index: number; kind: "text" | "reasoning"; text: string }
    | { type: "part"; message_id: string; index: number; part: Part }
    | { type: "phase"; message_id: string; phase: Message["phase"]; reading?: Reading }
    | { type: "size"; message_id: string; size: LiveSize }
    | { type: "notes"; kind: "text" | "reasoning" | "retag" | "reading"; text: string; reading?: Reading }
    | { type: "notice"; message_id: string; text: string }
    | {
          type: "rewriting";
          step: "reading" | "thinking" | "writing";
          texts: { n: number; who: string; message_id: string }[];
          /** All of it so far. */
          text: string;
      }
    | { type: "deleted" };

// --- the monitor ---
export interface Gpu {
    name: string;
    load: number | null;
    memory: { used: number; total: number } | null;
    temperature: number | null;
    fan: number | null;
    power: number | null;
    power_limit: number | null;
    pcie: { gen: number | null; lanes: number | null; into: number | null; out: number | null };
}

export interface Hardware {
    gpus: Gpu[];
    cpu: { name: string; cores: number | null; threads: number | null; load: number };
    ram: { used: number; total: number };
    disk: { read: number; write: number } | null;
}

export interface MonitorPoint {
    at: number;
    speed: number | null;
    /** Of reading prompts. */
    read?: number | null;
    load: (number | null)[];
    memory: (number | null)[];
    temperature: (number | null)[];
    power: number | null;
    pcie: number | null;
    cpu: number | null;
    ram: number | null;
    disk: number | null;
    /** VRAM and RAM of the programs that have a name here, such as LM Studio. */
    programs?: Record<string, [number | null, number]>;
}

/** `known` ones are the program for models, CalHarness and what plugins look for. The others just use graphics memory. */
export interface ProgramUse {
    name: string;
    known: boolean;
    vram: number | null;
    ram: number;
    /** Of processes. 0 when it does not run. */
    count: number;
    processes: { pid: number; name: string; path: string; vram: number | null; ram: number }[];
    data?: Record<string, string | number>;
    note?: string;
}

/** `what` is null for a request that did not come from CalHarness. */
export interface RunningCall {
    what: string | null;
    phase: string;
    tokens: number | null;
    speed: number | null;
    seconds: number;
    reading: Reading | null;
    /** How its prompt was read, once that is over and if it was told. */
    prompt?: Reading | null;
}

export interface RequestRow {
    id: string;
    ended: number;
    what: string | null;
    model: string;
    status: "done" | "stopped" | "error";
    prompt: number | null;
    reused: number | null;
    output: number | null;
    speed: number | null;
    read_speed: number | null;
    seconds: number | null;
    accepted: number | null;
    drafted: number | null;
    /** Electricity, in watt-hours. */
    wh?: number | null;
}

/** By local day, such as 2026-12-26. */
export type Energy = Record<string, { wh: number; requests: number; tokens: number }>;

export interface MonitorState {
    state: "idle" | "reading" | "generating" | "queued" | "error";
    running: RunningCall[];
    queued: number;
    hardware: Hardware | null;
    models: Model[];
    cache: { prompts: number; used: number; limit: number } | null;
    /** Something tells how prompts are read: the log of LM Studio, or the answers. */
    log: boolean;
    /** So does it for other programs. */
    others?: boolean;
    server?: ModelServer | null;
    point: MonitorPoint;
    programs?: ProgramUse[] | null;
    history?: MonitorPoint[];
    rows?: RequestRow[];
    energy?: Energy;
}

/** What a workspace sets for its chats: a model, and which one of a plugin's list, such as a preset. */
export interface Usual {
    model?: string;
    plugins?: Record<string, Record<string, string>>;
}
