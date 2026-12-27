-- What each user sets for themselves, see config.SERVER_LEVEL. What is in `settings` is what counts for everyone who sets nothing.
CREATE TABLE user_settings (
    user_id TEXT NOT NULL,
    key     TEXT NOT NULL,
    value   TEXT NOT NULL,             -- JSON
    PRIMARY KEY (user_id, key)
);
-- What is set now stays what everyone gets, and is the first user's own.
INSERT INTO user_settings(user_id, key, value) SELECT 'first', key, value FROM settings WHERE key IN (
    'default_model', 'system_prompt', 'sampling', 'ui_mode', 'live_html', 'openui_prompt', 'turn_context', 'send_thoughts', 'continue_mode', 'load_remote_images', 'library_shared',
    'smart_titles', 'suggestions', 'recaps', 'finish_jobs', 'summaries', 'compact', 'compact_at', 'summary_model', 'summary_tokens', 'summary_min', 'max_steps', 'goal_turns', 'goal_minutes',
    'goal_check', 'goal_model', 'tool_timeout', 'tool_result_limit', 'attach_limit', 'answer_limit', 'undo_files', 'project_notes', 'approval', 'attention_sound');
