import { expect, test } from "vitest";
import { phrase, tally } from "./Steps";
import type { TextPart, ToolPart } from "./types";

const call = (tool: string, status: ToolPart["status"] = "done"): ToolPart => ({
    type: "tool",
    call_id: tool + status,
    name: tool,
    tool,
    args: {},
    status
});

const thought: TextPart = { type: "reasoning", text: "x", seconds: 4 };

test("tool names become words", () => {
    expect(["list_images", "readFile", "echo", "run", "constructor"].map(phrase)).toEqual([
        "listed images",
        "read file",
        "used echo",
        "used run",
        "used constructor"
    ]);
});

test("the line counts what really ran", () => {
    expect(
        tally([thought, call("list_images"), call("view_images"), call("view_images"), call("run_command", "denied")])
    ).toBe("Listed images, viewed images ×2");

    expect(tally([thought, call("run_command", "denied")])).toBe("Thought for 4.0 seconds");
});
