import type { FactStatus, Source } from "./api";
import type { Words } from "./i18n";

/** The status in words as well as colour. */
export function Badge({ status, t }: { status: FactStatus; t: Words }) {
  return <span className={`badge ${status}`}>{t.status[status]}</span>;
}

// Only web links are clickable: anything else is shown as text.
const isWeb = (url: string | null): url is string => !!url && /^https?:\/\//i.test(url);

export function SourceLink({ source, t }: { source: Source; t: Words }) {
  return (
    <span className="source">
      {isWeb(source.url) ? (
        <a href={source.url} target="_blank" rel="noopener noreferrer">
          {source.title}
        </a>
      ) : (
        <span>
          {source.title} ({t.noSource})
        </span>
      )}
      <small>
        {" "}
        · {t.retrieved} {source.retrieved_at.slice(0, 10)}
      </small>
    </span>
  );
}

/** The sources behind one fact. `from` is the list of the result that stated it. */
export function Cited({ ids, from, t }: { ids: string[]; from: Source[]; t: Words }) {
  const found = ids.map((id) => from.find((source) => source.id === id)).filter((s) => !!s);
  if (found.length === 0) return ids.includes("user") ? <small>{t.you}</small> : null;
  return (
    <ul className="cited" aria-label={t.sources}>
      {found.map((source) => (
        <li key={source.id}>
          <SourceLink source={source} t={t} />
        </li>
      ))}
    </ul>
  );
}
