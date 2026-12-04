import { FieldHelp } from "../../help/FieldHelp";
import { fieldHelp } from "../../help/field-copy";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { explainCopy as t } from "../../explain/copy";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Button, Card, Input, PageHeader, Textarea } from "../../ui/primitives";

type View = components["schemas"]["ThresholdView"];
type Rule = keyof typeof t.labels;
const queryKey = ["platform", "attention-thresholds"];
const keys = Object.keys(t.labels) as Rule[];
const sources = Object.keys(t.sources) as (keyof typeof t.sources)[];
const providers = Object.keys(t.providers) as (keyof typeof t.providers)[];
const formatCategories = (values: Record<string, string> = {}) =>
  Object.entries(values).map(([category, value]) => `${category} = ${value}`).join("\n");

function parseCategories(input: string) {
  const entries = new Map<string, string>();
  for (const line of input.split("\n").map((part) => part.trim()).filter(Boolean)) {
    const separator = line.lastIndexOf("=");
    const category = line.slice(0, separator).trim();
    const value = line.slice(separator + 1).trim().replace(",", ".");
    if (separator < 1 || !category || category.length > 256 || entries.has(category) ||
      !/^\d+(\.\d+)?$/.test(value) || Number(value) > 100) throw new Error(t.invalidCategories);
    entries.set(category, value);
  }
  return Object.fromEntries(entries);
}

export default function AttentionThresholds() {
  const query = useQuery({ queryKey, queryFn: () => result(api.GET("/v3/settings/attention")) });
  return (
    <Card>
      <PageHeader level={2} subtitle="" title={t.settings} />
      <p className="muted">{t.thresholdHint}</p>
      <QueryState pending={query.isPending} error={query.error} retry={() => void query.refetch()} />
      {query.data && <ThresholdForm key={query.data.version} data={query.data} />}
    </Card>
  );
}

function ThresholdForm({ data }: { data: View }) {
  const client = useQueryClient();
  const [rules, setRules] = useState(data.rules);
  const [targets, setTargets] = useState(data.targets ?? { drr: "10" });
  const [freshness, setFreshness] = useState(data.freshness_days ?? {});
  const [drrCategories, setDrrCategories] = useState(formatCategories(targets.drr_categories));
  const [marginCategories, setMarginCategories] = useState(formatCategories(targets.margin_categories));
  const changed = rules !== data.rules || targets !== data.targets || freshness !== data.freshness_days ||
    drrCategories !== formatCategories(data.targets?.drr_categories) ||
    marginCategories !== formatCategories(data.targets?.margin_categories);
  const mutation = useMutation({
    mutationFn: async () => result(api.PUT("/v3/settings/attention", { body: {
      version: data.version, rules, freshness_days: freshness,
      targets: { ...targets, drr_categories: parseCategories(drrCategories), margin_categories: parseCategories(marginCategories) },
    } })),
    onSuccess: (updated) => {
      client.setQueryData(queryKey, updated);
      void client.invalidateQueries({ queryKey: ["explain"] });
      void client.invalidateQueries({ queryKey: ["platform"] });
    },
  });
  const replace = (rule: Rule, field: "enabled" | "critical" | "serious", value: string | boolean | null) =>
    setRules((old) => ({ ...old, [rule]: { ...old[rule], [field]: value } }));
  return (
    <form className="explain-thresholds" onSubmit={(event) => { event.preventDefault(); mutation.mutate(); }}>
      {keys.map((rule) => (
        <div className="explain-threshold-row" key={rule}>
          <div className="field-label-with-help">
            <strong id={`attention-rule-${rule}`}>{t.labels[rule]}</strong>
            {rule === "profit" && <FieldHelp title={t.labels[rule]} text={t.profitThresholdHint} />}
          </div>
          {(["serious", "critical"] as const).map((field) => (
            <Input key={field} type="number" step="any" min={rule === "ad_cluster_waste" ? 0 : -100000} max={100000} label={rule === "profit" ? field === "serious" ? t.profitSerious : t.profitCritical : t[field]}
              placeholder={field === "critical" ? t.noCritical : undefined}
              hint={field === "critical" && rules[rule]?.critical == null ? t.noCritical : undefined}
              id={`attention-${rule}-${field}`}
              aria-labelledby={`attention-rule-${rule} attention-${rule}-${field}-label`}
              disabled={!data.can_write} value={rules[rule]?.[field] ?? ""}
              onChange={(event) => replace(rule, field, event.target.value || null)} />
          ))}
          <label>
            <input type="checkbox" aria-label={`${t.labels[rule]} · ${t.enabled}`}
              checked={rules[rule]?.enabled ?? false} disabled={!data.can_write}
              onChange={(event) => replace(rule, "enabled", event.target.checked)} /> {t.enabled}
          </label>
        </div>
      ))}
      <PageHeader level={2} subtitle="" title={t.targets} action={<FieldHelp title={t.settings} text={fieldHelp.thresholds} />} />
      <div className="explain-settings-fields">
        <Input type="number" min={0} max={100} step="any" label={t.drrDefault} value={targets.drr ?? ""}
          disabled={!data.can_write} onChange={(event) => setTargets({ ...targets, drr: event.target.value || null })} />
        <Input type="number" min={0} max={100} step="any" label={t.marginDefault} value={targets.margin ?? ""}
          disabled={!data.can_write} onChange={(event) => setTargets({ ...targets, margin: event.target.value || null })} />
        {providers.map((provider) => (
          <Input type="number" min={0} max={100} step="any" key={provider} label={`ДРР · ${t.providers[provider]}`}
            value={targets.drr_providers?.[provider] ?? ""} disabled={!data.can_write}
            onChange={(event) => {
              const overrides = { ...targets.drr_providers };
              if (event.target.value) overrides[provider] = event.target.value;
              else delete overrides[provider];
              setTargets({ ...targets, drr_providers: overrides });
            }} />
        ))}
      </div>
      <p className="muted small">{t.categoryExample}</p>
      <div className="explain-settings-fields">
        <Textarea label={t.drrCategory} rows={2} value={drrCategories}
          disabled={!data.can_write} onChange={(event) => setDrrCategories(event.target.value)} />
        <Textarea label={t.marginCategory} rows={2} value={marginCategories}
          disabled={!data.can_write} onChange={(event) => setMarginCategories(event.target.value)} />
      </div>
      <PageHeader level={2} subtitle="" title={t.freshness} />
      <div className="explain-settings-fields">
        {sources.map((source) => (
          <Input type="number" min={1} max={365} step={1} required key={source} label={t.sources[source]}
            value={freshness[source] || ""} disabled={!data.can_write}
            onChange={(event) => setFreshness({ ...freshness, [source]: Number(event.target.value) })} />
        ))}
      </div>
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
      {data.can_write && <div><Button type="submit" disabled={mutation.isPending || !changed}>{t.save}</Button></div>}
    </form>
  );
}
