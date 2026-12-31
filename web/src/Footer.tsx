import type { Words } from "./i18n";
import { Logo } from "./Logo";

const LINKS = [
  ["OpenStreetMap", "https://www.openstreetmap.org/copyright"],
  ["Nominatim", "https://nominatim.org/"],
  ["OSRM", "https://project-osrm.org/"],
] as const;

export function Footer({ t, onLanguage }: { t: Words; onLanguage: () => void }) {
  return (
    <footer>
      <div className="wrap columns">
        <section>
          <h2>{t.about}</h2>
          <p>{t.aboutText}</p>
        </section>
        <section>
          <h2>{t.how}</h2>
          <ul>
            {t.howSteps.map((step) => (
              <li key={step.title}>{step.title}</li>
            ))}
          </ul>
        </section>
        <section>
          <h2>{t.facts}</h2>
          <ul>
            {Object.values(t.statusHelp).map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </section>
        <section>
          <h2>{t.data}</h2>
          <ul>
            {LINKS.map(([name, url]) => (
              <li key={name}>
                <a href={url} target="_blank" rel="noopener noreferrer">
                  {name}
                </a>
              </li>
            ))}
            <li>{t.webSearch}</li>
          </ul>
        </section>
      </div>
      <div className="wrap legal">
        <Logo />
        <p>
          © 2026 TravelMind AI. {t.disclaimer}
          <br />
          {t.credit}
        </p>
        <button type="button" className="outline" onClick={onLanguage}>
          {t.otherLanguage}
        </button>
      </div>
    </footer>
  );
}
