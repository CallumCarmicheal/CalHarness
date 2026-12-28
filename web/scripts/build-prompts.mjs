// Generates server/prompts/ from the installed OpenUI library, so the signatures cannot drift.
// Run with: pnpm prompts
import { mkdirSync, writeFileSync } from "node:fs";
import { createParser } from "@openuidev/react-lang";
import { openuiChatLibrary } from "@openuidev/react-ui/genui-lib";
import { Grid } from "../src/grid.ts";
import { withPlainStrings } from "../src/localImages.ts";

const library = openuiChatLibrary.extend({ components: { add: [Grid] } });

const OUT = new URL("../../server/prompts/", import.meta.url);

const COMPACT = `Card CardHeader TextContent Callout Image ImageGallery CodeBlock Grid Table Col EditableTable
  BarChart HorizontalBarChart LineChart AreaChart PieChart RadarChart Series ScatterChart ScatterSeries Point TagBlock EntityList Tabs TabItem Accordion AccordionItem Steps StepsItem Carousel
  ListBlock ListItem FollowUpBlock FollowUpItem Buttons Button Form FormControl Input TextArea
  Select SelectItem DatePicker Slider CheckBoxGroup CheckBoxItem RadioGroup RadioItem SwitchGroup SwitchItem`.split(
    /\s+/
);

const HOW = `## Visual replies with OpenUI

You can show real interface elements in the chat: tables, charts, images, carousels, tabs, forms and buttons. You do this by writing a small language called openui-lang in a fenced code block:

\`\`\`openui-lang
root = Card([title, body])
title = CardHeader("Hello")
body = TextContent("Text with **markdown**.")
\`\`\`

{{MODE}}

Every block is complete and stands alone. Never refer to an earlier block or write only the changed lines. To change something you showed before, write the whole block again.

### Syntax
1. One statement per line: \`name = Expression\`. The first line is \`root = Card([...])\`.
2. An expression is a "string", a number, true, false, null, an [array], an {object: "value"}, a name, or a Component(...).
3. Arguments go by position, never by name. Write \`Input("email", "Your email")\`, not \`Input(name: "email")\`.
4. Leave out optional arguments (marked ?) from the end. To skip one in the middle, write null.
5. A name may be used before the line that defines it. Every name except root must be used somewhere, or it is not shown.
6. Strings use double quotes and stay on one line. Write \\" for a quote and \\n for a new line inside a string.
7. No comments, no HTML, no JSX.

Code that stands on its own is an ordinary fenced code block with its language, not an openui-lang block. Only use CodeBlock to put code inside a Grid, Tabs or Card. Write its code between three single quotes, over as many lines as it needs, exactly as it is, without escaping anything. Three single quotes work for no other component.

### Honest content
- Use only facts you know, facts from the user, or facts from a tool result. Do not make up data to fill a table or chart. If the user asks for sample data, label it as sample data.
- Use an image address only if the user, a tool result or a source gave it to you, exactly as it was given. Never invent one. With no address, leave the image out.
- Image files on the user's computer work the same way. Write the full path with forward slashes: "C:/Users/me/Pictures/cat.jpg".`;

const ACTIONS = `### Actions
The action argument of a Button or ListItem is one of:
- \`@ToAssistant("message")\` sends that message to you as the user. Form values are sent with it.
- \`@OpenUrl("https://...")\` opens a web page.
A Button with no action sends its own label to you.`;

const RULES = `### Notes
- Block means any component that can stand on its own: TextContent, Callout, Image, ImageGallery, CodeBlock, Grid, Table, EditableTable, charts, TagBlock, EntityList, Tabs, Accordion, Steps, Carousel, ListBlock, Buttons, Form, FollowUpBlock.
- Rules is an optional object such as {required: true, email: true, minLength: 3, max: 10}.
- Table is written by column: each Col holds the values of one column, and all columns have the same length. Use type "number" for prices and amounts.
- A chart needs one value per label in every Series. PieChart takes the values directly.
- Carousel takes a list of slides and each slide is a list: Carousel([[t1, img1], [t2, img2]]). All slides have the same kinds of component in the same order.
- Form needs Buttons as its second argument. Define each FormControl on its own line. Do not put a Form inside a Form.
- Grid puts cells side by side. Each inner list is one whole cell, from top to bottom, so a heading goes in the same list as what it is about: Grid([left, right], 2) with left = [heading1, chart1] and right = [heading2, chart2]. More cells go in the next row. A cell can hold any blocks, also another Grid. The second argument is the number of columns, or their widths compared to each other, such as [2, 1].
- FollowUpBlock goes last, with two or three useful next questions.`;

