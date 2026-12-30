-- Agents that work while their chat goes on. How one stands is read from its reply. `told`: the chat has the result.
CREATE TABLE background_agents (
    reply_id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats(id) ON DELETE CASCADE,
    message_id TEXT NOT NULL,
    hops INTEGER NOT NULL DEFAULT 0,
    told INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX background_agents_of_chat ON background_agents(chat_id, told);
