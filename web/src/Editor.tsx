import { type FormEvent, useState } from "react";
import type { Decision, PlannedVisit, Snapshot } from "./api";
import { day as dayName } from "./format";
import type { Language, Words } from "./i18n";

// As in orchestration/replan.py; the API enforces them.
const MAX_EDITS = 30;
const MAX_VISITS_PER_DAY = 12;
const NEW_MINUTES = 60;

const minutes = (clock: string) => {
  const [hours, rest] = clock.split(":").map(Number);
  return hours! * 60 + rest!;
};

/** Arrange the days by hand. Times are worked out by the server after saving. */
export function Editor({
  plan,
  t,
  language,
  busy,
  onDecide,
}: {
  plan: Snapshot;
  t: Words;
  language: Language;
  busy: boolean;
  onDecide: (decision: Decision) => void;
}) {
  const planned = plan.itinerary?.data?.days ?? [];
  const [days, setDays] = useState<PlannedVisit[][]>(() =>
    planned.map((one) =>
      one.items
        .filter((item) => item.kind === "activity")
        .map((item) => ({ name: item.name, minutes: minutes(item.end) - minutes(item.start) })),
    ),
  );
  const [typed, setTyped] = useState<string[]>([]);
  const [changed, setChanged] = useState(false);
  const left = MAX_EDITS - (plan.edits ?? 0);
  const used = new Set(days.flat().map((visit) => visit.name));
  const spare = (plan.activities?.data?.activities ?? [])
    .map((activity) => activity.name)
    .filter((name) => !used.has(name));

  function update(next: PlannedVisit[][]) {
    setDays(next);
    setChanged(true);
  }
  const replace = (index: number, visits: PlannedVisit[]) =>
    update(days.map((one, at) => (at === index ? visits : one)));

  function move(index: number, position: number, to: number) {
    const visits = [...days[index]!];
    const [visit] = visits.splice(position, 1);
    visits.splice(to, 0, visit!);
    replace(index, visits);
  }

  function send(index: number, position: number, target: number) {
    const visit = days[index]![position]!;
    update(
      days.map((one, at) => {
        if (at === index) return one.filter((_, other) => other !== position);
        return at === target ? [...one, visit] : one;
      }),
    );
  }

  function add(index: number, name: string) {
    const known = name.trim();
    if (!known || used.has(known)) return;
    replace(index, [...days[index]!, { name: known, minutes: NEW_MINUTES }]);
    setTyped((all) => Object.assign([...all], { [index]: "" }));
  }

  function save(event: FormEvent) {
    event.preventDefault();
    onDecide({ action: "edit", remove: [], days });
  }

  if (left <= 0) return null;
  return (
    <form className="card editor" onSubmit={save}>
      <h2>{t.editTitle}</h2>
      <p className="note">{t.editNote}</p>
      {days.map((visits, index) => (
        <fieldset key={index}>
          <legend>
            {t.day} {index + 1} · {dayName(planned[index]!.date, language)}
          </legend>
          <ol>
            {visits.map((visit, position) => (
              <li key={visit.name}>
                <strong>{visit.name}</strong>
                <span className="tools">
                  <label>
                    {t.minutesLabel}
                    <input
                      type="number"
                      min={15}
                      max={480}
                      step={5}
                      required
                      aria-label={`${t.minutesLabel}: ${visit.name}`}
                      value={visit.minutes}
                      onChange={(event) =>
                        replace(
                          index,
                          visits.map((one, at) =>
                            at === position ? { ...one, minutes: Number(event.target.value) } : one,
                          ),
                        )
                      }
                    />
                  </label>
                  {days.length > 1 && (
                    <select
                      aria-label={`${t.moveDay}: ${visit.name}`}
                      value={index}
                      onChange={(event) => send(index, position, Number(event.target.value))}
                    >
                      {days.map((_, other) => (
                        <option key={other} value={other}>
                          {t.day} {other + 1}
                        </option>
                      ))}
                    </select>
                  )}
                  <button
                    type="button"
                    className="quiet"
                    aria-label={`${t.moveUp}: ${visit.name}`}
                    disabled={position === 0}
                    onClick={() => move(index, position, position - 1)}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    className="quiet"
                    aria-label={`${t.moveDown}: ${visit.name}`}
                    disabled={position === visits.length - 1}
                    onClick={() => move(index, position, position + 1)}
                  >
                    ↓
                  </button>
                  <button
                    type="button"
                    className="quiet"
                    aria-label={`${t.takeOut}: ${visit.name}`}
                    onClick={() =>
                      replace(
                        index,
                        visits.filter((_, at) => at !== position),
                      )
                    }
                  >
                    ✕
                  </button>
                </span>
              </li>
            ))}
          </ol>
          {visits.length < MAX_VISITS_PER_DAY && (
            <div className="tools">
              {spare.length > 0 && (
                <select
                  aria-label={`${t.addFound} ${index + 1}`}
                  value=""
                  onChange={(event) => add(index, event.target.value)}
                >
                  <option value="">{t.addFound}</option>
                  {spare.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
              )}
              <input
                aria-label={`${t.addOwn} ${index + 1}`}
                placeholder={t.addOwn}
                maxLength={200}
                value={typed[index] ?? ""}
                onChange={(event) =>
                  setTyped((all) => Object.assign([...all], { [index]: event.target.value }))
                }
                onKeyDown={(event) => {
                  if (event.key !== "Enter") return;
                  event.preventDefault(); // Enter adds the place; it must not save the plan
                  add(index, typed[index] ?? "");
                }}
              />
              <button type="button" className="quiet" onClick={() => add(index, typed[index] ?? "")}>
                {t.addPlace}
              </button>
            </div>
          )}
        </fieldset>
      ))}
      <div className="actions">
        <button type="submit" disabled={busy || !changed}>
          {t.saveEdit}
        </button>
        <small>{t.editsLeft(left)}</small>
      </div>
    </form>
  );
}
