import type { Money } from "./api";
import type { Language } from "./i18n";

const LOCALE = { vi: "vi-VN", en: "en-GB" };

export function amount(value: string, currency: string, language: Language) {
  return `${Number(value).toLocaleString(LOCALE[language])} ${currency}`;
}

/** A price or a price range; null when there is none, so it is never shown as zero. */
export function range(low: Money | null, high: Money | null, language: Language) {
  if (!low || !high) return null;
  const top = amount(high.amount, high.currency, language);
  if (low.amount === high.amount) return top;
  return `${Number(low.amount).toLocaleString(LOCALE[language])} – ${top}`;
}

/** Trip dates are the destination's local dates, so they must not shift with the browser. */
export function day(value: string, language: Language) {
  return new Date(`${value}T00:00:00Z`).toLocaleDateString(LOCALE[language], {
    weekday: "short",
    day: "numeric",
    month: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
}

export const clock = (value: string) => value.slice(0, 5);
