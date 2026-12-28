// Rules of our own for Oxlint, for what it has nothing for. They get the same tree of the code as a rule for ESLint.

/** Types are in PascalCase: `type MessageRole`, not `type messageRole`. */
const typeNames = {
    meta: { type: "suggestion" },
    create(context) {
        function check(node) {
            if (node.id && !/^[A-Z][A-Za-z0-9]*$/.test(node.id.name)) {
                context.report({ node: node.id, message: `The name of a type is in PascalCase: ${node.id.name}` });
            }
        }

        return {
            ClassDeclaration: check,
            TSEnumDeclaration: check,
            TSInterfaceDeclaration: check,
            TSTypeAliasDeclaration: check
        };
    }
};

export default { meta: { name: "house" }, rules: { "type-names": typeNames } };
