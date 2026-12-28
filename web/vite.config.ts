import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv } from "vite";

// The same .env file as the Python server reads.
const server = `http://127.0.0.1:${loadEnv("", "..", "CALHARNESS_").CALHARNESS_PORT || 8765}`;

export default defineConfig({
    plugins: [react()],
    build: {
        outDir: "dist",
        emptyOutDir: true,
        chunkSizeWarningLimit: 4000,
        // OpenUI loads its icons one by one, which would put over a thousand files in dist/.
        rolldownOptions: { output: { codeSplitting: { groups: [{ name: "icons", test: /lucide-react/ }] } } }
    },
    server: {
        host: "127.0.0.1",
        // The Python server only accepts its own origin.
        proxy: { "/api": { target: server, changeOrigin: true, headers: { origin: server } } }
    }
});
