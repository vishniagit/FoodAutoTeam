import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { explainCopy as t } from "../../explain/copy";
import { result } from "../../shell/model";
import { QueryState } from "../../shell/Screens";
import { Button, Card, Input, PageHeader } from "../../ui/primitives";

type View = components["schemas"]["ThresholdView"];
type Rule = keyof typeof t.labels;
const queryKey = ["platform", "attention-thresholds"];
const keys = Object.keys(t.labels) as Rule[];

export default function AttentionThresholds() {
  const query = useQuery({ queryKey, queryFn: () => result(api.GET("/v3/settings/attention")) });
  return (
    <Card>
      <PageHeader level={2} subtitle="" title={t.settings} />
      <QueryState pending={query.isPending} error={query.error} retry={() => void query.refetch()} />
      {query.data && <ThresholdForm key={query.data.version} data={query.data} />}
    </Card>
  );
}

function ThresholdForm({ data }: { data: View }) {
  const client = useQueryClient();
  const [rules, setRules] = useState(data.rules);
  const mutation = useMutation({
    mutationFn: () => result(api.PUT("/v3/settings/attention", { body: { version: data.version, rules } })),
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
          <strong id={`attention-rule-${rule}`}>{t.labels[rule]}</strong>
          {(["serious", "critical"] as const).map((field) => (
            <Input key={field} type="number" step="any" min={-100000} max={100000} label={t[field]}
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
      {mutation.error && <p role="alert">{mutation.error.message}</p>}
      {data.can_write && <div><Button type="submit" disabled={mutation.isPending || rules === data.rules}>{t.save}</Button></div>}
    </form>
  );
}
