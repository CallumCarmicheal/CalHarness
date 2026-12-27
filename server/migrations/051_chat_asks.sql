-- Of an agent that answers a question about another chat: that chat. Its messages are read there each time and never copied, see Agent.behind.
ALTER TABLE chats ADD COLUMN asks TEXT;
