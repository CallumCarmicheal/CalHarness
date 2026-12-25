export type TextPart = { type: "text" | "reasoning"; text: string };
export type ToolPart = { type: "tool"; call_id: string; name: string; status: string };
export type ImagePart = { type: "image"; url: string };
export type Part = TextPart | ToolPart | ImagePart;

export type Usage = {
  prompt_tokens: number | null;
  completion_tokens: number;
  estimated: boolean;
  tokens_per_second: number | null;
  finish_reason: string | null;
};

export type Message = {
  id: string;
  chat_id: string;
  parent_id: string | null;
  role: "user" | "assistant";
  parts: Part[];
  model: string | null;
  status: "streaming" | "done" | "stopped" | "interrupted" | "error" | "awaiting_approval";
  error: string | null;
  usage: Usage | null;
  undo: object | null;
  created_at: number;
  phase?: "waiting" | "thinking" | "writing";
};

export type Sampling = Partial<Record<string, number>>;

export type Chat = {
  id: string;
  title: string;
  system_prompt: string | null;
  model: string | null;
  ui_mode: string | null;
  sampling: Sampling;
  pinned: boolean;
  active_leaf_id: string | null;
  updated_at: number;
  running?: boolean;
};

export type Model = { id: string; name: string; loaded: boolean | null; context_length: number | null };
export type Status = { connected: boolean; models: Model[]; error: string | null };

export type Settings = {
  lmstudio_url: string;
  default_model: string;
  system_prompt: string;
  ui_mode: string;
  continue_mode: string;
  load_remote_images: boolean;
};

export type ServerEvent =
  | { type: "state"; chat: Chat; messages: Message[]; running: string | null }
  | { type: "delta"; message_id: string; index: number; kind: "text" | "reasoning"; text: string }
  | { type: "phase"; message_id: string; phase: Message["phase"] }
  | { type: "notice"; message_id: string; text: string }
  | { type: "deleted" };
