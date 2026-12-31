import { type FormEvent, useState } from "react";
import type { Decision, Snapshot } from "./api";
import type { Words } from "./i18n";
import { isMotorbike, motorbikeInput, MotorbikePrices, NO_MOTORBIKE } from "./Motorbike";
import { NO_TIMES, Times, timesInput } from "./Times";

const MAX_CHANGES = 5; // as in orchestration/replan.py; the API enforces it

export function Decide({
  plan,
  t,
  busy,
  onDecide,
}: {
  plan: Snapshot;
  t: Words;
  busy: boolean;
  onDecide: (decision: Decision) => void;
}) {
  const [text, setText] = useState("");
  const [remove, setRemove] = useState<string[]>([]);
  const [rejecting, setRejecting] = useState(false);
  const [bike, setBike] = useState(NO_MOTORBIKE);
  const [times, setTimes] = useState(NO_TIMES);
  const entered = timesInput(times);
  const rides = isMotorbike(plan.requirements?.transport_preference ?? "");
  const prices = rides ? motorbikeInput(bike) : null;
  const left = MAX_CHANGES - (plan.changes ?? 0);
  const planned = [
    ...new Set(
      (plan.itinerary?.data?.days ?? []).flatMap((one) =>
        one.items.filter((item) => item.kind === "activity").map((item) => item.name),
      ),
    ),
  ];
  const wants = text.trim() !== "" || remove.length > 0 || prices !== null || Object.keys(entered).length > 0;

  function change(event: FormEvent) {
    event.preventDefault();
    if (!wants) return;
    // What was entered before stays unless a new value replaces it.
    const known = plan.requirements?.motorbike;
    onDecide({
      action: "change",
      ...(text.trim() ? { text: text.trim() } : {}),
      remove,
      ...entered,
      ...(prices
        ? {
            motorbike: {
              rented: prices.rented ?? known?.rented ?? null,
              fuel_price_per_litre:
                prices.fuel_price_per_litre ?? known?.fuel_price_per_litre ?? null,
              rental_price_per_day:
                prices.rental_price_per_day ?? known?.rental_price_per_day ?? null,
            },
          }
        : {}),
    });
  }

  return (
    <section className="card decide">
      <h2>{t.decide}</h2>
      <div className="actions">
        <button type="button" disabled={busy} onClick={() => onDecide({ action: "approve" })}>
          {t.approve}
        </button>
        <button
          type="button"
          className="danger"
          disabled={busy}
          // Rejecting cannot be undone, so it takes a second press.
          onClick={() => (rejecting ? onDecide({ action: "reject" }) : setRejecting(true))}
          onBlur={() => setRejecting(false)}
        >
          {rejecting ? t.rejectSure : t.reject}
        </button>
      </div>

      {left > 0 && (
        <form onSubmit={change}>
          <div className="field">
            <label htmlFor="change">{t.changeText}</label>
            <textarea
              id="change"
              rows={2}
              maxLength={1000}
              placeholder={t.changeExample}
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
          </div>
          <Times
            t={t}
            wish={plan.requirements?.transport_preference ?? ""}
            value={times}
            onChange={setTimes}
          />
          {rides && <MotorbikePrices t={t} value={bike} onChange={setBike} />}
          {planned.length > 0 && (
            <fieldset>
              <legend>{t.removeTitle}</legend>
              {planned.map((name) => (
                <label key={name} className="check">
                  <input
                    type="checkbox"
                    checked={remove.includes(name)}
                    onChange={(event) =>
                      setRemove(
                        event.target.checked
                          ? [...remove, name]
                          : remove.filter((other) => other !== name),
                      )
                    }
                  />
                  {name}
                </label>
              ))}
            </fieldset>
          )}
          <div className="actions">
            <button type="submit" className="quiet" disabled={busy || !wants}>
              {t.change}
            </button>
            <small>{t.changesLeft(left)}</small>
          </div>
        </form>
      )}
    </section>
  );
}
