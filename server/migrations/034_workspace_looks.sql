-- A look that one user has in one workspace, in place of their own. No row means: as everywhere else.
CREATE TABLE workspace_looks (
    user_id      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    appearance   TEXT NOT NULL,
    PRIMARY KEY (user_id, workspace_id)
);
