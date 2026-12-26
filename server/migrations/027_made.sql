-- For the overview of what plugins made. Few messages have something, and it stands behind long texts.
CREATE INDEX messages_made ON messages(chat_id) WHERE extras IS NOT NULL;
