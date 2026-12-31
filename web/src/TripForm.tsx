import { type FormEvent, useRef, useState } from "react";
import type { Words } from "./i18n";
import { isMotorbike, motorbikeInput, MotorbikePrices, NO_MOTORBIKE } from "./Motorbike";
import { PHOTOS, type Scene } from "./photos";
import { DateField } from "./Pickers";
import { NO_TIMES, Times, timesInput } from "./Times";

export type TripInput = { text: string } | { requirements: unknown };

const EMPTY = {
  origin: "",
  destination: "",
  start_date: "",
  duration_days: "",
  guest_count: "",
  budget: "",
  stay_type: "",
  bedrooms: "",
  transport: "",
};
type Fields = typeof EMPTY;
type Name = keyof Fields;

const REQUIRED: Name[] = ["origin", "destination", "start_date", "duration_days", "guest_count"];
const LIMITS: Partial<Record<Name, [number, number]>> = {
  duration_days: [1, 30],
  guest_count: [1, 30],
  bedrooms: [1, 30],
  budget: [1, 10_000_000_000],
};

function problem(name: Name, value: string, t: Words) {
  if (!value.trim()) return REQUIRED.includes(name) ? t.required : null;
  const limits = LIMITS[name];
  if (!limits) return null;
  const number = Number(value);
  return Number.isInteger(number) && number >= limits[0] && number <= limits[1]
    ? null
    : t.outOfRange;
}

function requirements(f: Fields, bike: typeof NO_MOTORBIKE, times: typeof NO_TIMES) {
  const stay =
    f.stay_type || f.bedrooms
      ? {
          type: f.stay_type || null,
          minimum_bedrooms: f.bedrooms ? Number(f.bedrooms) : null,
        }
      : null;
  return {
    origin: f.origin.trim(),
    destination: f.destination.trim(),
    start_date: f.start_date,
    duration_days: Number(f.duration_days),
    guest_count: Number(f.guest_count),
    budget_per_person: f.budget ? { maximum: f.budget, currency: "VND" } : null,
    accommodation: stay,
    transport_preference: f.transport.trim() || null,
    ...timesInput(times),
    // Left out unless prices were entered.
    ...(isMotorbike(f.transport) && motorbikeInput(bike)
      ? { motorbike: motorbikeInput(bike) }
      : {}),
  };
}

