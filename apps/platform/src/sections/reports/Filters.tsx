import Select from "./ReportSelect";
import { useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Button, Input } from "../../ui/primitives";
import { response, State } from "../tables/shared";
import { r } from "./copy";
import { label, reportKey, type Catalog, type Query } from "./model";
import { validPeriod } from "./period-model";
type Preset = { name: string; source: string; filters: Query["filters"] };
export default function Filters({
  query,
  catalog,
  owner,
  change,
}: {
  query: Query;
  catalog?: Catalog;
  owner: string;
  change: (patch: Partial<Query>) => void;
}) {
  const dimensions =
    catalog?.dimensions.filter((d) => d.available !== false) ?? [];
  const [selected, setSelected] = useState("");
  const dimension = dimensions.some((d) => d.key === selected)
    ? selected
    : dimensions[0]?.key;
  const [value, setValue] = useState("");
  const [presetName, setPresetName] = useState("");
  const storageKey = `slimteam.report-presets.${owner}`;
  const [presets, setPresets] = useState<Preset[]>(() => {
    try {
      const saved: unknown = JSON.parse(
        localStorage.getItem(storageKey) ?? "[]",
      );
      return Array.isArray(saved)
        ? saved
            .filter(
              (v): v is Preset =>
                typeof v?.name === "string" &&
                typeof v?.source === "string" &&
                !!v.filters &&
                typeof v.filters === "object",
            )
            .slice(0, 20)
        : [];
    } catch {
      return [];
    }
  });
  const [preset, setPreset] = useState("");
  const save = (items: Preset[]) => {
    localStorage.setItem(storageKey, JSON.stringify(items));
    setPresets(items);
  };
  const choices = useQuery({
    queryKey: [
      ...reportKey,
      "filter-values",
      query.source,
      dimension,
      query.period,
    ],
    queryFn: () =>
      response(
        api.GET("/v3/reports/filter-values", {
          params: {
            query: {
              source: query.source,
              dimension: dimension!,
              ...query.period,
            },
          },
        }),
      ),
    enabled: !!dimension && validPeriod(query.period),
    staleTime: 30_000,
  });
  const resolved = useQueries({
    queries: Object.keys(query.filters ?? {})
      .filter((key) => dimensions.some((d) => d.key === key))
      .map((key) => ({
        queryKey: [
          ...reportKey,
          "filter-values",
          query.source,
          key,
          query.period,
        ],
        queryFn: () =>
          response(
            api.GET("/v3/reports/filter-values", {
              params: {
                query: {
                  source: query.source,
                  dimension: key,
                  ...query.period,
                },
              },
            }),
          ),
        staleTime: 30_000,
        enabled: validPeriod(query.period),
      })),
  });
  const [names, setNames] = useState<Record<string, string>>({});
  return (
    <>
      <div className="row r3-filter-chips">
        {Object.entries(query.filters ?? {}).flatMap(([key, values]) =>
          values.map((value, i) => (
            <Button
              key={key + ":" + i}
              variant="ghost"
              aria-label={`${r.removeFilter}: ${catalog?.dimensions.find((d) => d.key === key)?.name ?? key} · ${label(key, value)}`}
              onClick={() => {
                const next = { ...query.filters };
                next[key] = values.filter((_, n) => n !== i);
                if (!next[key].length) delete next[key];
                change({ filters: next });
              }}
            >
              {catalog?.dimensions.find((d) => d.key === key)?.name ?? key}:{" "}
              {names[key + ":" + JSON.stringify(value)] ??
                resolved
                  .flatMap((q) => q.data?.items ?? [])
                  .find(
                    (item) =>
                      JSON.stringify(item.value) === JSON.stringify(value),
                  )?.label ??
                label(key, value)}{" "}
              ×
            </Button>
          )),
        )}
      </div>
      <details>
        <summary>{r.filter}</summary>
        <div className="stack">
          <Select
            label={r.filterDimension}
            value={dimension ?? "none"}
            options={dimensions.map((d) => ({ value: d.key, label: d.name }))}
            onChange={(v) => {
              setSelected(v);
              setValue("");
            }}
          />
          <State query={choices} />
          <Select
            label={r.filterValues}
            value={value || "none"}
            options={[
              { value: "none", label: r.filterValues },
              ...(choices.data?.items ?? []).map((v) => ({
                value: JSON.stringify(v.value),
                label: v.label,
              })),
            ]}
            onChange={setValue}
          />
          {choices.data?.truncated && (
            <p className="small muted">{r.truncated}</p>
          )}
          <Button
            disabled={!value || value === "none" || !dimension}
            onClick={() => {
              const item = choices.data?.items.find(
                (v) => JSON.stringify(v.value) === value,
              );
              if (!item || !dimension) return;
              const values = query.filters?.[dimension] ?? [];
              change({
                filters: {
                  ...query.filters,
                  [dimension]: [
                    ...values.filter((v) => JSON.stringify(v) !== value),
                    item.value,
                  ],
                },
              });
              setNames((v) => ({
                ...v,
                [dimension + ":" + value]: item.label,
              }));
            }}
          >
            {r.addFilter}
          </Button>
          <Button onClick={() => change({ filters: {} })}>{r.reset}</Button>
          <Input
            label={r.preset}
            maxLength={100}
            value={presetName}
            onChange={(e) => setPresetName(e.target.value)}
          />
          <Button
            disabled={
              !presetName.trim() || !Object.keys(query.filters ?? {}).length
            }
            onClick={() => {
              save(
                [
                  ...presets.filter((p) => p.name !== presetName),
                  {
                    name: presetName,
                    source: query.source ?? "system",
                    filters: query.filters,
                  },
                ].slice(-20),
              );
              setPresetName("");
            }}
          >
            {r.savePreset}
          </Button>
          <Select
            label={r.preset}
            value={preset || "none"}
            options={[
              { value: "none", label: r.noPreset },
              ...presets
                .filter((p) => p.source === (query.source ?? "system"))
                .map((p) => ({ value: p.name, label: p.name })),
            ]}
            onChange={(name) => {
              setPreset(name);
              const found = presets.find(
                (p) =>
                  p.name === name && p.source === (query.source ?? "system"),
              );
              if (found) change({ filters: found.filters });
            }}
          />
          <Button
            disabled={!preset || preset === "none"}
            onClick={() => {
              save(presets.filter((p) => p.name !== preset));
              setPreset("");
            }}
          >
            {r.removePreset}
          </Button>
        </div>
      </details>
    </>
  );
}
