// The picture of one place: a credited photo from Wikimedia Commons, or else our own drawing of
// its kind. A drawing is labelled as one, so it is never taken for the place itself.
import { type ReactNode, useState } from "react";
import type { Photo } from "./api";
import type { Words } from "./i18n";

export type Kind = "lighthouse" | "temple" | "museum" | "water" | "mountain" | "park" | "place";

// Read in this order: "Hải đăng núi Nhỏ" is a lighthouse before it is a mountain.
const WORDS: [Kind, string][] = [
  ["lighthouse", "hải đăng|lighthouse"],
  ["temple", "chùa|đền|miếu|thánh|nhà thờ|tượng|thiền viện|pagoda|temple|church|cathedral|statue"],
  ["museum", "bảo tàng|dinh|di tích|lăng|museum|palace|mansion"],
  ["water", "bãi|biển|hồ|suối|thác|sông|đảo|beach|lake|waterfall|island|river"],
  ["mountain", "núi|đồi|đèo|đỉnh|mountain|hill|peak|pass"],
  ["park", "công viên|khu du lịch|vườn|làng|park|garden|resort|village|farm"],
];

export function kindOf(name: string): Kind {
  const text = name.normalize("NFC").toLowerCase();
  const found = WORDS.find(([, words]) =>
    new RegExp(`(?<![\\p{L}])(${words})(?![\\p{L}])`, "u").test(text),
  );
  return found ? found[0] : "place";
}

const DRAWINGS: Record<Kind, ReactNode> = {
  lighthouse: (
    <>
      <path d="M0 56q24-8 48 0t48 0v16H0z" fill="#17708a" />
      <path d="M42 62l3-38h8l3 38z" fill="#fff" />
      <path d="M44 38h10M43.500 50h11" stroke="#5b2d91" strokeWidth="5" />
      <path d="M43 24h12l-6-9z" fill="#35195c" />
      <path d="M43 21L16 12M55 21l27-9" stroke="#ffe9a8" strokeWidth="3" />
    </>
  ),
  temple: (
    <>
      <path d="M14 34q34-6 34-20q0 14 34 20zM22 48q26-5 26-14q0 9 26 14z" fill="#5b2d91" />
      <path d="M30 48h36v18H30z" fill="#fff" />
      <path d="M44 66V55h8v11M10 66h76" stroke="#35195c" strokeWidth="3" fill="none" />
    </>
  ),
  museum: (
    <>
      <path d="M16 30l32-18 32 18z" fill="#5b2d91" />
      <path d="M22 34v26M35 34v26M48 34v26M61 34v26M74 34v26" stroke="#fff" strokeWidth="6" />
      <path d="M12 62h72v6H12z" fill="#35195c" />
    </>
  ),
  water: (
    <>
      <path d="M0 44h96v28H0z" fill="#2a93a8" />
      <path d="M8 52q8-5 16 0t16 0M50 62q8-5 16 0t16 0" stroke="#fff" strokeWidth="3" fill="none" />
      <path d="M0 62q30-12 60 10H0z" fill="#f4d9a6" />
    </>
  ),
  mountain: (
    <>
      <path d="M0 72l34-46 22 28 12-14 28 32z" fill="#4d7a6b" />
      <path d="M26 37l8-11 8 10-8-3z" fill="#fff" />
    </>
  ),
  park: (
    <>
      <path d="M0 58q48-14 96 0v14H0z" fill="#4d7a6b" />
      <path d="M26 24l12 30H14zM68 16l15 38H53z" fill="#25473f" />
      <path d="M26 54v8M68 54v8" stroke="#6b4a2b" strokeWidth="4" />
    </>
  ),
  place: (
    <>
      <path d="M0 60q48-18 96 0v12H0z" fill="#c9b8e6" />
      <path d="M48 14c-9 0-16 7-16 15c0 11 16 27 16 27s16-16 16-27c0-8-7-15-16-15z" fill="#5b2d91" />
      <circle cx="48" cy="29" r="6" fill="#fff" />
    </>
  ),
};

export function Picture({ name, photo, t }: { name: string; photo?: Photo; t: Words }) {
  const [broken, setBroken] = useState(false);
  if (photo && !broken) {
    return (
      <figure className="picture">
        <img src={photo.url} alt={name} loading="lazy" onError={() => setBroken(true)} />
        <figcaption>
          <a href={photo.page_url} target="_blank" rel="noopener noreferrer">
            {t.photoBy(photo.author, photo.license)}
          </a>
        </figcaption>
      </figure>
    );
  }
  return (
    <figure className="picture">
      <svg viewBox="0 0 96 72" aria-hidden="true">
        <rect width="96" height="72" fill="#ede4f9" />
        <circle cx="78" cy="16" r="8" fill="#f2b134" />
        {DRAWINGS[kindOf(name)]}
      </svg>
      <figcaption>{t.drawing}</figcaption>
    </figure>
  );
}
