import { expect, test } from "vitest";
import { serverFrom, splitCommand } from "./serverText";

const made = (text: string) => {
    const m = serverFrom(text)!;

    return [m.name, JSON.parse(m.json).mcpServers[m.name]];
};

test("a server from a command or an address", () => {
    expect(made("uvx mcp-server-fetch --ignore-robots-txt")).toEqual([
        "fetch",
        { command: "uvx", args: ["mcp-server-fetch", "--ignore-robots-txt"] }
    ]);

    expect(made('npx -y @modelcontextprotocol/server-filesystem@1.2 "C:\\My Files"')).toEqual([
        "filesystem",
        { command: "npx", args: ["-y", "@modelcontextprotocol/server-filesystem@1.2", "C:\\My Files"] }
    ]);

    expect(made("TOKEN=abc python C:\\tools\\weather.py")).toEqual([
        "weather",
        { command: "python", args: ["C:\\tools\\weather.py"], env: { TOKEN: "abc" } }
    ]);

    expect(made("https://mcp.example.com/mcp")).toEqual(["example", { url: "https://mcp.example.com/mcp" }]);
    expect(splitCommand(`"C:\\Program Files\\a.exe" --x='1 2'`)).toEqual(["C:\\Program Files\\a.exe", "--x=1 2"]);
});

test("JSON stays as it is", () => {
    for (const text of ["", '{"mcpServers": {}}', '"name": {"command": "x"}']) {
        expect(serverFrom(text)).toBeNull();
    }
});
