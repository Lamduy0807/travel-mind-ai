// The server writes its messages in English. They are put into Vietnamese here, so that the language
// button also works on plans that are already finished. Text quoted from web pages is left alone.
import type { Language } from "./i18n";
import messages from "./messages.json";

const RULES = (messages as { en: string; vi: string; separator?: string }[]).map((rule) => ({
  ...rule,
  pattern: new RegExp(rule.en),
}));

function vietnamese(text: string): string {
  for (const { pattern, vi, separator } of RULES) {
    const found = pattern.exec(text);
    if (!found) continue;
    const parts = found.slice(1).map((part) =>
      separator ? part.split(separator).map(vietnamese).join(separator) : vietnamese(part),
    );
    return vi.replace(/\$(\d)/g, (_, index) => parts[Number(index) - 1] ?? "");
  }
  return text; // an unknown message is better shown in English than hidden
}

// The server writes "600,000 VND"; in Vietnamese a comma marks decimals, so it is "600.000 VND".
const dotted = (text: string) =>
  text.replace(/\d{1,3}(,\d{3})+(?= VND)/g, (amount) => amount.replaceAll(",", "."));

export const translate = (text: string, language: Language) =>
  language === "vi" ? dotted(vietnamese(text)) : text;
