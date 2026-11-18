import type { components } from "../../api/schema";
import { Checkbox, Input, Select } from "../../ui/primitives";
import { t15 as t } from "./t15-copy";
export type Repeat = Pick<components["schemas"]["ScheduleInput"], "every"> &
  Partial<
    Pick<
      components["schemas"]["ScheduleInput"],
      "weekday" | "weekdays" | "monthday" | "interval_days" | "anchor_on"
    >
  >;
export function RepeatFields({
  value,
  change,
  disabled = false,
  allowNone = true,
}: {
  allowNone?: boolean;
  value: Repeat | null;
  change: (value: Repeat | null) => void;
  disabled?: boolean;
}) {
  return (
    <div className="stack t15-repeat">
      <Select
        label={t.repeat}
        value={value?.every ?? "none"}
        disabled={disabled}
        onChange={(every) =>
          change(
            every === "none"
              ? null
              : {
                  every: every as Repeat["every"],
                  weekday: 0,
                  weekdays: [0],
                  monthday: 1,
                  interval_days: 1,
                },
          )
        }
        options={[
          ...(allowNone ? [{ value: "none", label: t.noRepeat }] : []),
          { value: "day", label: t.daily },
          { value: "workday", label: t.workday },
          { value: "week", label: t.weekly },
          { value: "month", label: t.monthly },
          { value: "interval", label: t.interval },
        ]}
      />
      {value?.every === "week" && (
        <fieldset className="t15-weekdays" disabled={disabled}>
          <legend>{t.weekday}</legend>
          {t.weekdays.map((label, day) => (
            <Checkbox
              key={day}
              label={label}
              showLabel
              checked={(value.weekdays?.length
                ? value.weekdays
                : [value.weekday ?? 0]
              ).includes(day)}
              onChange={(checked) => {
                const days = (
                  value.weekdays?.length ? value.weekdays : [value.weekday ?? 0]
                ).filter((d) => d !== day);
                if (checked) days.push(day);
                if (days.length)
                  change({ ...value, weekdays: days.sort(), weekday: days[0] });
              }}
            />
          ))}
        </fieldset>
      )}
      {value?.every === "month" && (
        <>
          <Select
            label={t.monthday}
            value={
              value.monthday === 0
                ? "last"
                : value.monthday === -1
                  ? "last-workday"
                  : "number"
            }
            disabled={disabled}
            options={[
              { value: "number", label: t.numbered },
              { value: "last", label: t.lastDay },
              { value: "last-workday", label: t.lastWorkday },
            ]}
            onChange={(v) =>
              change({
                ...value,
                monthday: v === "last" ? 0 : v === "last-workday" ? -1 : 1,
              })
            }
          />
          {(value.monthday ?? 1) > 0 && (
            <Input
              label={t.monthday}
              type="number"
              min={1}
              max={31}
              value={value.monthday ?? 1}
              disabled={disabled}
              onChange={(e) =>
                change({ ...value, monthday: Number(e.target.value) })
              }
            />
          )}
        </>
      )}
      {value?.every === "interval" && (
        <Input
          label={t.everyDays}
          type="number"
          min={1}
          max={365}
          value={value.interval_days ?? 1}
          disabled={disabled}
          onChange={(e) =>
            change({ ...value, interval_days: Number(e.target.value) })
          }
        />
      )}
    </div>
  );
}
