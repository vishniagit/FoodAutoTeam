import { useId, useState, type KeyboardEvent } from "react";
import * as Popover from "@radix-ui/react-popover";
import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { monthEnd } from "../lib/format";
import { Button } from "./primitives";
import { periodCopy as t } from "./period-copy";
import "./period-picker.css";

type Single = {
  mode: "period" | "month" | "date";
  value: string;
  onChange: (value: string) => void;
};
type Multiple = {
  mode: "months";
  value: string[];
  onChange: (value: string[]) => void;
};
type Props = (Single | Multiple) & {
  label: string;
  name?: string;
  required?: boolean;
  disabled?: boolean;
  min?: string;
  max?: string;
  maxDays?: number;
  portalContainer?: HTMLElement | null;
};
const pad = (n: number) => String(n).padStart(2, "0");
export function russianDate(iso: string) {
  return /^\d{4}-\d{2}-\d{2}$/.test(iso)
    ? iso.split("-").reverse().join(".")
    : "";
}
export function parseRussianDate(value: string) {
  if (!/^\d{2}\.\d{2}\.\d{4}$/.test(value)) return null;
  const iso = value.split(".").reverse().join("-");
  const date = new Date(`${iso}T12:00:00Z`);
  return Number.isFinite(date.valueOf()) &&
    date.toISOString().slice(0, 10) === iso &&
    iso >= "2000-01-01" &&
    iso <= "2100-12-31"
    ? iso
    : null;
}
export function periodLabel(value: string) {
  if (/^\d+d$/.test(value)) return t.quick(Number(value.slice(0, -1)));
  if (value.includes(":")) return value.split(":").map(russianDate).join(" — ");
  const [year, month] = value.split("-").map(Number);
  return month >= 1 && month <= 12 ? `${t.months[month - 1]} ${year}` : t.month;
}
export function validPeriodRange(since: string, until: string, maxDays = 366) {
  return (
    !!parseRussianDate(russianDate(since)) &&
    !!parseRussianDate(russianDate(until)) &&
    since <= until &&
    (Date.parse(until) - Date.parse(since)) / 86400000 < maxDays
  );
}

