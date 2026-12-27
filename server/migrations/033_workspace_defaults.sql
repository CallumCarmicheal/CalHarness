-- What the chats of a workspace use when they set nothing themselves: {"model"?: id, "plugins"?: {plugin: {setting: id of one in a list}}}.
ALTER TABLE workspaces ADD COLUMN defaults TEXT;
