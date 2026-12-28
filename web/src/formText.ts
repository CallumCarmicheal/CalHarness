interface Node {
    typeName?: string;
    props?: Record<string, unknown>;
}

interface Labels {
    fields: Map<string, string>;
    options: Map<string, Map<string, string>>;
}

const isNode = (v: unknown): v is Node => typeof v === "object" && v !== null && "typeName" in v;

/** Collects what the form calls its fields and options, so a message shows those and not internal names. */
export function formLabels(root: unknown): Labels {
    const labels: Labels = { fields: new Map(), options: new Map() };

    const visit = (value: unknown) => {
        if (Array.isArray(value)) {
            return value.forEach(visit);
        }

        if (!isNode(value)) {
            return;
        }

        const props = value.props ?? {};
        const input = props.input;

        if (value.typeName === "FormControl" && isNode(input) && typeof input.props?.name === "string") {
            labels.fields.set(input.props.name, String(props.label ?? input.props.name));
        }

        if (typeof props.name === "string" && Array.isArray(props.items)) {
            const options = new Map<string, string>();

            for (const item of props.items) {
                const id = isNode(item) && (item.props?.value ?? item.props?.name);

                if (isNode(item) && typeof id === "string" && item.props?.label) {
                    options.set(id, String(item.props.label));
                }
            }

            labels.options.set(props.name, options);
        }

        Object.values(props).forEach(visit);
    };

    visit(root);
    return labels;
}

function readable(value: unknown, options?: Map<string, string>): string {
    const name = (id: unknown) => options?.get(String(id)) ?? String(id);

    if (value === null || value === undefined || value === "") {
        return "";
    }

    if (typeof value === "boolean") {
        return value ? "Yes" : "No";
    }

    if (value instanceof Date) {
        return value.toLocaleDateString(undefined, { dateStyle: "long" });
    }

    if (typeof value === "string" && /^\d{4}-\d\d-\d\dT[\d:.]+Z$/.test(value)) {
        return readable(new Date(value));
    }

    if (Array.isArray(value)) {
        return value
            .map((v) => readable(v, options))
            .filter(Boolean)
            .join(", ");
    }

    if (typeof value === "object") {
        const entries = Object.entries(value);

        if (entries.every(([, v]) => typeof v === "boolean")) {
            return entries
                .filter(([, v]) => v)
                .map(([k]) => name(k))
                .join(", ");
        }

        if ("from" in value) {
            return entries
                .map(([, v]) => readable(v))
                .filter(Boolean)
                .join(" to ");
        }

        return JSON.stringify(value);
    }

    return name(value);
}

/** Form values as a readable list, for the user and for the model. */
export function describeForm(fields: unknown, labels: Labels): string {
    if (typeof fields !== "object" || fields === null) {
        return "";
    }

    return Object.entries(fields)
        .map(([name, wrapped]) => {
            const value =
                typeof wrapped === "object" && wrapped !== null && "value" in wrapped ? wrapped.value : wrapped;

            const text = readable(value, labels.options.get(name));
            const label = labels.fields.get(name) ?? name;

            return text && `- ${label}${/[?:]$/.test(label) ? "" : ":"} ${text}`;
        })
        .filter(Boolean)
        .join("\n");
}
