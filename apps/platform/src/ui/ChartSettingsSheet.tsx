import * as Modal from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { charts as t } from "../i18n/charts";
import { Button } from "./primitives";
import PeriodPicker, { periodLabel } from "./PeriodPicker";
import { marker, type ChartSettings } from "./chart-model";
import { useChartView } from "./useChartView";

export function Field({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: readonly { value: string; label: string }[];
  onChange: (value: string) => void;
}) {
  return (
    <label className="chart-field">
      <span>{label}</span>
      <select
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {options.map((v) => (
          <option key={v.value} value={v.value}>
            {v.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export const grains = ["day", "week", "month"] as const;

const options = (values: Record<string, string>) =>
  Object.entries(values).map(([value, label]) => ({ value, label }));

export function renderChartSettings({
  props,
  type,
  preferences,
  settings,
  metric,
  breakdownChoices,
  dataset,
  sourceGrain,
  effective,
  previousName,
  setCompare,
  data,
  figure,
  open,
  setOpen,
  identities,
  toggle,
}: Pick<ReturnType<typeof useChartView>,
  "props" | "type" | "preferences" | "settings" | "metric" | "breakdownChoices" | "dataset" | "sourceGrain" | "effective" | "previousName" | "setCompare" | "data" | "figure" | "open" | "setOpen" | "identities" | "toggle"
>) {
  return (
    <Modal.Root open={open} onOpenChange={setOpen}>
      <Modal.Portal
        container={
          document.fullscreenElement === figure.current
            ? figure.current
            : undefined
        }
      >
        <Modal.Overlay className="overlay" />
        <Modal.Content className="chart-settings-sheet">
          <div className="row-between">
            <Modal.Title>{t.settings}</Modal.Title>
            <Modal.Close asChild>
              <Button variant="ghost" size="icon" aria-label={t.close}>
                <X size={16} />
              </Button>
            </Modal.Close>
          </div>
          <Modal.Description className="small muted">
            {t.loadedHint}
          </Modal.Description>
          <div className="stack">
            {(props.metrics || props.metricOptions) && (
              <Field
                label={t.metric}
                value={
                  metric?.id ??
                  props.metricId ??
                  props.metricOptions![0].id
                }
                options={(props.metrics ?? props.metricOptions!).map(
                  (m) => ({
                    value: m.id,
                    label: m.label,
                  }),
                )}
                onChange={(metric) => {
                  preferences.update({ metric });
                  props.onMetricChange?.(metric);
                }}
              />
            )}
            {data.time && (
              <>
                <Field
                  label={t.period}
                  value={
                    settings.period === "loaded" ? "loaded" : "custom"
                  }
                  options={[
                    { value: "loaded", label: t.loaded },
                    {
                      value: "custom",
                      label:
                        settings.period === "loaded"
                          ? t.period
                          : periodLabel(settings.period),
                    },
                  ]}
                  onChange={(value) =>
                    preferences.update({
                      period:
                        value === "loaded" ? "loaded" : settings.period,
                    })
                  }
                />
                <PeriodPicker
                  portalContainer={
                    document.fullscreenElement === figure.current
                      ? figure.current
                      : undefined
                  }
                  mode="period"
                  label={t.period}
                  value={
                    settings.period === "loaded"
                      ? `${data.bounds![0]}:${data.bounds![1]}`
                      : settings.period
                  }
                  onChange={(period) => preferences.update({ period })}
                  min={data.bounds![0]}
                  max={data.bounds![1]}
                />
                <Field
                  label={t.grain}
                  value={effective.grain}
                  options={options(t.grains).filter(
                    (v) =>
                      (dataset.aggregation !== "none" ||
                        v.value === sourceGrain) &&
                      grains.indexOf(v.value as ChartSettings["grain"]) >=
                        grains.indexOf(sourceGrain),
                  )}
                  onChange={(grain) =>
                    preferences.update({
                      grain: grain as ChartSettings["grain"],
                    })
                  }
                />
                <Field
                  label={t.compare}
                  value={
                    props.comparison && !props.onComparisonChange
                      ? effective.compare
                      : (props.comparison ?? effective.compare)
                  }
                  options={
                    props.comparison && !props.onComparisonChange
                      ? [
                          { value: "previous", label: previousName },
                          { value: "none", label: t.comparisons.none },
                        ]
                      : props.onComparisonChange
                        ? [
                            { value: "none", label: t.comparisons.none },
                            {
                              value: "previous_period",
                              label: t.comparisons.previous,
                            },
                            { value: "previous_year", label: t.year },
                          ]
                        : options(t.comparisons).filter(
                            (v) =>
                              v.value === "none" ||
                              dataset.series.some(
                                (s) => s.previousValues,
                              ),
                          )
                  }
                  onChange={(compare) =>
                    props.onComparisonChange
                      ? props.onComparisonChange(
                          compare as
                            "none" | "previous_period" | "previous_year",
                        )
                      : setCompare(compare === "previous")
                  }
                />
                <p className="small muted">{t.previousHint}</p>
              </>
            )}
            {type !== "waterfall" && (
              <>
                <Field
                  label={t.breakdown}
                  value={settings.breakdown}
                  options={[
                    {
                      value: "original",
                      label: dataset.series.some((s) =>
                        ["wb", "ozon", "ym"].includes(s.id),
                      )
                        ? t.platforms
                        : t.original,
                    },
                    ...(!data.time && !props.categoryIds
                      ? [{ value: "top", label: t.top }]
                      : []),
                    ...(breakdownChoices?.map((b) => ({
                      value: b.id,
                      label: b.label,
                    })) ?? []),
                  ]}
                  onChange={(breakdown) =>
                    preferences.update({ breakdown })
                  }
                />
                {(settings.breakdown === "top" ||
                  settings.breakdown === "products" ||
                  dataset.ranked) && (
                  <Field
                    label={t.topCount}
                    value={String(settings.top)}
                    options={[3, 5, 7].map((value) => ({
                      value: String(value),
                      label: String(value),
                    }))}
                    onChange={(top) =>
                      preferences.update({ top: Number(top) })
                    }
                  />
                )}
                <Field
                  label={t.mode}
                  value={settings.mode}
                  options={options(t.modes).filter(
                    (v) =>
                      (v.value !== "share" ||
                        dataset.aggregation !== "none") &&
                      (v.value !== "change" ||
                        dataset.series.some((s) => s.previousValues)),
                  )}
                  onChange={(mode) =>
                    preferences.update({
                      mode: mode as ChartSettings["mode"],
                    })
                  }
                />
              </>
            )}
            <label className="chart-checkbox">
              <input
                type="checkbox"
                checked={settings.zero}
                onChange={(e) =>
                  preferences.update({ zero: e.target.checked })
                }
              />
              {t.zero}
            </label>
            <fieldset className="chart-series">
              <legend>{t.platforms}</legend>
              {identities.map((s) => (
                <label className="chart-checkbox" key={s.id}>
                  <input
                    type="checkbox"
                    checked={!settings.hidden.includes(s.id)}
                    onChange={() => toggle(s.id)}
                  />
                  <span
                    className={`mp-marker mp-${s.id}`}
                    aria-hidden="true"
                  >
                    {marker(s.id)}
                  </span>
                  {s.label}
                </label>
              ))}
            </fieldset>
            <Button onClick={preferences.reset}>{t.reset}</Button>
          </div>
        </Modal.Content>
      </Modal.Portal>
    </Modal.Root>
  );
}
