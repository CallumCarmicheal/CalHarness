import { expect, test } from "vitest";
import { splitReply } from "./segments";
import { fenceFor, labelFor, mergeRequest, placeIn } from "./telling";

test("a label says where its text belongs", () => {
    for (const [source, key] of [
        ["plugin-forge", "ui.prompt"],
        ["My server 1.0", "tool/read:file/päth"]
    ]) {
        expect(labelFor(source, key)).not.toMatch(/\s/);
        expect(placeIn(labelFor(source, key))).toEqual({ source, key });
    }

    for (const label of ["python", "own-text:", "own-text:a", "own-text:a:b:c", "own-text:%:b"]) {
        expect(placeIn(label)).toBeNull();
    }
});

test("the fence is longer than those inside", () => {
    expect(fenceFor("plain `code`")).toBe("```");
    expect(fenceFor("a", "````\nx\n````")).toBe("`````");

    const text = mergeRequest(
        { source: "plugin-forge", name: "Forge", kind: "plugin", texts: [] },
        {
            key: "prompt",
            original: "new\n```forge\n```",
            base: "old",
            how: "replace",
            text: "mine",
            result: "mine",
            tokens: 1,
            earlier: []
        }
    );

    expect(text).toContain("````own-text:plugin-forge:prompt");

    for (const part of ["old", "mine", "```forge"]) {
        expect(text).toContain(part);
    }
});

test("a merged text keeps its own code blocks, also in a fence that is too short", () => {
    const label = labelFor("plugin-forge", "prompt");
    const body = "Write:\n\n```forgeui\n<id>a</id>\n```\n\nand\n\n```openui-lang\nroot = Card([])\n```\nend";

    for (const fence of ["```", "``````"]) {
        const parts = splitReply(`Here:\n\n${fence}${label}\n${body}\n${fence}\n\nDone.`);

        expect(parts).toEqual([
            { kind: "markdown", text: `Here:\n\n\`\`\`\`${label}\n${body}\n\`\`\`\`\n\nDone.`, closed: true }
        ]);
    }

    expect(splitReply(`\`\`\`${label}\n${body}`)[0].text).toBe(`\`\`\`\`${label}\n${body}`); // Still being written.
});
