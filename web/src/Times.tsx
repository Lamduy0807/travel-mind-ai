import type { Words } from "./i18n";

// As in timetabled() in agents/itinerary.py, which decides; this only chooses the label.
export const isTimetabled = (wish: string) => {
  const text = wish
    .toLowerCase()
    .replaceAll("đ", "d")
    .normalize("NFD")
    .replace(/\p{M}/gu, "");
  return (
    /\b(may bay|flights?|fly|plane|tau|train)\b/.test(text) &&
    !/\b(khong|not|no)( (di|dung|bang|by|a))? (may bay|flight|plane|tau|train)/.test(text)
  );
};

export const NO_TIMES = { departure: "", back: "" };
export type TimeFields = typeof NO_TIMES;

/** Only the times that were entered. */
export const timesInput = (times: TimeFields) => ({
  ...(times.departure ? { departure_time: times.departure } : {}),
  ...(times.back ? { return_time: times.back } : {}),
});

export function Times({
  t,
  wish,
  value,
  onChange,
}: {
  t: Words;
  wish: string;
  value: TimeFields;
  onChange: (value: TimeFields) => void;
}) {
  const field = (name: keyof TimeFields, label: string) => (
    <div className="field">
      <label htmlFor={`time-${name}`}>
        {label}
        <small> ({t.optional})</small>
      </label>
      <input
        id={`time-${name}`}
        type="time"
        value={value[name]}
        onChange={(event) => onChange({ ...value, [name]: event.target.value })}
      />
    </div>
  );
  return (
    <>
      {field("departure", isTimetabled(wish) ? t.arrivalTime : t.departureTime)}
      {field("back", t.returnTime)}
    </>
  );
}
