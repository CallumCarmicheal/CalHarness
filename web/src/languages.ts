import { common, createLowlight } from "lowlight";
import powershell from "highlight.js/lib/languages/powershell";
import dockerfile from "highlight.js/lib/languages/dockerfile";
import dos from "highlight.js/lib/languages/dos";
import nginx from "highlight.js/lib/languages/nginx";
import glsl from "highlight.js/lib/languages/glsl";
import latex from "highlight.js/lib/languages/latex";
import scala from "highlight.js/lib/languages/scala";
import haskell from "highlight.js/lib/languages/haskell";
import elixir from "highlight.js/lib/languages/elixir";
import dart from "highlight.js/lib/languages/dart";
import julia from "highlight.js/lib/languages/julia";
import clojure from "highlight.js/lib/languages/clojure";

/** The usual languages, plus a few that chats about computers need. Loaded on demand by highlight.ts. */
export const lowlight = createLowlight(common);
lowlight.register({ powershell, dockerfile, dos, nginx, glsl, latex, scala, haskell, elixir, dart, julia, clojure });
lowlight.registerAlias({ xml: ["vue", "svelte", "astro"], ini: ["env", "conf"], javascript: ["json5"] });
