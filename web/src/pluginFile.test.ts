import { expect, test } from "vitest";
import { pluginText, readPluginFile, toSave } from "./pluginFile";
import type { PluginSetting } from "./types";

const SETTINGS = [
    { key: "url", type: "url", label: "", group: "Connection" },
    { key: "usual", type: "text", label: "", of: "presets", group: "Presets" },
    { key: "presets", type: "list", label: "", group: "Presets" }
] as PluginSetting[];

const plugin = { id: "forge", name: "Forge", settings: SETTINGS };

const theirs = {
    url: "http://b",
    usual: "2",
    presets: [
        { id: "1", name: "Photo", steps: 9 },
        { id: "2", name: "Drawn" }
    ]
};

const mine = {
    url: "http://a",
    usual: "3",
    presets: [
        { id: "1", name: "Photo" },
        { id: "3", name: "Drawn" }
    ]
};

test("settings of a plugin go out and come back", () => {
    expect(readPluginFile(pluginText({ id: "forge", values: { ...theirs, old: 1 } }), plugin)).toEqual(theirs);
    expect(() => readPluginFile(pluginText({ id: "other", values: {} }), plugin)).toThrow("another plugin");

    for (const text of ["", "x", "null", '{"format":"calharness-plugin","plugin":"forge","version":2,"settings":{}}']) {
        expect(() => readPluginFile(text, plugin)).toThrow();
    }
});

test("they are added to mine, or replace them, by group", () => {
    const all = new Set(["Connection", "Presets"]);

    expect(toSave(SETTINGS, mine, theirs, all, false)).toEqual(theirs);

    expect(toSave(SETTINGS, mine, theirs, new Set(["Presets"]), true)).toEqual({
        usual: "3",
        presets: [
            { id: "1", name: "Photo", steps: 9 },
            { id: "3", name: "Drawn" },
            { id: "2", name: "Drawn 2" }
        ]
    });
});
