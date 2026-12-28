// The code style of the page and of the plugins, for what Prettier (.prettierrc.json) does not decide.
// Run it with `python scripts/lint/run.py`, see docs/WORKING.md.
import js from "@eslint/js";
import stylistic from "@stylistic/eslint-plugin";
import reactHooks from "eslint-plugin-react-hooks";
import tseslint from "typescript-eslint";

const DECLARATIONS = ["const", "let", "var"];

/** Statements that stand by themselves, with a blank line before and after. */
const BLOCKS = [
    "block-like",
    "multiline-const",
    "multiline-let",
    "multiline-expression",
    "multiline-export",
    "function",
    "class",
    "interface",
    "type",
    "enum"
];

const blankLines = [
    { blankLine: "always", prev: DECLARATIONS, next: "*" },
    { blankLine: "always", prev: "*", next: BLOCKS },
    { blankLine: "always", prev: BLOCKS, next: "*" },
    { blankLine: "always", prev: ["case", "default"], next: "*" },
    // The last one that matches counts: short declarations and short types stay together.
    { blankLine: "any", prev: ["singleline-const", "singleline-let"], next: ["singleline-const", "singleline-let"] },
    {
        blankLine: "any",
        prev: ["singleline-type", "singleline-export"],
        next: ["singleline-type", "singleline-export"]
    },
    // Overloads of a function belong together.
    { blankLine: "any", prev: "function-overload", next: ["function", "function-overload"] }
];

export default tseslint.config(
    { ignores: ["**/node_modules/**", "**/dist/**", "test-output/**", "release/**", "data/**"] },
    {
        files: ["web/**/*.{ts,tsx,mjs}", "plugins/**/*.js", "scripts/lint/*.mjs"],
        extends: [js.configs.recommended, ...tseslint.configs.recommended],
        plugins: { "@stylistic": stylistic, "react-hooks": reactHooks },
        rules: {
            curly: ["error", "all"],
            "one-var": ["error", "never"],
            "prefer-const": "error",
            eqeqeq: ["error", "always", { null: "ignore" }],
            "@stylistic/padding-line-between-statements": ["error", ...blankLines],
            "@stylistic/lines-between-class-members": ["error", "always", { exceptAfterSingleLine: true }],
            "@stylistic/spaced-comment": ["error", "always", { block: { balanced: true } }],
            "@typescript-eslint/consistent-type-definitions": ["error", "interface"],
            "@typescript-eslint/explicit-member-accessibility": "error",
            "react-hooks/rules-of-hooks": "error",
            // TypeScript itself says so (noUnusedLocals), and knows more about it.
            "@typescript-eslint/no-unused-vars": "off",
            "no-undef": "off"
        }
    },
    {
        files: ["web/**/*.{ts,tsx}"],
        rules: {
            "@typescript-eslint/naming-convention": [
                "error",
                { selector: "typeLike", format: ["PascalCase"] },
                // A component is a function or a constant in PascalCase.
                { selector: "function", format: ["camelCase", "PascalCase"] },
                { selector: "variable", format: ["camelCase", "PascalCase"] },
                {
                    selector: "variable",
                    modifiers: ["const", "global"],
                    format: ["camelCase", "PascalCase", "UPPER_CASE"]
                },
                { selector: "variable", modifiers: ["destructured"], format: null }
            ]
        }
    }
);
