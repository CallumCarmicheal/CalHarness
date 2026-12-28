import type { Energy } from "./types";

const BY_REGION: Record<string, string> = {
    GB: "GBP",
    US: "USD",
    CA: "CAD",
    AU: "AUD",
    NZ: "NZD",
    CH: "CHF",
    LI: "CHF",
    SE: "SEK",
    NO: "NOK",
    DK: "DKK",
    PL: "PLN",
    CZ: "CZK",
    HU: "HUF",
    JP: "JPY",
    CN: "CNY",
    KR: "KRW",
    IN: "INR",
    BR: "BRL",
    MX: "MXN",
    ZA: "ZAR"
};

const EURO = "AT BE BG CY DE EE ES FI FR GR HR IE IT LT LU LV MT NL PT SI SK".split(" ");

let ofSystem = "";

/** Told by the server, from the region set in the system. A browser often says no more than "English". */
export const setSystemCurrency = (code: string) => {
    ofSystem = code;
};

/** The currency of the system's region, else of the browser's. */
export function ownCurrency(locale?: string): string {
    if (!locale && ofSystem) {
        return ofSystem;
    }

    locale ??= navigator.language;
    const region = new Intl.Locale(locale).maximize().region ?? "";

    return BY_REGION[region] ?? (EURO.includes(region) ? "EUR" : "USD");
}

/** One reply costs a fraction of a cent, so small amounts get more digits. */
export function money(amount: number, currency: string, locale?: string): string {
    const digits = amount === 0 || amount >= 1 ? 2 : amount >= 0.1 ? 3 : amount >= 0.001 ? 4 : 5;

    return amount.toLocaleString(locale, {
        style: "currency",
        currency,
        minimumFractionDigits: Math.min(digits, 2),
        maximumFractionDigits: digits
    });
}

export const kwh = (wh: number) =>
    wh < 1000
        ? `${wh.toLocaleString(undefined, { maximumFractionDigits: wh < 10 ? 2 : 0 })} Wh`
        : `${(wh / 1000).toLocaleString(undefined, { maximumFractionDigits: 2 })} kWh`;

export const dayOf = (at: Date) =>
    `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, "0")}-${String(at.getDate()).padStart(2, "0")}`;

/** All that was used on the last so many days, today included. */
export function usedIn(energy: Energy, days: number, now = new Date()) {
    const first = dayOf(new Date(now.getFullYear(), now.getMonth(), now.getDate() - days + 1));
    const sums = { wh: 0, requests: 0, tokens: 0 };

    for (const [day, used] of Object.entries(energy)) {
        if (days !== Infinity && day < first) {
            continue;
        }

        sums.wh += used.wh;
        sums.requests += used.requests;
        sums.tokens += used.tokens;
    }

    return sums;
}
