import { format, parse } from "date-fns";
import { enGB, vi } from "date-fns/locale";
import type { ComponentProps } from "react";
import DatePicker from "react-datepicker";
import "react-datepicker/dist/react-datepicker.css";
import type { Words } from "./i18n";

// The values stay what the API takes, "2027-01-15" and "07:30", in no time zone.
const read = (value: string, pattern: string) =>
  value ? parse(value, pattern, new Date(2000, 0, 1)) : null;

type Props = {
  t: Words;
  id: string;
  value: string;
  onChange: (value: string) => void;
} & Pick<ComponentProps<typeof DatePicker>, "name" | "onCalendarClose" | "required">;

const common = (t: Words) => ({
  locale: t.code === "vi" ? vi : enGB,
  autoComplete: "off",
  showPopperArrow: false,
  wrapperClassName: "picker",
});

export function DateField({ t, value, onChange, required, ...rest }: Props) {
  return (
    <DatePicker
      {...common(t)}
      {...rest}
      ariaRequired={required ? "true" : undefined}
      selected={read(value, "yyyy-MM-dd")}
      onChange={(date: Date | null) => onChange(date ? format(date, "yyyy-MM-dd") : "")}
      // Shown with the weekday; a date typed without one is also understood.
      dateFormat={["EEEE, dd/MM/yyyy", "dd/MM/yyyy", "d/M/yyyy"]}
      placeholderText={t.datePlaceholder}
      previousMonthAriaLabel={t.previousMonth}
      nextMonthAriaLabel={t.nextMonth}
      isClearable={!!value}
      clearButtonTitle={t.clear}
      ariaLabelClose={t.clear}
    />
  );
}

export function TimeField({ t, value, onChange, required, ...rest }: Props) {
  return (
    <DatePicker
      {...common(t)}
      {...rest}
      ariaRequired={required ? "true" : undefined}
      selected={read(value, "HH:mm")}
      onChange={(date: Date | null) => onChange(date ? format(date, "HH:mm") : "")}
      showTimeSelect
      showTimeSelectOnly
      timeIntervals={30}
      // Opens at the morning, not at the time it is now.
      openToDate={read(value || "07:00", "HH:mm")!}
      timeCaption={t.timeCaption}
      timeFormat="HH:mm"
      dateFormat={["HH:mm", "H:mm"]}
      placeholderText={t.timePlaceholder}
      isClearable={!!value}
      clearButtonTitle={t.clear}
      ariaLabelClose={t.clear}
    />
  );
}