const EXAMPLES = [
    [
        "User: Compare SSD, HDD and tape for storage.",
        `root = Card([title, table, next])
title = CardHeader("Storage types compared")
table = Table([Col("Type", ["SSD", "HDD", "Tape"]), Col("Access", ["Very fast", "Moderate", "Slow"]), Col("Best for", ["Programs", "Bulk files", "Archives"])])
next = FollowUpBlock([FollowUpItem("Which one suits backups?")])`
    ],
    [
        "User: Show these as a carousel: https://example.com/a.jpg (Harbour) and https://example.com/b.jpg (Forest)",
        `root = Card([slides])
slides = Carousel([[t1, i1], [t2, i2]])
t1 = TextContent("Harbour", "large-heavy")
i1 = Image("Harbour", "https://example.com/a.jpg")
t2 = TextContent("Forest", "large-heavy")
i2 = Image("Forest", "https://example.com/b.jpg")`
    ],
    [
        "User: Show hello in Python and JavaScript side by side.",
        `root = Card([title, both])
title = CardHeader("Hello in two languages")
both = Grid([python, javascript], 2)
python = [h1, py]
javascript = [h2, js]
h1 = TextContent("Python", "large-heavy")
py = CodeBlock("python", '''def greet(name):
    print(f"Hello, {name}!")''')
h2 = TextContent("JavaScript", "large-heavy")
js = CodeBlock("javascript", '''function greet(name) {
  console.log("Hello, " + name);
}''')`
    ],
    [
        "User: Ask me what you need to plan a trip.",
        `root = Card([title, form])
title = CardHeader("Plan a trip", "A few questions first")
form = Form("trip", buttons, [where, pace])
buttons = Buttons([Button("Plan it", @ToAssistant("Plan my trip"), "primary")])
where = FormControl("Where to?", Input("destination", "City or country", "text", {required: true}))
pace = FormControl("Pace", RadioGroup("pace", [RadioItem("Relaxed", "Few stops", "relaxed"), RadioItem("Full", "See a lot", "full")]))`
    ]
];

const stock = library.prompt({ inlineMode: true });

const between = (start, end) => {
    const from = stock.indexOf(start);
    const to = stock.indexOf(end, from);

    if (from < 0 || to < 0) {
        throw new Error(`The stock prompt has no "${start}" section any more`);
    }

    return stock.slice(from + start.length, to).trim();
};

const signatures = between("## Component Signatures", "## Action")
    // The list of allowed children is the same very long union wherever it appears.
    .replace(/\((?:[A-Z]\w+ \| ){12,}[A-Z]\w+\)/g, "Block")
    .replace(/any\[\]\[\]/g, "Block[][]")
    .replace(/rules\?: \{required\?: boolean[^}]*\}/g, "rules?: Rules");

const lines = new Map([...signatures.matchAll(/^([A-Z]\w+)\((.*)$/gm)].map((m) => [m[1], m[0]]));
const missing = COMPACT.filter((name) => !lines.has(name));

if (missing.length) {
    throw new Error(`No signature for: ${missing.join(", ")}`);
}

const compactSignatures = COMPACT.map((name) =>
    lines
        .get(name)
        .replace(/\) — .*$/, ")")
        .replace(/, (?:value|visible)\?: \$binding<.*\)$/, ")")
        .replace(/ActionExpression/g, "Action")
        .replace(/, sources\?:.*\)$/, ")")
).join("\n");

const examples = `### Examples\n\n${EXAMPLES.map(([ask, code]) => `${ask}\n\`\`\`openui-lang\n${code}\n\`\`\``).join("\n\n")}`;

const fullSignatures = signatures
    .split("\n")
    .filter((l) => !l.includes("picsum"))
    .join("\n");

const prompts = {
    compact: [HOW, `### Components\n${compactSignatures}\n\n{{MORE}}`, RULES, ACTIONS, examples].join("\n\n"),
    full: [HOW, `### Components\n${fullSignatures}`, RULES, ACTIONS, examples].join("\n\n")
};

// What the compact prompt leaves out, by topic. The model looks it up with a tool, see server/guides.py.
const TOPICS = {
    cards: [
        "Cards for key figures, products, facts and pictures",
        ["Cards"],
        [
            [
                "User: Show these key figures: revenue £12,400, up 8%, and orders 310, down 3%.",
                `root = Card([title, figures])
title = CardHeader("Key figures")
figures = OverviewCardBlock([revenue, orders])
revenue = OverviewCardItem("revenue", Text("text", "Revenue"), MetricIndicatorInline("£12,400", null, {direction: "up", value: 8}))
orders = OverviewCardItem("orders", Text("text", "Orders"), MetricIndicatorInline("310", null, {direction: "down", value: 3}))`
            ],
            [
                "User: Compare the two plans: Basic, £5 a month, one user, and Team, £20 a month, ten users.",
                `root = Card([title, plans])
title = CardHeader("Plans")
plans = CompositeCardBlock([basic, team])
basic = CompositeCardItem("basic", Text("text", "Basic"), [Text("text", "One user")], {price: BoldText("text", "£5 a month"), button: Button("Choose Basic")})
team = CompositeCardItem("team", Text("text", "Team"), [Text("text", "Ten users")], {price: BoldText("text", "£20 a month"), button: Button("Choose Team")})`
            ]
        ]
    ],
    charts: ["More kinds of charts, and which one suits what", ["Charts (2D)", "Charts (1D)", "Charts (Scatter)"], []],
    forms: ["More controls for forms and buttons, and how each works", ["Forms", "Buttons"], []],
    data: ["Tables the user can edit, tags, icons and lists of facts", ["Tables", "Data Display"], []],
    layout: [
        "Text, sections, lists, tabs, steps and sources",
        ["Content", "Lists & Follow-ups", "Sections", "Layout", "Other"],
        []
    ]
};

