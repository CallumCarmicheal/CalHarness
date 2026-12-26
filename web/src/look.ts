import { createContext } from "react";

/** The parts of the look that scripts need, because charts are not coloured by CSS. */
export const LookContext = createContext<{ chartColours: string[]; dark: boolean }>({ chartColours: [], dark: false });

/** Starts a question about something in a visual reply. */
export const AskContext = createContext<(text: string) => void>(() => {});
