import { useState } from "react";
import { Checkbox, Input } from "../../ui/primitives";
import type { Catalog } from "./model";
import { metricGroup } from "./builder-model";
import { r } from "./copy";
import { u } from "./ui-copy";
export default function MetricPicker({
  catalog,
  value,
  onChange,
}: {
  catalog: Catalog;
  value: string[];
  onChange: (value: string[]) => void;
}) {
  const [search, setSearch] = useState("");
  const metrics = catalog.metrics.map((metric) => metric.key === "drr" ? { ...metric, name: r.drr } : metric);
  const matches = metrics.filter((m) =>
    `${m.name} ${m.description}`
      .toLocaleLowerCase("ru")
      .includes(search.toLocaleLowerCase("ru")),
  );
  return (
    <details className="r3-metrics">
      <summary>
        {r.metrics} · {value.length}
        <span className="small muted">
          {metrics
            .filter((m) => value.includes(m.key))
            .map((m) => m.name)
            .join(", ") || u.chooseMetrics}
        </span>
      </summary>
      <div className="stack">
        <Input
          label={u.searchMetrics}
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        {u.groups.map((group) => {
          const items = matches.filter((m) => metricGroup(m.key) === group);
          return (
            items.length > 0 && (
              <fieldset className="r3-metric-group" key={group}>
                <legend>{group}</legend>
                {items.map((m) => (
                  <label
                    key={m.key}
                    className="r3-option"
                    title={m.description.replace(
                      /[,;]?\s*money_v2(?:\.[a-z_]+)?\.?/g,
                      ".",
                    )}
                  >
                    <Checkbox
                      label={m.name}
                      checked={value.includes(m.key)}
                      onChange={(checked) =>
                        onChange(
                          checked
                            ? [...value, m.key].slice(0, 20)
                            : value.filter((key) => key !== m.key),
                        )
                      }
                    />
                    <span>
                      {m.name}
                      <small className="muted"> · {m.unit}</small>
                    </span>
                  </label>
                ))}
              </fieldset>
            )
          );
        })}
        {!matches.length && <p className="small muted">{u.nothingFound}</p>}
      </div>
    </details>
  );
}