export function TripForm({
  t,
  busy,
  onStart,
}: {
  t: Words;
  busy: boolean;
  onStart: (input: TripInput) => void;
}) {
  const [mode, setMode] = useState<"text" | "form">("text");
  const [text, setText] = useState("");
  const [fields, setFields] = useState(EMPTY);
  const [bike, setBike] = useState(NO_MOTORBIKE);
  const [times, setTimes] = useState(NO_TIMES);
  const [touched, setTouched] = useState<Partial<Record<Name, boolean>>>({});
  const search = useRef<HTMLInputElement>(null);

  function focusSearch() {
    search.current?.scrollIntoView?.({ block: "center" });
    search.current?.focus({ preventScroll: true });
  }

  /** Fills in the place only: nothing is sent, as each plan costs money. */
  function pick(name: string) {
    if (mode === "form") setFields((known) => ({ ...known, destination: name }));
    else setText(t.wantTo(name));
    focusSearch();
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mode === "text") {
      if (text.trim()) onStart({ text: text.trim() });
      else focusSearch();
      return;
    }
    const names = Object.keys(EMPTY) as Name[];
    const wrong = names.find((name) => problem(name, fields[name], t));
    if (wrong) {
      setTouched(Object.fromEntries(names.map((name) => [name, true])));
      (event.currentTarget.elements.namedItem(wrong) as HTMLElement | null)?.focus();
      return;
    }
    onStart({ requirements: requirements(fields, bike, times) });
  }

  function input(name: Name, label: string, props: Record<string, unknown> = {}) {
    const error = touched[name] ? problem(name, fields[name], t) : null;
    return (
      <div className="field">
        <label htmlFor={name} className={REQUIRED.includes(name) ? "required" : undefined}>
          {label}
        </label>
        {props.type === "date" ? (
          <DateField
            t={t}
            id={name}
            name={name}
            required={REQUIRED.includes(name)}
            value={fields[name]}
            onChange={(value) => setFields((known) => ({ ...known, [name]: value }))}
            // Not onBlur: clicking in the calendar would show "required" while choosing.
            onCalendarClose={() => setTouched((seen) => ({ ...seen, [name]: true }))}
            {...(error ? { ariaInvalid: "true", ariaDescribedBy: `${name}-error` } : {})}
          />
        ) : (
          <input
            id={name}
            name={name}
            value={fields[name]}
            aria-required={REQUIRED.includes(name)}
            aria-invalid={!!error}
            aria-describedby={error ? `${name}-error` : undefined}
            onChange={(event) => setFields({ ...fields, [name]: event.target.value })}
            onBlur={() => setTouched((seen) => ({ ...seen, [name]: true }))}
            {...props}
          />
        )}
        {error && (
          <p id={`${name}-error`} className="field-error">
            {error}
          </p>
        )}
      </div>
    );
  }

  const whole = { type: "number", inputMode: "numeric", min: 1, step: 1 };

  return (
    <>
      <section className="hero">
        <h1>{t.planTitle}</h1>
        <div className="switch" role="group" aria-label={t.planTitle}>
          {(["text", "form"] as const).map((value) => (
            <button
              key={value}
              type="button"
              aria-pressed={mode === value}
              onClick={() => setMode(value)}
            >
              {value === "text" ? t.describeTab : t.formTab}
            </button>
          ))}
        </div>

        <form onSubmit={submit} noValidate>
          {mode === "text" ? (
            <div className="search">
              <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
                <circle cx="11" cy="11" r="7" />
                <path d="M20 20l-4-4" />
              </svg>
              <label htmlFor="request" className="hidden">
                {t.describe}
              </label>
              <input
                ref={search}
                id="request"
                maxLength={2000}
                autoComplete="off"
                placeholder={t.example}
                value={text}
                onChange={(event) => setText(event.target.value)}
              />
              <button type="submit" className="go" disabled={busy}>
                {busy ? t.starting : t.start}
              </button>
            </div>
          ) : (
            <div className="card">
              <p className="note">
                <span className="required" aria-hidden="true" /> {t.requiredNote}
              </p>
              <div className="grid">
                {input("origin", t.origin, { maxLength: 200 })}
                {input("destination", t.destination, { maxLength: 200 })}
                {input("start_date", t.startDate, { type: "date" })}
                {input("duration_days", t.days, { ...whole, max: 30 })}
                {input("guest_count", t.guests, { ...whole, max: 30 })}
                {input("budget", t.budgetMax, whole)}
                <div className="field">
                  <label htmlFor="stay_type">{t.stayType}</label>
                  <select
                    id="stay_type"
                    name="stay_type"
                    value={fields.stay_type}
                    onChange={(event) => setFields({ ...fields, stay_type: event.target.value })}
                  >
                    <option value="">{t.any}</option>
                    {Object.entries(t.stayTypes).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                </div>
                {input("bedrooms", t.bedrooms, { ...whole, max: 30 })}
                {input("transport", t.transportWish, { maxLength: 200 })}
                <Times t={t} wish={fields.transport} value={times} onChange={setTimes} />
                {isMotorbike(fields.transport) && (
                  <MotorbikePrices t={t} value={bike} onChange={setBike} />
                )}
              </div>
              <div className="actions">
                <button type="submit" className="go" disabled={busy}>
                  {busy ? t.starting : t.start}
                </button>
              </div>
            </div>
          )}
        </form>
        <p className="note">{t.startCost}</p>
      </section>

      <section id="explore" className="wrap band">
        <h2>{t.placesTitle}</h2>
        <p>{t.placesText}</p>
        <div className="places">
          {t.places.map((place) => (
            <button key={place.scene} type="button" onClick={() => pick(place.name)}>
              <img src={PHOTOS[place.scene as Scene].src} alt="" />
              <span>
                <strong>{place.name}</strong>
                <small>{place.note}</small>
              </span>
            </button>
          ))}
        </div>
      </section>

      <section id="how" className="tinted">
        <div className="wrap band">
          <h2>{t.how}</h2>
          <p>{t.howText}</p>
          <ol className="how">
            {t.howSteps.map((step, index) => (
              <li key={step.title}>
                <span aria-hidden="true">{index + 1}</span>
                <h3>{step.title}</h3>
                <p>{step.text}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="wrap band">
        <div className="banner">
          <h2>{t.bannerTitle}</h2>
          <p>{t.bannerText}</p>
          <ul>
            {Object.entries(t.statusHelp).map(([status, line]) => (
              <li key={status}>
                <span className={`badge ${status}`}>{line}</span>
              </li>
            ))}
          </ul>
          <button type="button" className="go" onClick={focusSearch}>
            {t.bannerAction}
          </button>
        </div>
      </section>
    </>
  );
}
