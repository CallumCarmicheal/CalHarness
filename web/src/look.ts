import { createContext } from "react";

/** The parts of the look that scripts need, because charts are not coloured by CSS. */
export const LookContext = createContext<{ chartColours: string[]; dark: boolean }>({ chartColours: [], dark: false });