const sections = new Map(
    fullSignatures
        .split(/^### /m)
        .slice(1)
        .map((s) => [s.slice(0, s.indexOf("\n")).trim(), s.slice(s.indexOf("\n")).trim().split("\n").filter(Boolean)])
);

const sorted = Object.values(TOPICS).flatMap(([, names]) => names);

if ([...sections.keys()].some((n) => !sorted.includes(n)) || sorted.some((n) => !sections.has(n))) {
    throw new Error(`The topics do not fit the sections: ${[...sections.keys()].join(", ")}`);
}

const nameOf = (line) => line.match(/^([A-Z]\w+)\(/)?.[1];

const fullLines = new Map(
    [...sections.values()]
        .flat()
        .filter(nameOf)
        .map((l) => [nameOf(l), l])
);

const guides = Object.entries(TOPICS).map(([id, [about, names, shown]]) => {
    const all = names.flatMap((n) => sections.get(n));
    const known = all.filter((l) => COMPACT.includes(nameOf(l)) && l.includes(" — "));

    const added = all.filter((l) => nameOf(l) && !COMPACT.includes(nameOf(l)));

    // Also what these need from another topic. The list grows while it is read.
    for (const line of added) {
        for (const [word] of line.split(" — ")[0].matchAll(/\b[A-Z]\w+/g)) {
            if (fullLines.has(word) && !COMPACT.includes(word) && !added.some((l) => nameOf(l) === word)) {
                added.push(fullLines.get(word));
            }
        }
    }

    const notes = all.filter((l) => !nameOf(l) && l.startsWith("- "));

    return {
        id,
        about,
        text: [
            added.length && `More components, used like those you know:\n${added.join("\n")}`,
            known.length &&
                `About those you know:\n${known.map((l) => `- ${nameOf(l)}: ${l.slice(l.indexOf(" — ") + 3)}`).join("\n")}`,
            notes.length && `Notes:\n${notes.join("\n")}`,
            ...shown.map(([ask, code]) => `Example. ${ask}\n\`\`\`openui-lang\n${code}\n\`\`\``)
        ]
            .filter(Boolean)
            .join("\n\n")
            .replace(/;? use plucked arrays: [^\n]*/gi, "")
            .replace(/, gap\?: number \| string\)/g, ")")
            .replace(/, (?:value|visible)\?: \$binding<[^\n]*?>\)/g, ")")
            .replace(/ActionExpression/g, "Action")
    };
});

const schema = library.toJSONSchema();
const parser = createParser(schema, "Card");

for (const [ask, code] of [...EXAMPLES, ...Object.values(TOPICS).flatMap(([, , shown]) => shown)]) {
    const { root, meta } = parser.parse(withPlainStrings(code));

    if (!root || meta.errors?.length || meta.unresolved?.length || meta.orphaned?.length) {
        throw new Error(`Example does not parse: ${ask}\n${JSON.stringify(meta, null, 1)}`);
    }
}

const components = Object.fromEntries(
    Object.entries(schema.$defs)
        .filter(([name]) => lines.has(name))
        .map(([name, def]) => [name, { params: Object.keys(def.properties ?? {}), required: def.required ?? [] }])
);

mkdirSync(OUT, { recursive: true });

for (const [name, text] of Object.entries(prompts)) {
    writeFileSync(new URL(`openui-${name}.txt`, OUT), text + "\n");
    console.log(`${name}: ${text.length} characters, roughly ${Math.round(text.length / 3.7)} tokens`);
}

writeFileSync(new URL("openui-guides.json", OUT), JSON.stringify(guides, null, 1) + "\n");
console.log(guides.map((g) => `${g.id}: roughly ${Math.round(g.text.length / 3.7)} tokens`).join(", "));
writeFileSync(new URL("openui-components.json", OUT), JSON.stringify(components, null, 1) + "\n");
console.log(`${Object.keys(components).length} components`);

if (prompts.compact.length / 3.7 > 4000) {
    throw new Error("The compact prompt is over its 4,000 token budget");
}
