# Architecture and decisions

## Backend: Python (decided 25 Dec 2026)

The user left the language open. Python was chosen because it is on their PATH and Node is
not, so running the app needs nothing new. The venv with `mcp` is about 69 MB (limit 100).
Node is build-only: pnpm downloads the pinned version named in `web/package.json`.

## Tool providers (extension point)

The agent loop never talks to MCP directly. It asks a registry of providers, each of which
lists tools and runs a call. MCP servers are one provider; built-in tools are another.
File reading or command tools later mean adding a provider, not changing the loop.
Permissions, timeouts, result caps and approval cards sit above providers, so every tool
gets them.

## Local images

- The model needs real file names, so a built-in `list_images` tool lists a folder.
- The server exposes images through a same-origin endpoint, only from folders the user has
  allowed. Resolve the real path before checking it (blocks `..`, symlinks, junctions).
- Raster formats only, checked by content. No SVG, no UNC paths.
- Reject cross-site requests to that endpoint, since it is a GET.
- The OpenUI renderer rewrites local paths to that endpoint; the model never builds URLs.

## Security rules

- Bind to 127.0.0.1. Check `Host`. State changes need same-origin `Origin` + JSON.
- CSP `default-src 'self'`, `connect-src 'self'`.
- Tool results are untrusted data and never change permissions or settings.

## Git

No AI attribution in commits, ever. A global hook enforces it; never bypass it.
