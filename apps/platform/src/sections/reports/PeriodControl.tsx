import Select from "./ReportSelect";
import { Input } from "../../ui/primitives";
import { russianDate } from "../../ui/PeriodPicker";
import {
  resolvePeriod,
  rulePeriod,
  validPeriod,
  type Period,
  type Rule,
} from "./period-model";
import { u } from "./ui-copy";
export default function PeriodControl({
  value,
  onChange,
  label,
  inherit,
  dashboard = false,
}: {
  value: Period | null;
  onChange: (value: Period | null) => void;
  label: string;
  inherit?: string;
  dashboard?: boolean;
}) {
  const resolved = value ? resolvePeriod(value) : null;
  const mode =
    inherit && value?.relative === "dashboard"
      ? "inherit"
      : (value?.relative ?? (value ? "custom" : "inherit"));
  const changeDate = (key: "since" | "until", text: string) => {
    const next = {
      since: value?.since ?? "",
      until: value?.until ?? "",
      [key]: text,
    };
    onChange({ since: next.since, until: next.until });
  };
  return (
    <fieldset className="r3-period stack">
      <legend>{label}</legend>
      <Select
        label={u.rule}
        value={mode}
        options={[
          ...(inherit ? [{ value: "inherit", label: inherit }] : []),
          ...Object.entries(u.periods)
            .filter(([key]) => dashboard || key !== "dashboard")
            .map(([value, label]) => ({ value, label })),
          { value: "custom", label: u.custom },
        ]}
        onChange={(mode) => {
          if (mode === "inherit") onChange(null);
          else if (mode === "custom") {
            const next = resolved ?? rulePeriod("last_30_days");
            onChange({ since: next.since, until: next.until });
          } else onChange(rulePeriod(mode as Rule));
        }}
      />
      {mode === "custom" ? (
        <>
          <div className="r3-dates">
            <Input
              label={u.since}
              type="date"
              value={value?.since ?? ""}
              onChange={(e) => changeDate("since", e.target.value)}
            />
            <Input
              label={u.until}
              type="date"
              value={value?.until ?? ""}
              onChange={(e) => changeDate("until", e.target.value)}
            />
          </div>
          {!validPeriod(value) && (
            <p role="alert" className="small">
              {u.invalidDates}
            </p>
          )}
        </>
      ) : (
        resolved &&
        mode !== "dashboard" &&
        mode !== "inherit" && (
          <p className="muted small">
            {russianDate(resolved.since)} — {russianDate(resolved.until)}
          </p>
        )
      )}
    </fieldset>
  );
}
