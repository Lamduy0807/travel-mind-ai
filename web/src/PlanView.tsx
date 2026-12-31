import type { Activity, Budget, Fact, Photo, Requirements, Snapshot } from "./api";
import { Badge, Cited } from "./Evidence";
import { amount, clock, day, range } from "./format";
import type { Language, Words } from "./i18n";
import { isMotorbike } from "./Motorbike";
import { Picture } from "./Picture";
import { isTimetabled } from "./Times";
import { translate } from "./translate";

type Props = { plan: Snapshot; t: Words; language: Language };

export function PlanView({ plan, t, language, photos }: Props & { photos: Photo[] }) {
  const warnings = [
    ...new Set([...(plan.warnings ?? []), ...(plan.budget?.warnings ?? [])]),
  ];
  return (
    <>
      {plan.requirements && (
        <TripSummary trip={plan.requirements} t={t} language={language} />
      )}
      {warnings.length > 0 && (
        <section className="card warnings">
          <h2>{t.warnings}</h2>
          <ul>
            {warnings.map((warning) => (
              <li key={warning}>{translate(warning, language)}</li>
            ))}
          </ul>
        </section>
      )}
      <Itinerary plan={plan} t={t} language={language} photos={photos} />
      {plan.budget && <BudgetTable plan={plan} budget={plan.budget} t={t} language={language} />}
      <Options plan={plan} t={t} language={language} />
    </>
  );
}

