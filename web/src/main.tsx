import { watchRestarts } from "./restarts";
import { installTips } from "./tips";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { lazy, Suspense } from "react";
import { keyAway } from "./entry";
import { Gate } from "./Users";
import "@openuidev/react-ui/components.css";
import "./styles.css";
import { applyAppearance, rememberedAppearance } from "./appearance";

applyAppearance(rememberedAppearance());

const SharedLink = lazy(() => import("./SharedPage").then((m) => ({ default: m.SharedLink })));
const LivePage = lazy(() => import("./LivePage").then((m) => ({ default: m.LivePage })));
const view = location.pathname.match(/^\/view\/([0-9a-f]{32})\/([0-9a-f]{32})\/(\d+\.\d+)$/);
const shared = location.pathname.match(/^\/s\/([\w-]+)\/?$/)?.[1];

installTips();

if (!shared) {
    watchRestarts();
}

if (!shared || !keyAway(shared)) {
    createRoot(document.getElementById("root")!).render(
        <StrictMode>
            {view ? (
                <Gate>
                    <Suspense>
                        <LivePage chat={view[1]} message={view[2]} block={view[3]} />
                    </Suspense>
                </Gate>
            ) : shared ? (
                <Suspense>
                    <SharedLink token={shared} />
                </Suspense>
            ) : (
                <Gate>
                    <App />
                </Gate>
            )}
        </StrictMode>
    );
}
