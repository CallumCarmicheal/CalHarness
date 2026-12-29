# Security

## Reporting a problem

Please do not open a public issue for a security hole. Use [Report a vulnerability](https://github.com/CallumCarmicheal/CalHarness/security/advisories/new) on GitHub instead, which only I can read. If that page does not work, open an issue that says you found something, without the details, and I will get in touch.

It helps to know which version you have (the name of the zip or the commit), what you did and what happened. Leave out your own chats and passwords.

I work on this in my spare time, so an answer can take a few days. Fixes go into the newest version only.

## What counts

CalHarness is made for your own computer and for people you trust with an account. These are problems I want to hear about:

- Getting in without signing in, or seeing or changing what belongs to another user
- Opening a workspace or a shared link that has a password without knowing it
- A shared link that shows more than what was shared
- A reply, a tool result, a website or an imported chat that runs code in the page, changes a setting or gets a tool approved
- A tool that runs although it is off, or without the question it should have asked
- Passwords, API keys or the secrets of MCP servers in logs, exports or the page

## What is known

- There is no sandbox. A command you allow can do anything your user account can do, and so can a plugin or an MCP server on your computer.
- Auto-approve asks a model, and a model can be wrong. Do not rely on it to stop an attack.
- Chats are stored without encryption, also in a workspace with a password. Whoever can read the `data` folder can read them.
- By default only your own computer can reach CalHarness. If you open it to your network over plain HTTP, others there can read along. Use HTTPS for that, see [.env.example](.env.example).
