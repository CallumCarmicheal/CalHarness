import { createContext } from "react";

/** The parts of the look that scripts need, because charts are not coloured by CSS, and what a button in a block can change. */
export const LookContext = createContext<{
    chartColours: string[];
    dark: boolean;
    wrapCode: boolean;
    setWrapCode: (on: boolean) => void;
}>({ chartColours: [], dark: false, wrapCode: true, setWrapCode: () => {} });

/** Starts a question about something in a visual reply. */
export const AskContext = createContext<(text: string) => void>(() => {});

/** Whether everything that folds starts open, for a page that is printed. */
export const OpenContext = createContext(false);
