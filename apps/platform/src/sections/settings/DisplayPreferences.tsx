import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../api/client";
import type { components } from "../../api/schema";
import { QueryState } from "../../shell/Screens";
import { sessionKey } from "../../shell/model";
import { Button, Card, Select } from "../../ui/primitives";
import { Failure } from "../../ui/Operations";
import { decisionResult } from "../autopilot/decision-result";
import { calculations as t } from "./calculation-copy";
import { displayKey } from "./display-model";

const inherit = "__company";

export default function DisplayPreferences() {
  const query = useQuery({
    queryKey: displayKey,
    queryFn: ({ signal }) => decisionResult(api.GET("/v3/settings/calculations/display", { signal })),
  });
  return <Card title={t.display}>
    <QueryState pending={query.isPending} error={query.error} retry={() => void query.refetch()} />
    {query.data && <DisplayForm view={query.data} />}
  </Card>;
}

function DisplayForm({ view }: { view: components["schemas"]["DisplayView"] }) {
  const client = useQueryClient();
  const [changes, setChanges] = useState<Record<string, string | null>>({});
  const save = useMutation({
    mutationFn: () => decisionResult(api.PUT("/v3/settings/calculations/display", { body: { changes } })),
    onSuccess: data => {
      client.setQueryData(displayKey, data);
      setChanges({});
      void client.invalidateQueries({ queryKey: sessionKey });
    },
  });
  return <div className="stack">
    {view.parameters.map(parameter => <Select key={parameter.key}
      label={parameter.label}
      value={(Object.hasOwn(changes, parameter.key) ? changes[parameter.key] : parameter.personal) ?? inherit}
      options={[{ label: `${t.companyDefault} · ${parameter.company}`, value: inherit },
        ...parameter.options.map(value => ({ label: value, value }))]}
      disabled={save.isPending}
      onChange={value => setChanges(current => ({ ...current, [parameter.key]: value === inherit ? null : value }))} />)}
    <Button variant="primary" disabled={save.isPending || !Object.keys(changes).length} onClick={() => save.mutate()}>
      {t.saveDisplay}
    </Button>
    <Failure error={save.error} />
    {save.isSuccess && !Object.keys(changes).length && <span role="status">{t.saved}</span>}
  </div>;
}
