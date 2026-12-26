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
- Raster formats only, by extension, sent with `nosniff`. No SVG. Paths outside the allowed folders are refused
  as text, before anything opens them: opening a network path can already send Windows credentials.
- Allowed folders are a setting. The default is the real Pictures folder, read from the registry on Windows.
- Reject cross-site requests to that endpoint, since it is a GET.
- The OpenUI renderer rewrites local paths to that endpoint; the model never builds URLs.

## OpenUI in the browser

- `segments.ts` splits a reply into markdown and blocks. `OpenUIBlock.tsx` renders one block and owns its errors,
  form values, links and images. It loads on demand, being most of the app's code.
- `openuiLibrary.tsx` overrides the stock Table, which ignores a column's `number` type.
- Local paths are rewritten in the code text, so every component that takes an image works.
- While a reply streams, a half-written address is blanked, or the browser would request it.
- Form values are saved per message under `"<part>.<segment>"`. Buttons send the form's labels, not field names.
- The app's base CSS excludes `[class*="openui-"]`, because OpenUI relies on browser defaults for some properties.

## Security rules

- Bind to 127.0.0.1. Check `Host`. State changes need same-origin `Origin` + JSON.
- CSP `default-src 'self'`, `connect-src 'self'`.
- Tool results are untrusted data and never change permissions or settings.

## Git

No AI attribution in commits, ever. A global hook enforces it; never bypass it.
