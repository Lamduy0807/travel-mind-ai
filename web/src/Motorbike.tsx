import type { MotorbikeInput } from "./api";
import type { Words } from "./i18n";

// As in src/travelmind/motorbike.py, which decides; this only chooses which fields to show.
const fold = (text: string) =>
  text.toLowerCase().replaceAll("đ", "d").normalize("NFD").replace(/\p{M}/gu, "");
export const isMotorbike = (wish: string) => {
  const text = fold(wish);
  return (
    /\b(xe may|motorbikes?|motorcycles?|scooters?)\b/.test(text) &&
    !/\b(khong|not|no)( (di|dung|bang|by|a))? (xe may|motorbike|motorcycle|scooter)/.test(text)
  );
};

export const NO_MOTORBIKE = { rented: "", fuel: "", rent: "" };
export type MotorbikeFields = typeof NO_MOTORBIKE;

const money = (value: string) => (Number(value) > 0 ? { amount: value, currency: "VND" } : null);

/** Null when nothing was entered. */
export function motorbikeInput(fields: MotorbikeFields): MotorbikeInput | null {
  if (!fields.rented && !money(fields.fuel) && !money(fields.rent)) return null;
  return {
    rented: fields.rented ? fields.rented === "yes" : null,
    fuel_price_per_litre: money(fields.fuel),
    rental_price_per_day: money(fields.rent),
  };
}

export function MotorbikePrices({
  t,
  value,
  onChange,
}: {
  t: Words;
  value: MotorbikeFields;
  onChange: (value: MotorbikeFields) => void;
}) {
  const price = (name: "fuel" | "rent", label: string) => (
    <div className="field">
      <label htmlFor={`bike-${name}`}>
        {label}
        <small> ({t.optional})</small>
      </label>
      <input
        id={`bike-${name}`}
        type="number"
        inputMode="numeric"
        min={1}
        step={1}
        value={value[name]}
        onChange={(event) => onChange({ ...value, [name]: event.target.value })}
      />
    </div>
  );
  return (
    <>
      <div className="field">
        <label htmlFor="bike-rented">{t.bikeOwner}</label>
        <select
          id="bike-rented"
          value={value.rented}
          onChange={(event) => onChange({ ...value, rented: event.target.value })}
        >
          <option value="">{t.bikeAsSaid}</option>
          <option value="no">{t.bikeOwn}</option>
          <option value="yes">{t.bikeRented}</option>
        </select>
      </div>
      {price("fuel", t.fuelPrice)}
      {value.rented !== "no" && price("rent", t.rentPrice)}
    </>
  );
}
