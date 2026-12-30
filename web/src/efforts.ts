import type { Model } from "./types";

/** The usual names of the levels. A model can have others too. */
export const EFFORTS: Record<string, string> = {
    none: "Off",
    minimal: "Minimal",
    low: "Low",
    medium: "Medium",
    high: "High",
    xhigh: "Extra high",
    max: "Max"
};

export const effortName = (level: string): string => EFFORTS[level] ?? level[0].toUpperCase() + level.slice(1);

/** Which level counts, by the same rule as `chosen` in server/efforts.py. Empty: as the model does it by itself. */
export function effortOf(model: Model | undefined, wanted: string): string {
    const levels = model?.efforts ?? [];

    return levels.includes(wanted) ? wanted : levels.includes("high") ? "high" : "";
}
