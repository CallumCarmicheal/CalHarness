import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { Gate } from "./Users";
import "@openuidev/react-ui/components.css";
import "./styles.css";
import { applyAppearance, rememberedAppearance } from "./appearance";

applyAppearance(rememberedAppearance());

createRoot(document.getElementById("root")!).render(<StrictMode><Gate><App /></Gate></StrictMode>);
