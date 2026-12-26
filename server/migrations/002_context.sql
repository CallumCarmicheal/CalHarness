-- A hash of each prompt section last sent, to tell when the fixed start of the prompt changed.
ALTER TABLE chats ADD COLUMN baseline TEXT;