/** Text dates have the same Russian presentation in every browser/OS locale. */
function DateField({
  label,
  value,
  onChange,
  name,
  required,
  disabled,
  min,
  max,
}: Omit<Props, "mode" | "value" | "onChange"> & {
  value: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  const [entry, setEntry] = useState({ value, text: russianDate(value) });
  if (entry.value !== value) setEntry({ value, text: russianDate(value) });
  const shown = entry.value === value ? entry.text : russianDate(value);
  const iso = parseRussianDate(shown);
  const invalid =
    !!shown && (!iso || (!!min && iso < min) || (!!max && iso > max));
  return (
    <label className="field period-date" htmlFor={id}>
      <span>{label}</span>
      <input
        id={id}
        type="text"
        inputMode="numeric"
        placeholder={t.dateFormat}
        autoComplete="off"
        required={required}
        disabled={disabled}
        aria-invalid={invalid || undefined}
        aria-describedby={invalid ? `${id}-error` : undefined}
        value={shown}
        onChange={(event) => {
          const text = event.target.value;
          const parsed = parseRussianDate(text);
          const valid =
            parsed && (!min || parsed >= min) && (!max || parsed <= max);
          event.target.setCustomValidity(text && !valid ? t.invalidDate : "");
          setEntry({ value: valid ? parsed : "", text });
          onChange(valid ? parsed : "");
        }}
      />
      {name && <input type="hidden" name={name} value={value} />}
      {invalid && (
        <small id={`${id}-error`} role="alert">
          {t.invalidDate}
        </small>
      )}
    </label>
  );
}

export default function PeriodPicker(props: Props) {
  // DateField keeps incomplete text locally and follows external value changes.
  if (props.mode === "date") return <DateField {...props} />;
  return <Picker {...props} />;
}

function Picker(props: Props) {
  const { label, name, disabled, max, maxDays = 366 } = props;
  const id = useId();
  const [open, setOpen] = useState(false);
  const values = Array.isArray(props.value) ? props.value : [props.value];
  const last = values.at(-1) ?? "";
  const initial = /^\d{4}-\d{2}$/.test(last)
    ? last
    : new Date().toISOString().slice(0, 7);
  const [year, setYear] = useState(Number(initial.slice(0, 4)));
  const [mode, setMode] = useState(last.includes(":") ? "range" : "month");
  const [since, setSince] = useState(
    last.includes(":") ? last.split(":")[0] : "",
  );
  const [until, setUntil] = useState(
    last.includes(":") ? last.split(":")[1] : "",
  );
  const [focused, setFocused] = useState(Number(initial.slice(5, 7)) - 1);
  const multiple = props.mode === "months";
  function choose(month: string) {
    if (props.mode === "months") {
      const next = props.value.includes(month)
        ? props.value.filter((v) => v !== month)
        : [...props.value, month];
      if (next.length >= 1 && next.length <= 3) props.onChange(next.sort());
    } else {
      props.onChange(month);
      setOpen(false);
    }
  }
  function rangeChange(start: string, end: string) {
    setSince(start);
    setUntil(end);
    if (props.mode === "period" && validPeriodRange(start, end, maxDays))
      props.onChange(`${start}:${end}`);
  }
  function move(event: KeyboardEvent, index: number) {
    const offset = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -3, ArrowDown: 3 }[
      event.key
    ];
    if (offset === undefined && event.key !== "Home" && event.key !== "End")
      return;
    event.preventDefault();
    const next =
      event.key === "Home" ? 0 : event.key === "End" ? 11 : index + offset!;
    const nextYear = Math.max(
      2000,
      Math.min(2100, year + (next < 0 ? -1 : next > 11 ? 1 : 0)),
    );
    const target =
      next < 0 && year === 2000
        ? 0
        : next > 11 && year === 2100
          ? 11
          : (next + 12) % 12;
    setYear(nextYear);
    setFocused(target);
    // Month buttons retain their DOM identity across year changes.
    document.getElementById(`${id}-month-${target}`)?.focus();
  }
  return (
    <Popover.Root
      open={open}
      onOpenChange={(value) => {
        setOpen(value);
        if (value) {
          setYear(Number(initial.slice(0, 4)));
          setFocused(Number(initial.slice(5, 7)) - 1);
          setMode(last.includes(":") ? "range" : "month");
          setSince(last.includes(":") ? last.split(":")[0] : "");
          setUntil(last.includes(":") ? last.split(":")[1] : "");
        }
      }}
    >
      {name && <input type="hidden" name={name} value={values.join(",")} />}
      <Popover.Trigger
        className="select period-trigger"
        aria-label={`${label}: ${values.map(periodLabel).join(", ")}`}
        title={`${label}: ${values.map(periodLabel).join(", ")}`}
        disabled={disabled}
      >
        <CalendarDays size={16} aria-hidden="true" />
        <span className="select-value">{values.map(periodLabel).join(" · ")}</span>
      </Popover.Trigger>
      <Popover.Portal container={props.portalContainer}>
        <Popover.Content
          className="popover period-picker"
          sideOffset={8}
          align="start"
          aria-label={label}
        >
          {props.mode === "period" && (
            <>
              <div className="period-shortcuts">
                {[7, 30, 90].filter(days => days <= maxDays).map((days) => (
                  <Button
                    variant="ghost"
                    type="button"

                    key={days}
                    aria-pressed={last === `${days}d`}
                    onClick={() => {
                      props.onChange(`${days}d`);
                      setOpen(false);
                    }}
                  >
                    {t.quick(days)}
                  </Button>
                ))}
              </div>
              <div className="period-shortcuts" role="group" aria-label={label}>
                {["month", "range"].map((value) => (
                  <Button
                    variant="ghost"
                    type="button"

                    key={value}
                    aria-pressed={mode === value}
                    onClick={() => setMode(value)}
                  >
                    {value === "month" ? t.month : t.range}
                  </Button>
                ))}
              </div>
            </>
          )}
          {mode === "range" && props.mode === "period" ? (
            <div className="stack">
              <DateField
                label={t.since}
                value={since}
                max={max}
                onChange={(value) => rangeChange(value, until)}
              />
              <DateField
                label={t.until}
                value={until}
                max={max}
                onChange={(value) => rangeChange(since, value)}
              />
              {since && until && !validPeriodRange(since, until, maxDays) && (
                <small role="alert">{maxDays === 366 ? t.invalidRange : t.invalidRangeWithin(maxDays)}</small>
              )}
            </div>
          ) : (
            <>
              <div className="row-between period-year">
                <Button
                  variant="ghost"
                  type="button"

                  aria-label={t.previousYear}
                  disabled={year === 2000}
                  onClick={() => setYear(year - 1)}
                >
                  <ChevronLeft size={16} />
                </Button>
                <span aria-live="polite">{year}</span>
                <Button
                  variant="ghost"
                  type="button"

                  aria-label={t.nextYear}
                  disabled={year === 2100}
                  onClick={() => setYear(year + 1)}
                >
                  <ChevronRight size={16} />
                </Button>
              </div>
              <div className="period-months" role="group" aria-label={t.month}>
                {t.months.map((month, index) => {
                  const value = `${year}-${pad(index + 1)}`;
                  const end = monthEnd(value);
                  return (
                    <Button
                      variant="ghost"
                      key={month}
                      id={`${id}-month-${index}`}
                      type="button"

                      aria-label={`${month} ${year}`}
                      aria-pressed={values.includes(value)}
                      tabIndex={index === focused ? 0 : -1}
                      disabled={props.mode === "period" && ((!!max && end > max) || Number(end.slice(-2)) > maxDays)}
                      aria-disabled={
                        multiple &&
                        values.length === 3 &&
                        !values.includes(value)
                      }
                      onFocus={() => setFocused(index)}
                      onKeyDown={(event) => move(event, index)}
                      onClick={() => choose(value)}
                    >
                      {month}
                    </Button>
                  );
                })}
              </div>
              {multiple && <small className="muted">{t.multiple}</small>}
            </>
          )}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