function TripSummary({
  trip,
  t,
  language,
}: {
  trip: Requirements;
  t: Words;
  language: Language;
}) {
  const budget = trip.budget_per_person;
  const stay = [
    trip.accommodation?.type && t.stayTypes[trip.accommodation.type],
    trip.accommodation?.minimum_bedrooms &&
      `≥ ${t.bedroomCount(trip.accommodation.minimum_bedrooms)}`,
  ]
    .filter(Boolean)
    .join(", ");
  const rows: [string, string | number][] = [
    [t.route, `${trip.origin} → ${trip.destination}`],
    [t.leaving, day(trip.start_date, language)],
    [t.days, trip.duration_days],
    [t.guests, trip.guest_count],
    [t.budget, budget ? amount(budget.maximum, budget.currency, language) : t.none],
    [t.transport, trip.transport_preference ?? t.none],
    [t.stay, stay || t.none],
  ];
  if (trip.departure_time) {
    const flies = isTimetabled(trip.transport_preference ?? "");
    rows.push([flies ? t.arrivalTime : t.departureTime, clock(trip.departure_time)]);
  }
  if (trip.return_time) rows.push([t.returnTime, clock(trip.return_time)]);
  return (
    <section className="card trip">
      <h2>{t.trip}</h2>
      <dl>
        {rows.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

function Itinerary({ plan, t, language, photos }: Props & { photos: Photo[] }) {
  const data = plan.itinerary?.data;
  if (!data) return null;
  const activities = plan.activities?.data?.activities ?? [];
  const sources = plan.activities?.sources ?? [];

  return (
    <section className="card">
      <h2>{t.itinerary}</h2>
      <p className="note">{t.unchecked}</p>
      {data.violations.length > 0 && (
        <div role="alert" className="error">
          <strong>{t.broken}</strong>
          <ul>
            {data.violations.map((violation, index) => (
              <li key={index}>
                {day(violation.day, language)}, {violation.item}:{" "}
                {translate(violation.detail, language)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {data.days.map((one, index) => (
        <article key={one.date}>
          <h3>
            {t.day} {index + 1} · {day(one.date, language)}
          </h3>
          {one.items.length === 0 && <p className="note">{t.emptyDay}</p>}
          <ol className="timeline">
            {one.items.map((item) => {
              const activity =
                item.kind === "activity"
                  ? activities.find((known) => known.name === item.name)
                  : undefined;
              return (
                <li key={`${item.start}-${item.name}`} className={item.kind}>
                  <time>
                    {clock(item.start)} – {clock(item.end)}
                  </time>
                  <div>
                    <strong>
                      {item.kind === "activity" ? item.name : translate(item.name, language)}
                    </strong>
                    {item.travel_minutes !== null && (
                      <p className="note">{t.travel(item.travel_minutes)}</p>
                    )}
                    {item.notes.map((note) => (
                      <p key={note} className="note">
                        {translate(note, language)}
                      </p>
                    ))}
                    {activity && <Details activity={activity} from={sources} t={t} language={language} />}
                  </div>
                  {item.kind === "activity" && (
                    <Picture
                      name={item.name}
                      photo={photos.find((photo) => photo.name === item.name)}
                      t={t}
                    />
                  )}
                </li>
              );
            })}
          </ol>
        </article>
      ))}
      {data.unscheduled.length > 0 && (
        <>
          <h3>{t.notPlanned}</h3>
          <ul>
            {data.unscheduled.map((one) => (
              <li key={one.name}>
                {one.name}: {translate(one.reason, language)}
              </li>
            ))}
          </ul>
        </>
      )}
      {data.assumptions.length > 0 && (
        <>
          <h3>{t.assumptions}</h3>
          <ul className="note">
            {data.assumptions.map((one) => (
              <li key={one}>{translate(one, language)}</li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

/** Location, opening hours and entrance fee of one activity, each with its status. */
function Details({
  activity,
  from,
  t,
  language,
}: {
  activity: Activity;
  from: NonNullable<Snapshot["activities"]>["sources"];
  t: Words;
  language: Language;
}) {
  const fee = range(activity.fee_low, activity.fee_high, language);
  const rows = [
    {
      name: t.attributes.location,
      value: activity.location?.address ?? null,
      ids: activity.location ? [activity.location.source.id] : activity.source_ids,
    },
    {
      name: t.open,
      value: activity.opening_hours,
      ids: activity.hours_source_id ? [activity.hours_source_id] : activity.source_ids,
    },
    {
      name: t.entrance,
      value: fee,
      ids: activity.fee_source_id ? [activity.fee_source_id] : activity.source_ids,
    },
  ];
  return (
    <ul className="facts">
      {rows.map((row) => (
        <li key={row.name}>
          <span className="label">{row.name}:</span> {row.value}{" "}
          <Badge status={row.value === null ? "missing" : "estimated"} t={t} />
          <Cited ids={row.ids} from={from} t={t} />
        </li>
      ))}
    </ul>
  );
}

function BudgetTable({ plan, budget, t, language }: Props & { budget: Budget }) {
  // Source ids repeat between agents, so a line's category says whose list to look in.
  const sourcesFor: Record<string, NonNullable<Snapshot["activities"]>["sources"]> = {
    transport: plan.transport?.sources ?? [],
    accommodation: plan.accommodation?.sources ?? [],
    activities: plan.activities?.sources ?? [],
  };
  const money = (value: string) => amount(value, budget.currency, language);
  const incomplete = budget.missing.length > 0;

  return (
    <section className="card">
      <h2>{t.money}</h2>
      <p className={`verdict ${budget.verdict}`}>{t.verdicts[budget.verdict]}</p>
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <th scope="col">{t.item}</th>
              <th scope="col" className="number">
                {t.groupTotal}
              </th>
              <th scope="col">{t.status_}</th>
            </tr>
          </thead>
          <tbody>
            {budget.lines.map((line, index) => (
              <tr key={index}>
                <th scope="row">
                  {t.categories[line.item.category] ?? line.item.category}
                  <small>{translate(line.item.label, language)}</small>
                  <Cited
                    ids={line.item.source_ids}
                    from={sourcesFor[line.item.category] ?? []}
                    t={t}
                  />
                </th>
                <td className="number">{line.group_total ? money(line.group_total) : "—"}</td>
                <td>
                  <Badge status={line.group_total ? line.item.status : "missing"} t={t} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <dl>
        <div>
          <dt>{t.knownTotal}</dt>
          <dd>
            {incomplete && `${t.atLeast} `}
            {money(budget.known_total)}
          </dd>
        </div>
        <div>
          <dt>{t.perPerson}</dt>
          <dd>
            {incomplete && `${t.atLeast} `}
            {money(budget.known_per_person)}
          </dd>
        </div>
        {budget.over_by_per_person && (
          <div>
            <dt>{t.overBy}</dt>
            <dd>{money(budget.over_by_per_person)}</dd>
          </div>
        )}
        {incomplete && (
          <div>
            <dt>{t.missingCosts}</dt>
            <dd>{budget.missing.map((name) => t.categories[name] ?? translate(name, language)).join(", ")}</dd>
          </div>
        )}
      </dl>
    </section>
  );
}

function Options({ plan, t, language }: Props) {
  const { transport, accommodation, activities, research } = plan;
  if (!transport && !accommodation && !activities && !research) return null;
  const all = [...(activities?.data?.activities ?? []), ...(activities?.data?.unlocated ?? [])];
  const show = (value: Fact["value"]) =>
    value === null || typeof value === "string" ? value : amount(value.amount, value.currency, language);

  return (
    <section className="card">
      <h2>{t.options}</h2>

      {transport && (
        <details open>
          <summary>{t.transport}</summary>
          {!transport.data?.options.length && (
            <p className="note">
              {isMotorbike(plan.requirements?.transport_preference ?? "") ? t.bikeNoFare : t.nothing}
            </p>
          )}
          <ul className="facts">
            {transport.data?.options.map((option, index) => (
              <li key={index}>
                <strong>{t.modes[option.mode] ?? option.mode}</strong>
                {option.operator && ` · ${option.operator}`}:{" "}
                {range(option.price_low, option.price_high, language)}{" "}
                <span className="label">{t.oneWay}</span> <Badge status={option.status} t={t} />
                <Cited ids={option.source_ids} from={transport.sources} t={t} />
              </li>
            ))}
          </ul>
        </details>
      )}

      {accommodation && (
        <details open>
          <summary>{t.stay}</summary>
          {!accommodation.data?.stays.length && <p className="note">{t.nothing}</p>}
          <ul className="facts">
            {accommodation.data?.stays.map((stay, index) => (
              <li key={index}>
                <strong>{stay.name}</strong> ({t.fits[stay.fit]}
                {stay.reason && `: ${translate(stay.reason, language)}`})
                {stay.bedrooms !== null && ` · ${t.bedroomCount(stay.bedrooms)}`}:{" "}
                {range(stay.price_low, stay.price_high, language)}{" "}
                <span className="label">{t.perNight}</span> <Badge status={stay.status} t={t} />
                <Cited ids={stay.source_ids} from={accommodation.sources} t={t} />
              </li>
            ))}
          </ul>
        </details>
      )}

      {activities && (
        <details>
          <summary>{t.activities}</summary>
          {!all.length && <p className="note">{t.nothing}</p>}
          {all.map((activity) => (
            <article key={activity.name}>
              <h3>{activity.name}</h3>
              <Details activity={activity} from={activities.sources} t={t} language={language} />
            </article>
          ))}
        </details>
      )}

      {research && (
        <details>
          <summary>{t.research}</summary>
          {!research.facts.length && <p className="note">{t.nothing}</p>}
          <ul className="facts">
            {research.facts.map((fact, index) => (
              <li key={index}>
                <strong>{fact.subject}</strong> · {t.attributes[fact.attribute] ?? fact.attribute}:{" "}
                {show(fact.value)} <Badge status={fact.status} t={t} />
                <Cited ids={fact.source_ids} from={research.sources} t={t} />
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
