import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

/** Puts the script and the styles into the page, so that it is one file that needs nothing else. */
const oneFile: Plugin = {
    name: "one-file",
    enforce: "post",
    generateBundle(_, bundle) {
        const page = bundle["copy.html"];

        if (page?.type !== "asset") {
            throw new Error("There is no copy.html");
        }

        let html = String(page.source).replace(
            /\s*<(?:script[^>]*\ssrc=|link[^>]*\shref=)"\/assets\/[^>]*>(?:<\/script>)?/g,
            ""
        );

        let styles = "";
        let script = "";

        for (const [name, file] of Object.entries(bundle)) {
            if (file.type === "chunk") {
                script += file.code.replace(/__VITE_PRELOAD__\w*/g, "void 0");
            } // There is nothing to load before a part of the same file.
            else if (name.endsWith(".css")) {
                styles += file.source;
            } else if (name !== "copy.html") {
                throw new Error(`${name} is not in the page`);
            }

            if (name !== "copy.html") {
                delete bundle[name];
            }
        }

        html = html.replace("</head>", () => `<style>${styles.replaceAll("</style", "<\\/style")}</style></head>`);

        page.source = html.replace(
            "</body>",
            () =>
                `<script type="module">${script.replaceAll("</script", "<\\/script").replaceAll("<!--", "\\x3C!--")}</script></body>`
        );
    }
};

/** The page of a chat that is exported as HTML or PDF. Built after the app, into the same folder. */
export default defineConfig({
    plugins: [react(), oneFile],
    build: {
        outDir: "dist",
        emptyOutDir: false,
        copyPublicDir: false,
        assetsInlineLimit: () => true,
        cssCodeSplit: false,
        modulePreload: false,
        chunkSizeWarningLimit: 9000,
        rolldownOptions: { input: "copy.html", output: { codeSplitting: false } }
    }
});
