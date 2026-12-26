-- What the chats of a place start with. NULL means: as the place around it, which is the folder above, then the mount, then the workspace.
ALTER TABLE folders ADD COLUMN access TEXT CHECK (access IN ('', 'r', 'w', 'x', 'rw', 'rx', 'wx', 'rwx'));
ALTER TABLE folders ADD COLUMN system_prompt TEXT;
ALTER TABLE mounts ADD COLUMN system_prompt TEXT;
