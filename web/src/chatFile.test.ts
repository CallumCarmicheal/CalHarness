import { expect, test } from "vitest";
import { isChatFile, partKey, shownIn, without, type FileChat } from "./chatFile";

test("tells chats from other JSON", () => {
    expect(isChatFile('{"name":"a","messages":[{"versions":[],"currentlySelected":0}]}')).toBe(true);
    expect(isChatFile('\n {"format":"calharness-chat","messages":[]}')).toBe(true);
    // A request to a model has messages too, and is something to talk about.
    expect(isChatFile('{"model":"x","messages":[{"role":"user","content":"hi"}]}')).toBe(false);
    expect(isChatFile('{"messages":[]}')).toBe(false);
    expect(isChatFile('{"messages": [')).toBe(false);
    expect(isChatFile('{"messages":[null]}')).toBe(false);
    expect(isChatFile('What does "messages": mean?')).toBe(false);
});

const text = (t: string) => ({ type: "text", text: t });

const CHAT: FileChat = {
    format: "calharness-chat",
    chat: { title: "A" },
    active: "e",
    messages: [
        { id: "a", parent_id: null, role: "user", parts: [text("one")], selected_child_id: "b" },
        {
            id: "b",
            parent_id: "a",
            role: "assistant",
            parts: [{ type: "reasoning", text: "hm" }, { type: "tool", tool: "x" }, text("two")],
            selected_child_id: "c"
        },
        { id: "c", parent_id: "b", role: "user", parts: [text("three")], selected_child_id: "e" },
        { id: "d", parent_id: "c", role: "assistant", parts: [text("an older version")] },
        { id: "e", parent_id: "c", role: "assistant", parts: [{ type: "tool", tool: "x" }] }
    ]
};

test("leaves out messages and parts, and joins what is left", () => {
    expect([...shownIn(CHAT)].sort()).toEqual(["a", "b", "c", "e"]);

    expect(without(CHAT, new Set())).toEqual({
        ...CHAT,
        messages: CHAT.messages.map((m) => ({ ...m, selected_child_id: m.selected_child_id ?? null }))
    });

    const less = without(CHAT, new Set(["c", partKey("b", 1)]));

    expect(less.messages.map((m) => [m.id, m.parent_id, m.parts.length])).toEqual([
        ["a", null, 1],
        ["b", "a", 2],
        ["d", "b", 1],
        ["e", "b", 1]
    ]);

    expect(less.messages[1].selected_child_id).toBe("e");
    // A reply without anything left goes too, and the chat then ends above it.
    const end = without(CHAT, new Set([partKey("e", 0)]));

    expect(end.messages.map((m) => m.id)).toEqual(["a", "b", "c", "d"]);
    expect(end.active).toBe("c");
    expect(without(CHAT, new Set(["a", "b", "c", "d", "e"]))).toMatchObject({ messages: [], active: null });
});
