import { createParser } from "@openuidev/react-lang";
import { describe, expect, it } from "vitest";
import strings from "../../tests/openui_strings.json";
import { describeForm, formLabels } from "./formText";
import { localImageUrl, withLocalImages, withoutHalfAddress, withPlainStrings } from "./localImages";
import { splitReply } from "./segments";

const F = "```";

const kinds = (text: string) =>
    splitReply(text)
        .map((s) => `${s.kind}${s.closed ? "" : "…"}`)
        .join(" ");

const url = (path: string) => `/api/local-image?path=${encodeURIComponent(path)}`;

describe("splitReply", () => {
    it.each([
        ["plain text", "markdown"],
        [`before\n${F}openui-lang\nroot = Card([])\n${F}\nafter`, "markdown openui markdown"],
        [`${F}openui-lang\nroot = Card([`, "openui…"],
        [`${F}openui\nroot = A()\n${F}\n${F}openui-lang\nroot = B()\n${F}`, "openui openui"],
        [`${F}\nroot = Card([])\n${F}`, "openui"],
        [`${F}jsx\nroot = Card([])\n${F}`, "openui"],
        [`root = Card([a])\na = TextContent("x")`, "openui…"],
        [`root = Card([])\n${F}`, "openui"],
        [`${F}python\nroot = tk.Tk()\n${F}`, "markdown"],
        [`${F}python\nprint("root = Card(")\n${F}\ntext`, "markdown"],
        [`~~~~md\n${F}openui-lang\nroot = Card([])\n${F}\n~~~~`, "markdown"],
        ["The root = Card([]) line comes first.", "markdown"],
        ["", ""]
    ])("%j", (text, expected) => expect(kinds(text)).toBe(expected));

    it("keeps other code whole", () => {
        const text = `a\n${F}js\nlet x\n${F}\nb`;

        expect(splitReply(text)[0].text).toBe(text);
    });
});

describe("local images", () => {
    it.each([
        ["C:/My Pics/a (1).jpg", "C:/My Pics/a (1).jpg"],
        ["C:\\Pics\\a.jpg", "C:\\Pics\\a.jpg"],
        ["file:///C:/My%20Pics/a.jpg", "C:/My Pics/a.jpg"],
        ["file:///home/me/a.jpg", "/home/me/a.jpg"],
        ["file:///C:/100%.jpg", "C:/100%.jpg"]
    ])("%s", (path, file) => expect(localImageUrl(path)).toBe(url(file)));

    it("leaves other addresses alone", () => {
        for (const other of ["https://example.com/a.jpg", "/a.jpg", "data:image/png;base64,x"]) {
            expect(localImageUrl(other)).toBeNull();
        }

        const code = 'a = Image("x", "https://example.com/C:/a.jpg")\nb = TextContent("Saved in C:/Pics/a.jpg")';

        expect(withLocalImages(code)).toBe(code);
    });

    it("rewrites paths inside code", () => {
        expect(withLocalImages(`Image("Bob's", "C:/Bob's.jpg"), Image('b', 'D:/b.PNG')`)).toBe(
            `Image("Bob's", "${url("C:/Bob's.jpg")}"), Image('b', '${url("D:/b.PNG")}')`
        );

        expect(withLocalImages('Image("a", "C:\\\\Pics\\\\a.jpg")')).toBe(`Image("a", "${url("C:\\Pics\\a.jpg")}")`);
    });

    it("drops only half-written addresses", () => {
        expect(withoutHalfAddress('a = Image("x", "https://exam')).toBe('a = Image("x", ""');

        for (const half of ["C", "C:", "C:/Us", "ht", "https", "https:", "file:///C"]) {
            expect(withoutHalfAddress(`a = Image("x", "${half}`)).toBe('a = Image("x", ""');
        }

        for (const whole of [
            'a = Image("x", "https://e.com/a.jpg")',
            'a = TextContent("It is',
            'a = TextContent("see https://e.com'
        ]) {
            expect(withoutHalfAddress(whole)).toBe(whole);
        }
    });
});

it("describes a form in its own words", () => {
    const el = (typeName: string, props: object) => ({ type: "element", typeName, props });

    const labels = formLabels(
        el("Card", {
            children: [
                el("Form", {
                    fields: [
                        el("FormControl", { label: "Where to?", input: el("Input", { name: "to" }) }),
                        el("FormControl", {
                            label: "Pace",
                            input: el("RadioGroup", {
                                name: "pace",
                                items: [el("RadioItem", { label: "Slow", value: "s" })]
                            })
                        }),
                        el("FormControl", {
                            label: "Extras",
                            input: el("CheckBoxGroup", {
                                name: "x",
                                items: [el("CheckBoxItem", { label: "Food", name: "f" })]
                            })
                        })
                    ]
                })
            ]
        })
    );

    expect(
        describeForm(
            {
                to: { value: "Rome" },
                pace: { value: "s" },
                x: { value: { f: true, g: false } },
                empty: { value: "" },
                n: { value: [3] }
            },
            labels
        )
    ).toBe("- Where to? Rome\n- Pace: Slow\n- Extras: Food\n- n: 3");
});

it("addresses inside the app wait until they are complete", () => {
    expect(withoutHalfAddress('i = Image("a", "/api/media/12')).toBe('i = Image("a", ""');
    expect(withoutHalfAddress('i = Image("a", "/api/media/1.png")')).toBe('i = Image("a", "/api/media/1.png")');
});

it("reads code between three quotes as one string", () => {
    const code = `py = CodeBlock("python", '''def greet(name):\n    return f"{name} \\n"''')\nend = TextContent("it is '''fine''' and \\"quoted\\"")`;

    expect(withPlainStrings(code)).toBe(
        `py = CodeBlock("python", ${JSON.stringify('def greet(name):\n    return f"{name} \\n"')})\nend = TextContent("it is '''fine''' and \\"quoted\\"")`
    );

    expect(withPlainStrings('a = CodeBlock("js", """let x = "";\nx')).toBe(
        `a = CodeBlock("js", ${JSON.stringify('let x = "";\nx')}`
    ); // Still being written.

    expect(withPlainStrings('a = Input("x", "", "")')).toBe('a = Input("x", "", "")');
});

it("a name with a hyphen is one name, and not a subtraction", () => {
    const code = 'root = Card([solo-bed, c])\nsolo-bed = Text("solo-bed")\nc = Text(solo-tax)';

    expect(withPlainStrings(code)).toBe('root = Card([solo_bed, c])\nsolo_bed = Text("solo-bed")\nc = Text(solo-tax)');
});

it.each(strings)("reads the string %j as it is meant", (written, means) => {
    const component = (name: string) => ({ properties: { [name]: {} }, required: [name] });
    const parser = createParser({ $defs: { Card: component("children"), Text: component("text") } } as never, "Card");
    const { root } = parser.parse(withPlainStrings(`root = Card([t])\nt = Text(${written}`));

    expect((root as any).props.children[0].props.text).toBe(means);
});
