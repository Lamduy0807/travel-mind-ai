import { type FormEvent, useState } from "react";
import { type Fact, type Run, type Source, type Trip, createTrip, getSources, researchTrip } from "./api";
import { type Language, TEXT } from "./i18n";

type Words = (typeof TEXT)["vi"];

export function App() {
  const [language, setLanguage] = useState<Language>("vi");
  const [text, setText] = useState("");
  const [question, setQuestion] = useState<string | null>(null);
  const [previous, setPrevious] = useState<unknown>(null);
  const [trip, setTrip] = useState<Trip | null>(null);
  const [research, setResearch] = useState<{ run: Run; sources: Source[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const t = TEXT[language];

  async function attempt(work: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (problem) {
      setError(problem instanceof Error ? problem.message : String(problem));
    } finally {
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!text.trim()) return;
    void attempt(async () => {
      const reply = await createTrip(text, previous, language);
      setQuestion(reply.question);
      setPrevious(reply.previous);
      setTrip(reply.trip);
      setText("");
    });
  }

  function runResearch(tripId: string) {
    void attempt(async () => {
      const run = await researchTrip(tripId);
      const all = await getSources(tripId);
      setResearch({ run, sources: all.filter((source) => source.agent_run_id === run.id) });
    });
  }

  function restart() {
    setText("");
    setQuestion(null);
    setPrevious(null);
    setTrip(null);
    setResearch(null);
    setError(null);
  }

  return (
    <>
      <header>
        <div>
          <h1>TravelMind AI</h1>
          <p>{t.tagline}</p>
        </div>
        <button
          type="button"
          className="quiet"
          onClick={() => setLanguage(language === "vi" ? "en" : "vi")}
        >
          {language === "vi" ? "English" : "Tiếng Việt"}
        </button>
      </header>

      <main>
        {!trip && (
          <form className="card" onSubmit={submit}>
            {question && <p className="question">{question}</p>}
            <label htmlFor="request">{question ? t.answer : t.describe}</label>
            <textarea
              id="request"
              rows={question ? 2 : 4}
              maxLength={2000}
              placeholder={question ? "" : t.example}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
            <div className="actions">
              <button type="submit" disabled={busy || !text.trim()}>
                {t.send}
              </button>
              {question && (
                <button type="button" className="quiet" onClick={restart}>
                  {t.restart}
                </button>
              )}
            </div>
          </form>
        )}

        {trip && (
          <section className="card">
            <h2>{t.trip}</h2>
            <TripSummary trip={trip} t={t} />
            <div className="actions">
              <button type="button" disabled={busy} onClick={() => runResearch(trip.id)}>
                {t.research}
              </button>
              <button type="button" className="quiet" disabled={busy} onClick={restart}>
                {t.restart}
              </button>
              <small>{t.researchCost}</small>
            </div>
          </section>
        )}

        {busy && <p role="status">{t.working}</p>}
        {error && (
          <p role="alert" className="error">
            {t.failed}: {error}
          </p>
        )}
        {research && <Results {...research} t={t} />}
      </main>
    </>
  );
}

function TripSummary({ trip, t }: { trip: Trip; t: Words }) {
  const r = trip.requirements;
  const budget = r.budget_per_person;
  const money = (amount: string) => Number(amount).toLocaleString("vi-VN");
  const stay = [
    r.accommodation?.type?.replace("_", " "),
    r.accommodation?.minimum_bedrooms && `≥ ${r.accommodation.minimum_bedrooms} ${t.bedrooms}`,
  ]
    .filter(Boolean)
    .join(", ");
  const rows: [string, string | number][] = [
    [t.route, `${r.origin} → ${r.destination}`],
    [t.start, r.start_date],
    [t.days, r.duration_days],
    [t.guests, r.guest_count],
    [
      t.budget,
      budget
        ? `${budget.minimum ? `${money(budget.minimum)} – ` : ""}${money(budget.maximum)} ${budget.currency}`
        : t.none,
    ],
    [t.transport, r.transport_preference ?? t.none],
    [t.stay, stay || t.none],
  ];
  return (
    <dl>
      {rows.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function Results({ run, sources, t }: { run: Run; sources: Source[]; t: Words }) {
  const bySubject = new Map<string, Fact[]>();
  for (const fact of run.facts) {
    bySubject.set(fact.subject, [...(bySubject.get(fact.subject) ?? []), fact]);
  }
  const number = new Map(sources.map((source, index) => [source.key, index + 1]));
  const show = (value: Fact["value"]) =>
    value === null
      ? t.status.missing
      : typeof value === "string"
        ? value
        : `${value.amount} ${value.currency}`;

  return (
    <section className="card">
      <h2>{t.results}</h2>
      {run.facts.length === 0 ? <p>{t.noFacts}</p> : <p className="note">{t.unchecked}</p>}
      {[...bySubject].map(([subject, facts]) => (
        <article key={subject}>
          <h3>{subject}</h3>
          <ul>
            {facts.map((fact, index) => (
              <li key={index}>
                {show(fact.value)} <span className={`badge ${fact.status}`}>{t.status[fact.status]}</span>
                {fact.source_ids.map((key) => (
                  <a key={key} className="ref" href={`#source-${key}`}>
                    [{number.get(key) ?? "?"}]
                  </a>
                ))}
              </li>
            ))}
          </ul>
        </article>
      ))}

      {sources.length > 0 && (
        <>
          <h2>{t.sources}</h2>
          <ol>
            {sources.map((source) => (
              <li key={source.id} id={`source-${source.key}`}>
                {/* Only web links are clickable: anything else is shown as text. */}
                {source.url && /^https?:\/\//i.test(source.url) ? (
                  <a href={source.url} target="_blank" rel="noopener noreferrer">
                    {source.title}
                  </a>
                ) : (
                  source.title
                )}
                <small>
                  {" "}
                  · {t.retrieved} {source.retrieved_at.slice(0, 10)}
                </small>
              </li>
            ))}
          </ol>
        </>
      )}

      {run.warnings.length > 0 && (
        <>
          <h2>{t.warnings}</h2>
          <ul>
            {run.warnings.map((warning) => (
              <li key={warning}>{warning}</li>
            ))}
          </ul>
        </>
      )}
      <p>
        <small>
          {t.cost}: {run.cost_usd === null ? "?" : `US$${Number(run.cost_usd).toFixed(4)}`}
        </small>
      </p>
    </section>
  );
}
